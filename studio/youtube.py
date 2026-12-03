"""Import publicly accessible YouTube media when this method is authorized."""

import importlib.util
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import requests

from .media import probe, run_ffmpeg
from .store import max_upload_bytes


VIDEO_ID = re.compile(r'[A-Za-z0-9_-]{11}')
LINK_ERROR = 'Cole o link de um vídeo do YouTube, como youtube.com/watch?v=… ou youtu.be/…'
UNAVAILABLE = 'O YouTube não disponibilizou este vídeo para importação pública.'


def video_id(value):
    value = value.strip()
    if not value or re.search(r'[\s\\]', value):
        raise ValueError(LINK_ERROR)
    if '://' not in value:
        value = 'https://' + value
    try:
        link = urlsplit(value)
    except ValueError as exc:
        raise ValueError(LINK_ERROR) from exc
    if link.scheme not in ('http', 'https') or link.netloc.lower() != link.hostname:
        raise ValueError(LINK_ERROR)
    query = parse_qs(link.query, keep_blank_values=True)
    segments = link.path.strip('/').split('/')
    candidate = ''
    if link.hostname == 'youtu.be' and len(segments) == 1:
        candidate = segments[0]
    elif link.hostname in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'):
        if segments == ['watch'] and len(query.get('v', [])) == 1:
            candidate = query['v'][0]
        elif len(segments) == 2 and segments[0] in ('shorts', 'live', 'embed'):
            candidate = segments[1]
    if not VIDEO_ID.fullmatch(candidate):
        raise ValueError(LINK_ERROR)
    return candidate


def watch_url(identity):
    return f'https://www.youtube.com/watch?v={identity}'


def permitted_url(value, host_pattern):
    try:
        link = urlsplit(value or '')
        return (link.scheme == 'https' and link.netloc.lower() == link.hostname
                and re.fullmatch(host_pattern, link.hostname or '') is not None)
    except ValueError:
        return False


def title_text(value):
    return re.sub(r'[\x00-\x1f\x7f]', ' ', str(value or '')).strip()[:220] or 'Vídeo do YouTube'


def preview(identity):
    try:
        response = requests.get('https://www.youtube.com/oembed',
                                params={'url': watch_url(identity), 'format': 'json'},
                                allow_redirects=False, timeout=(6, 10))
        if response.status_code in (400, 401, 403, 404, 410):
            return {'id': identity, 'title': 'Vídeo do YouTube', 'thumbnail': None,
                    'notice': 'O YouTube não disponibilizou uma prévia para este link.'}
        if response.status_code != 200:
            raise RuntimeError('A prévia do YouTube está indisponível no momento.')
        info = response.json()
    except requests.RequestException as exc:
        raise RuntimeError('Não foi possível consultar a prévia do YouTube.') from exc
    thumbnail = info.get('thumbnail_url')
    return {'id': identity, 'title': title_text(info.get('title')),
            'thumbnail': thumbnail if permitted_url(thumbnail, r'i[1-4]?\.ytimg\.com') else None}


def inspect(identity):
    if importlib.util.find_spec('yt_dlp') is None:
        raise RuntimeError('Instale as dependências do Recorte Studio para consultar qualidades do YouTube.')
    command = [sys.executable, '-I', str(Path(__file__).with_name('youtube_probe.py')), watch_url(identity)]
    try:
        result = subprocess.run(command, capture_output=True, timeout=30, encoding='utf-8', errors='replace',
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError('O YouTube demorou para responder. Tente novamente.') from exc
    if result.returncode:
        raise ValueError(UNAVAILABLE)
    try:
        info = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError('Não foi possível ler as qualidades do YouTube.') from exc
    if (info.get('id') != identity or info.get('availability') != 'public' or info.get('has_drm')
            or (info.get('age_limit') or 0) >= 18 or info.get('live_status') not in ('not_live', 'was_live')
            or info.get('is_live')):
        raise ValueError(UNAVAILABLE)
    return info


def qualities(info):
    renditions = [item for item in info.get('formats', []) if item.get('protocol') == 'https'
                  and not item.get('has_drm') and not item.get('fragments')
                  and permitted_url(item.get('url'), r'(?:[a-z0-9-]+\.)+googlevideo\.com')]
    sound = next((item for item in reversed(renditions) if item.get('vcodec') == 'none'
                  and item.get('acodec') not in (None, 'none')), None)
    options = {}
    # yt-dlp orders formats from lowest to highest preference.
    for item in renditions:
        height = item.get('height')
        if type(height) is not int or height <= 0 or item.get('vcodec') in (None, 'none'):
            continue
        if item.get('acodec') not in (None, 'none'):
            options[height] = (item,)
        elif sound is not None:
            options[height] = (item, sound)
    return options


def describe_options(info):
    duration = info.get('duration')
    return {'duration': duration if isinstance(duration, (int, float)) and math.isfinite(duration) and duration > 0 else None,
            'qualities': sorted(qualities(info), reverse=True)}


def download_stream(item, target, budget, progress, context):
    written = 0
    headers = {key: value for key, value in (item.get('http_headers') or {}).items()
               if key.lower() in ('user-agent', 'accept')}
    try:
        with requests.get(item['url'], headers=headers, stream=True, allow_redirects=False, timeout=(10, 15)) as response:
            if response.status_code != 200:
                raise ValueError('O YouTube não autorizou a transferência desta qualidade.')
            mime = response.headers.get('content-type', '').split(';')[0].lower()
            if not mime.startswith(('audio/', 'video/')) and mime != 'application/octet-stream':
                raise ValueError('O YouTube retornou um formato de arquivo indisponível.')
            declared = response.headers.get('content-length', '')
            total = int(declared) if declared.isdecimal() else 0
            if total > budget:
                raise ValueError('O vídeo excede o limite de importação ou o espaço livre em disco.')
            with target.open('xb') as output:
                for chunk in response.iter_content(256 * 1024):
                    context.check()
                    written += len(chunk)
                    if written > budget:
                        raise ValueError('O vídeo excede o limite de importação ou o espaço livre em disco.')
                    output.write(chunk)
                    if total:
                        progress(min(1, written / total))
            if not written or (total and written != total):
                raise ValueError('A transferência do YouTube chegou incompleta. Tente novamente.')
    except requests.RequestException:
        # Signed stream URLs are deliberately excluded from job logs.
        raise RuntimeError('A conexão com o YouTube foi interrompida durante a transferência.') from None
    return written


def import_video(payload, work, context):
    context.update(1, 'Consultando opções do YouTube')
    info = inspect(payload['video'])
    streams = qualities(info).get(payload['height'])
    if not streams:
        raise ValueError('A qualidade escolhida deixou de estar disponível. Consulte o link novamente.')
    context.update(4, 'Importando vídeo do YouTube')
    budget = max_upload_bytes()
    parts = []
    for number, stream in enumerate(streams):
        part = work / f'stream-{number}.bin'
        disk_budget = shutil.disk_usage(work).free // (2 if len(streams) > 1 else 1)
        budget -= download_stream(stream, part, min(budget, disk_budget),
                                  lambda fraction: context.update(4 + 82 * (number + fraction) / len(streams),
                                                                  'Importando vídeo do YouTube'), context)
        parts.append(part)
    if len(parts) == 2:
        if shutil.disk_usage(work).free <= sum(part.stat().st_size for part in parts):
            raise RuntimeError('Espaço livre insuficiente para combinar o vídeo e o áudio.')
        context.update(87, 'Combinando vídeo e áudio')
        source = work / 'original.mkv'
        run_ffmpeg(['-i', parts[0], '-i', parts[1], '-map', '0:v:0', '-map', '1:a:0', '-c', 'copy', source],
                   work, context)
    else:
        source = work / ('original.mp4' if streams[0].get('ext') == 'mp4' else 'original.webm')
        parts[0].replace(source)
    context.update(96, 'Validando arquivo importado')
    media = probe(source)
    if media['audio_stream'] is None:
        raise ValueError('O vídeo importado não contém a faixa de áudio anunciada pelo YouTube.')
    media.pop('browser_codec', None)
    return source, title_text(info.get('title')) + source.suffix, media
