import json
import errno
import logging
import os
import shutil
import signal
import tempfile
import threading
import time
import traceback
import unicodedata
import zipfile
from contextlib import contextmanager
from pathlib import Path
from re import sub

from .intelligence import prepare_face_model, suggest, transcribe
from .media import preview_source, render
from .planning import allowed_ranges
from .store import (DATA, MODELS, add_clips, connect, encode, initialize, job_dir, project_data, project_dir,
                    read_json, register_source, save_json)
from .vision import track_video
from . import youtube


LOGGER = logging.getLogger('recorte.worker')
STOP = threading.Event()


class Cancelled(Exception):
    pass


class Interrupted(Exception):
    pass


class Context:
    def __init__(self, row):
        self.id = row['id']
        self.project_id = row['project_id']
        self.folder = job_dir(self.project_id, self.id)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.log_file = self.folder / 'job.log'
        self.started = time.monotonic()
        self.last_write = 0
        self.last_check = 0
        self.value = float(row['progress'])
        self.base_value = self.value

    def log(self, message):
        with self.log_file.open('a', encoding='utf-8') as stream:
            stream.write(f'\n{time.strftime("%Y-%m-%d %H:%M:%S")} {message}\n')

    def check(self):
        if STOP.is_set():
            raise Interrupted()
        now = time.monotonic()
        if now - self.last_check < 0.25:
            return
        self.last_check = now
        with connect() as db:
            if db.execute('SELECT cancel FROM jobs WHERE id=?', (self.id,)).fetchone()[0]:
                raise Cancelled()

    def update(self, progress, stage):
        self.check()
        now = time.monotonic()
        if now - self.last_write < 0.45:
            return
        self.last_write = now
        self.value = max(self.value, min(99.8, progress))
        delta = self.value - self.base_value
        elapsed = now - self.started
        eta = elapsed * (100 - self.value) / delta if delta >= 2 and elapsed >= 2 else None
        with connect(write=True) as db:
            db.execute('UPDATE jobs SET progress=?, stage=?, eta=? WHERE id=? AND cancel=0', (self.value, stage, eta, self.id))

    def result(self, result):
        with connect(write=True) as db:
            db.execute('UPDATE jobs SET result=? WHERE id=?', (encode(result), self.id))


def get_transcript(source, project, folder, context, *, work, max_progress):
    path = folder / 'transcript.json'
    transcript = read_json(path)
    if transcript is None:
        transcript = transcribe(source, project['media'], work, context,
                                lambda value, stage: context.update(value * max_progress / 100, stage))
        save_json(path, transcript)
    return transcript


def get_tracking(source, project, folder, context, max_progress):
    path = folder / 'tracking.json'
    tracking = read_json(path)
    if tracking is None:
        if not (MODELS / 'yunet.onnx').is_file() and os.environ.get('RECORTE_OFFLINE') != '1':
            context.update(1, 'Preparando detector de pessoas')
            try:
                prepare_face_model()
            except Exception as error:
                context.log('Detector YuNet indisponível, usando Haar/HOG: ' + repr(error))
        original_update = context.update
        context.update = lambda value, stage: original_update(value * max_progress / 100, stage)
        try:
            tracking = track_video(source, project['media'], folder, context)
            save_json(path, tracking)
        finally:
            context.update = original_update
    if not (folder / 'people.json').exists():
        save_json(folder / 'people.json', tracking['people'])
    return tracking


def file_slug(title):
    value = unicodedata.normalize('NFKD', title).encode('ascii', 'ignore').decode().lower()
    return sub(r'[^a-z0-9]+', '-', value).strip('-')[:58] or 'corte'


def write_zip(context, files, work):
    estimated_bytes = sum(file['size'] + 512 for file in files)
    if estimated_bytes > shutil.disk_usage(work).free:
        raise RuntimeError('Espaço em disco insuficiente para o ZIP. Libere espaço e retome a tarefa.')
    temp = work / 'cortes.zip'
    with zipfile.ZipFile(temp, 'w', compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
        for file in files:
            with (context.folder / file['name']).open('rb') as source:
                with archive.open(file['name'], 'w', force_zip64=True) as target:
                    while chunk := source.read(1024 * 1024):
                        context.check()
                        target.write(chunk)
    temp.replace(context.folder / 'cortes.zip')


def process_export(kind, payload, checkpoint, project, source, folder, context, work):
    clips = payload['clips']
    has_audio = project['media']['audio_stream'] is not None
    needs_captions = any(clip['captions'] for clip in clips) and has_audio
    needs_tracking = any(clip['tracking'] and clip['ratio'] != 'original' for clip in clips)
    word_data = get_transcript(source, project, folder, context, work=work, max_progress=27) if needs_captions else {'words': []}
    track_data = get_tracking(source, project, folder, context, 42) if needs_tracking else None
    baseline = max(context.value if context.base_value == 0 else 0, 3)
    result = {'files': list(checkpoint.get('files', [])), 'zip': False}
    if needs_captions and not word_data['words']:
        result['warning'] = 'Nenhuma fala detectada para gerar legendas.'
    elif needs_tracking and not track_data['people']:
        result['warning'] = 'Nenhuma pessoa identificada. Foi usado o enquadramento manual.'
    weights = [max(0.1, clip['end'] - clip['start']) for clip in clips]
    total = sum(weights)
    elapsed = 0
    for index, (clip, weight) in enumerate(zip(clips, weights), 1):
        context.check()
        name = f'{index:03d}-{file_slug(clip["title"])}.mp4' if kind == 'export' else 'preview.mp4'
        target = context.folder / name
        if not target.is_file():
            label = f'Renderizando corte {index} de {len(clips)}'
            context.update(baseline + (97 - baseline) * elapsed / total, label)
            temp = work / 'render.mp4'
            render(source, project['media'], clip, word_data['words'], track_data, work, temp, payload['settings'], context,
                   lambda step: context.update(baseline + (97 - baseline) * (elapsed + weight * step) / total, label))
            temp.replace(target)
        if not any(item['name'] == name for item in result['files']):
            result['files'].append({'name': name, 'title': clip['title'], 'clip': clip['id'],
                                    'revision': clip['revision'], 'size': target.stat().st_size, 'duration': weight})
            context.result(result)
        elapsed += weight
    if kind == 'export' and payload['settings']['zip']:
        context.update(98, 'Empacotando arquivos ZIP')
        if not (context.folder / 'cortes.zip').exists():
            write_zip(context, result['files'], work)
        result['zip'] = True
    return result


def execute(row, context, work):
    project_id, kind = row['project_id'], row['kind']
    payload = json.loads(row['payload'])
    if kind == 'youtube':
        return {}, youtube.import_video(payload, work, context)
    with connect() as db:
        project = project_data(db.execute('SELECT * FROM projects WHERE id=?', (project_id,)).fetchone())
    folder = project_dir(project_id)
    source = folder / project['source']
    if kind == 'source':
        preview_source(source, project, folder, work, context)
        return {}, None
    if kind == 'tracking':
        return {'people': get_tracking(source, project, folder, context, 100)['people']}, None
    if kind in ('transcribe', 'smart'):
        transcript = get_transcript(source, project, folder, context, work=work,
                                    max_progress=100 if kind == 'transcribe' else 84)
        if kind == 'transcribe':
            return {'words': len(transcript['words']), 'language': transcript['language']}, None
        spans = allowed_ranges(project['media']['duration'], payload['include'], payload['exclude'])
        clips, provider = suggest(transcript['words'], spans, payload, context)
        return {'provider': provider, 'requested': payload['count'], 'selected': len(clips)}, clips
    return process_export(kind, payload, json.loads(row['result']), project, source, folder, context, work), None


def claim():
    with connect(write=True) as db:
        row = db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY CASE kind WHEN 'source' THEN 1 ELSE 0 END, created LIMIT 1").fetchone()
        if row:
            db.execute("UPDATE jobs SET status='running', started=?, stage='Iniciando', error=NULL WHERE id=?", (time.time(), row['id']))
        return row


def finish(context, result, output, kind):
    with connect(write=True) as db:
        if db.execute('SELECT cancel FROM jobs WHERE id=?', (context.id,)).fetchone()[0]:
            raise Cancelled()
        if kind == 'youtube':
            source, name, media = output
            register_source(db, context.project_id, name, source.name, media)
            source.replace(project_dir(context.project_id) / source.name)
        elif output is not None:
            result['clip_ids'] = [clip['id'] for clip in add_clips(db, context.project_id, output)]
        db.execute("UPDATE jobs SET status='done', stage='Concluído', progress=100, eta=NULL, result=?, finished=? WHERE id=?",
                   (encode(result), time.time(), context.id))


def set_status(job_id, status, stage, error=None):
    with connect(write=True) as db:
        db.execute('UPDATE jobs SET status=?, stage=?, error=?, eta=NULL, finished=? WHERE id=?',
                   (status, stage, error, None if status == 'queued' else time.time(), job_id))


def run_job(row):
    context = Context(row)
    context.log(f"Início de {row['kind']}: {row['id']}")
    try:
        for path in context.folder.glob('work-*'):
            if path.is_dir() and not path.is_symlink() and path.resolve().parent == context.folder.resolve():
                shutil.rmtree(path)
        with tempfile.TemporaryDirectory(dir=context.folder, prefix='work-') as temp:
            result, output = execute(row, context, Path(temp))
            context.check()
            finish(context, result, output, row['kind'])
        context.log('Concluído')
    except Cancelled:
        context.log('Cancelado pelo usuário')
        set_status(context.id, 'cancelled', 'Cancelado')
    except Interrupted:
        context.log('Worker encerrado; tarefa devolvida à fila')
        with connect(write=True) as db:
            db.execute("UPDATE jobs SET status=CASE cancel WHEN 1 THEN 'cancelled' ELSE 'queued' END, stage=CASE cancel WHEN 1 THEN 'Cancelado' ELSE 'Na fila' END, eta=NULL WHERE id=?", (context.id,))
    except Exception as exc:
        context.log(traceback.format_exc())
        LOGGER.exception('Erro na tarefa %s', context.id)
        if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
            message = 'Espaço em disco insuficiente. Libere espaço e retome a tarefa.'
        else:
            message = str(exc) if isinstance(exc, (RuntimeError, ValueError)) else 'O processamento falhou. Consulte o log da tarefa.'
        set_status(context.id, 'failed', 'Falhou', message[:500])


@contextmanager
def worker_lock():
    with (DATA / 'worker.lock').open('a+b') as handle:
        if os.name == 'nt':
            import msvcrt
            def acquire():
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            def acquire():
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deadline = time.monotonic() + 5
        while True:
            try:
                acquire()
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise RuntimeError('Já existe um worker para esta pasta de dados.') from exc
                if STOP.wait(0.4):
                    raise Interrupted() from exc
        yield


@contextmanager
def parent_exited(parent_pid):
    if not parent_pid:
        yield lambda: False
    elif os.name != 'nt':
        yield lambda: os.getppid() != parent_pid
    else:
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel.OpenProcess(0x00100000, False, parent_pid)
        try:
            yield lambda: not handle or kernel.WaitForSingleObject(handle, 0) == 0
        finally:
            if handle:
                kernel.CloseHandle(handle)


def heartbeats(parent_pid=None, stop_file=None):
    with parent_exited(parent_pid) as parent_gone:
        while not STOP.is_set():
            if (stop_file and stop_file.exists()) or parent_gone():
                STOP.set()
                return
            with connect(write=True) as db:
                db.execute('INSERT OR REPLACE INTO heartbeat (id,updated) VALUES (1,?)', (time.time(),))
            STOP.wait(3)


def work_forever(parent_pid=None, stop_file=None):
    initialize()
    signal.signal(signal.SIGINT, lambda *_: STOP.set())
    signal.signal(signal.SIGTERM, lambda *_: STOP.set())
    with worker_lock():
        with connect(write=True) as db:
            db.execute("UPDATE jobs SET status=CASE cancel WHEN 1 THEN 'cancelled' ELSE 'queued' END, stage=CASE cancel WHEN 1 THEN 'Cancelado' ELSE 'Recuperado na fila' END, eta=NULL WHERE status='running'")
        heartbeat = threading.Thread(target=heartbeats, args=(parent_pid, stop_file), daemon=True)
        heartbeat.start()
        while not STOP.is_set():
            row = claim()
            if row:
                run_job(row)
            else:
                STOP.wait(0.45)
        heartbeat.join(4)
        with connect(write=True) as db:
            db.execute('DELETE FROM heartbeat WHERE id=1')
