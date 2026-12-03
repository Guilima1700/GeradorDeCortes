import json
import math
import os
import platform
import queue
import re
import shutil
import subprocess
import threading
from fractions import Fraction
from pathlib import Path

import imageio_ffmpeg

from .store import ROOT


def ffmpeg():
    return os.environ.get('RECORTE_FFMPEG') or shutil.which('ffmpeg') or imageio_ffmpeg.get_ffmpeg_exe()


def ffprobe():
    architecture = {'amd64': 'x64', 'x86_64': 'x64', 'aarch64': 'arm64', 'i386': 'ia32'}.get(platform.machine().lower())
    system = {'Windows': 'win32', 'Darwin': 'darwin', 'Linux': 'linux'}.get(platform.system())
    bundled = ROOT / 'node_modules' / 'ffprobe-static' / 'bin' / str(system) / str(architecture)
    bundled /= 'ffprobe.exe' if system == 'win32' else 'ffprobe'
    executable = os.environ.get('RECORTE_FFPROBE') or shutil.which('ffprobe')
    if executable or bundled.is_file():
        return executable or str(bundled)
    raise RuntimeError('FFprobe indisponível. Execute npm install ou instale o FFmpeg completo no PATH.')


def ratio_number(value, fallback):
    try:
        return float(Fraction(str(value).replace(':', '/')))
    except (ValueError, ZeroDivisionError):
        return fallback


def probe(path):
    command = [ffprobe(), '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)]
    result = subprocess.run(command, capture_output=True, timeout=45, check=False)
    if result.returncode:
        raise ValueError('Não foi possível ler o vídeo. Confira se o arquivo está completo e em um formato suportado.')
    data = json.loads(result.stdout)
    video = next((stream for stream in data.get('streams', []) if stream.get('codec_type') == 'video'
                  and not stream.get('disposition', {}).get('attached_pic')), None)
    if not video or not video.get('width') or not video.get('height'):
        raise ValueError('O arquivo não tem uma faixa de vídeo válida.')
    audio = next((stream for stream in data['streams'] if stream.get('codec_type') == 'audio'), None)
    duration = next((float(value) for value in (video.get('duration'), data.get('format', {}).get('duration'))
                     if value not in (None, 'N/A', '0.000000')), 0)
    if not 0.1 <= duration < 10 ** 7 or not math.isfinite(duration):
        raise ValueError('A duração do vídeo não pôde ser determinada.')
    rotation = next((item['rotation'] for item in video.get('side_data_list', []) if 'rotation' in item),
                    video.get('tags', {}).get('rotate', 0))
    sar = ratio_number(video.get('sample_aspect_ratio'), 1)
    width, height = round(video['width'] * (sar or 1)), video['height']
    if round(float(rotation or 0)) % 180 == 90:
        width, height = height, width
    divisor = math.gcd(width, height)
    browser_codec = (video.get('codec_name') == 'h264'
              and video.get('pix_fmt') in ('yuv420p', 'yuvj420p')
              and (not audio or audio.get('codec_name') == 'aac') and video['index'] == 0)
    return {'duration': duration, 'width': width, 'height': height, 'size': path.stat().st_size,
            'aspect': f'{width // divisor}:{height // divisor}', 'fps': ratio_number(video.get('avg_frame_rate'), 0),
            'video_stream': video['index'], 'audio_stream': audio['index'] if audio else None,
            'codec': video.get('codec_name', ''), 'hdr': video.get('color_transfer') in ('smpte2084', 'arib-std-b67'),
            'direct': path.suffix.lower() == '.mp4' and browser_codec,
            'browser_codec': browser_codec}


def run_ffmpeg(args, cwd, context, duration=0, update=None):
    command = [ffmpeg(), '-hide_banner', '-loglevel', 'warning', '-nostdin', '-y',
               '-progress', 'pipe:1', '-nostats', *map(str, args)]
    context.check()
    messages = queue.Queue(maxsize=128)
    with context.log_file.open('ab') as log:
        log_start = log.tell()
        process = subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE, stderr=log,
                                   text=True, encoding='utf-8', errors='replace')

        def read_progress():
            for line in process.stdout:
                if line.startswith('out_time_us='):
                    try:
                        messages.put_nowait(int(line.split('=', 1)[1]))
                    except (ValueError, queue.Full):
                        pass

        reader = threading.Thread(target=read_progress, daemon=True)
        reader.start()
        try:
            while process.poll() is None:
                context.check()
                try:
                    seconds = messages.get(timeout=0.25) / 1_000_000
                except queue.Empty:
                    continue
                if duration and update:
                    update(min(0.995, max(0, seconds / duration)))
            if process.returncode:
                with context.log_file.open('rb') as diagnostics:
                    end = diagnostics.seek(0, os.SEEK_END)
                    diagnostics.seek(max(log_start, end - 8192))
                    if b'No space left on device' in diagnostics.read():
                        raise RuntimeError('Espaço em disco insuficiente. Libere espaço e retome a tarefa.')
                raise RuntimeError(f'FFmpeg encerrou com código {process.returncode}. Consulte o log da tarefa.')
            context.check()
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            reader.join()
            process.stdout.close()


def dimensions(media, ratio, resolution):
    width, height = max(2, media['width'] // 2 * 2), max(2, media['height'] // 2 * 2)
    target = {'9:16': 9/16, '16:9': 16/9, '1:1': 1}.get(ratio, width / height)
    crop_width = max(2, round(min(width, height * target) / 2) * 2)
    crop_height = max(2, round(min(height, width / target) / 2) * 2)
    limit = {'480': 480, '720': 720, '1080': 1080, '2160': 2160}.get(resolution)
    if ratio != 'original':
        horizontal, vertical = map(int, ratio.split(':'))
        scale = min(crop_width / horizontal, crop_height / vertical)
        if limit:
            scale = min(scale, limit / min(horizontal, vertical))
        if scale >= 2:
            factor = int(scale / 2) * 2
            return crop_width, crop_height, horizontal * factor, vertical * factor
    factor = min(1, limit / min(crop_width, crop_height)) if limit else 1
    return crop_width, crop_height, max(2, round(crop_width * factor / 2) * 2), max(2, round(crop_height * factor / 2) * 2)


def ass_time(seconds):
    ticks = round(max(0, seconds) * 100)
    return f'{ticks // 360000}:{ticks // 6000 % 60:02}:{ticks // 100 % 60:02}.{ticks % 100:02}'


def ass_color(hex_color, alpha='00'):
    return '&H' + alpha + hex_color[5:7] + hex_color[3:5] + hex_color[1:3]


def ass_text(text):
    return str(text).replace('\\', '\\\u200b').replace('{', r'\{').replace('}', r'\}').replace('\n', r'\N').replace('\r', '')


def caption_groups(words, start, end, overrides):
    groups = []
    group = []
    for word in words:
        if word['s'] >= end:
            break
        if word['e'] <= start:
            continue
        word = {**word, 't': overrides.get(str(word['id']), word['t']).strip()}
        if not word['t']:
            continue
        if group and (len(group) >= 6 or sum(len(item['t']) + 1 for item in group) + len(word['t']) > 36
                      or word['s'] - group[-1]['e'] > 0.48 or re.search(r'[.!?…]$', group[-1]['t'])):
            groups.append(group)
            group = []
        group.append(word)
    if group:
        groups.append(group)
    return groups


def write_ass(path, clip, words, width, height):
    style = clip['style']
    base_size = max(12, round(min(width, height) * style['size'] / 100))
    duration = clip['end'] - clip['start']
    alignment = {'bottom': 2, 'middle': 5, 'top': 8}
    rows = ['[Script Info]', 'ScriptType: v4.00+', f'PlayResX: {width}', f'PlayResY: {height}', 'WrapStyle: 0',
            '\n[V4+ Styles]', 'Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding']
    margin = max(12, round(height * 0.09))
    color = ass_color(style['color'])
    outline = ass_color(style['background'], '24' if style['box'] else '00')
    rows.append(f"Style: Captions,{style['font']},{base_size},{color},{color},{outline},{outline},-1,0,0,0,100,100,0,0,{3 if style['box'] else 1},{max(2, round(base_size * (0.19 if style['box'] else 0.08)))},0,{alignment[style['position']]},{width//20},{width//20},{margin},1")
    rows.append(f'Style: Overlay,Arial,{base_size},&H00FFFFFF,&H00FFFFFF,&H00161616,&H00161616,-1,0,0,0,100,100,0,0,1,2,0,8,{width//20},{width//20},{margin},1')
    rows.extend(['\n[Events]', 'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text'])

    def event(layer, start, end, style_name, text):
        start, end = max(0, start), min(duration, end)
        if round(end * 100) > round(start * 100):
            rows.append(f'Dialogue: {layer},{ass_time(start)},{ass_time(end)},{style_name},,0,0,0,,{text}')

    if clip['captions']:
        for group in caption_groups(words, clip['start'], clip['end'], clip['overrides']):
            content = [ass_text(word['t'].upper() if style['preset'] == 'impact' else word['t']) for word in group]
            for index, word in enumerate(group):
                start = word['s'] - clip['start']
                end = word['e'] - clip['start']
                next_start = group[index + 1]['s'] - clip['start'] if index + 1 < len(group) else end
                line = content.copy()
                if style['preset'] != 'clean':
                    line[index] = '{\\1c&H' + ass_color(style['highlight'])[4:] + '&}' + line[index] + '{\\1c&H' + color[4:] + '&}'
                event(1, start, min(end, next_start), 'Captions', ' '.join(line))
                event(1, end, next_start, 'Captions', ' '.join(content))
    for overlay in clip['layers']:
        tag = '{\\an' + str(alignment[overlay['position']]) + '\\1c&H' + ass_color(overlay['color'])[4:] + '&}'
        event(0, overlay['start'], overlay['end'] if overlay['end'] is not None else duration,
              'Overlay', tag + ass_text(overlay['text']))
    if not any(line.startswith('Dialogue:') for line in rows):
        return False
    path.write_text('\n'.join(rows) + '\n', encoding='utf-8-sig')
    return True


def color_filters(media):
    if not media.get('hdr'):
        return []
    return ['zscale=transfer=linear:npl=100', 'format=gbrpf32le', 'tonemap=mobius:desat=2',
            'zscale=transfer=bt709:primaries=bt709:matrix=bt709:range=limited', 'format=yuv420p']


def preview_source(source, project, folder, work, context):
    media = project['media']
    poster = folder / 'poster.jpg'
    if not poster.exists():
        run_ffmpeg(['-ss', min(3, media['duration'] * 0.16), '-i', source, '-map', f"0:{media['video_stream']}",
                    '-frames:v', 1, '-vf', ','.join([*color_filters(media), 'scale=640:-2']), '-q:v', 4, 'poster.jpg'], work, context)
        (work / 'poster.jpg').replace(poster)
    if media['direct'] or (folder / 'proxy.mp4').exists():
        return
    context.update(2, 'Preparando reprodução no navegador')
    run_ffmpeg(['-i', source, '-map', f"0:{media['video_stream']}", *audio_map(media),
                '-vf', ','.join([*color_filters(media), "scale=max(2\\,trunc(iw*sar/2)*2):max(2\\,trunc(ih/2)*2),setsar=1,scale='min(960,iw)':-2"]),
                '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', 25, '-pix_fmt', 'yuv420p',
                '-c:a', 'aac', '-movflags', '+faststart', 'proxy.mp4'], work, context,
               media['duration'], lambda value: context.update(2 + 96 * value, 'Preparando reprodução no navegador'))
    (work / 'proxy.mp4').replace(folder / 'proxy.mp4')


def audio_map(media):
    return ['-map', f"0:{media['audio_stream']}"] if media['audio_stream'] is not None else ['-an']


def render(source, media, clip, words, tracks, work, output, settings, context, update):
    from .vision import crop_commands

    crop_w, crop_h, width, height = dimensions(media, clip['ratio'], settings['resolution'])
    filters = [*color_filters(media), f"scale={max(2, media['width']//2*2)}:{max(2, media['height']//2*2)}", 'setsar=1', 'setpts=PTS-STARTPTS']
    if clip['ratio'] != 'original':
        x, y = clip['focus'], 0.5
        if tracks and clip['tracking'] and crop_commands(work / 'crop.txt', tracks, clip, media, crop_w, crop_h):
            filters.append('sendcmd=f=crop.txt')
        filters.append(f"crop@subject={crop_w}:{crop_h}:'max(0,min(iw-ow,iw*{x}-ow/2))':'max(0,min(ih-oh,ih*{y}-oh/2))'")
    filters.extend([f'scale={width}:{height}:flags=lanczos', 'setsar=1'])
    if write_ass(work / 'captions.ass', clip, words, width, height):
        filters.append('ass=captions.ass')
    duration = clip['end'] - clip['start']
    run_ffmpeg(['-ss', f"{clip['start']:.3f}", '-i', source, '-t', f'{duration:.3f}',
                '-map', f"0:{media['video_stream']}", *audio_map(media), '-vf', ','.join(filters),
                '-c:v', 'libx264', '-preset', settings.get('speed', 'fast'), '-crf', settings['crf'],
                '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-map_metadata', '-1',
                '-movflags', '+faststart', output], work, context, duration, update)
