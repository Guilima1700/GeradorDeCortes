import errno
import os
import re
import shutil
import subprocess
import time
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .media import ffmpeg, ffprobe, probe
from .planning import allowed_ranges, interpret_request, manual_clips
from .store import (DATA, ROOT, add_clips, clip_data, connect, encode, enqueue, initialize, job_data,
                    job_dir, max_upload_bytes, project_data, project_dir, project_jobs, read_json, register_source)
from . import youtube


EXTENSIONS = {'.mp4', '.mov', '.avi', '.mkv', '.webm', '.m4v', '.mpeg', '.mpg'}
ID = r'^[0-9a-f]{32}$'
Hex = Annotated[str, Field(pattern=r'^#[0-9a-fA-F]{6}$')]
Seconds = Annotated[float, Field(ge=0, le=10**7, allow_inf_nan=False)]
Span = tuple[Seconds, Seconds]
Position = Literal['top', 'middle', 'bottom']


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class YouTubeLink(Input):
    url: str = Field(min_length=1, max_length=2048)


class YouTubeAuthorized(YouTubeLink):
    authorized: Literal[True]


class YouTubeImport(YouTubeAuthorized):
    height: int = Field(ge=1, le=16384, strict=True)
    title: str = Field(max_length=220)


class ManualRequest(Input):
    mode: Literal['sequence', 'ranges']
    count: int = Field(default=5, ge=1, le=250)
    length: float = Field(default=60, ge=0.1, le=3600)
    include: list[Span] = Field(default_factory=list, max_length=250)
    exclude: list[Span] = Field(default_factory=list, max_length=250)
    ranges: list[Span] = Field(default_factory=list, max_length=250)
    lengths: list[Annotated[float, Field(ge=0.1, le=3600)]] = Field(default_factory=list, max_length=250)


class SmartRequest(Input):
    prompt: str = Field(min_length=1, max_length=2000)
    count: int | None = Field(default=None, ge=1, le=250)
    target: float | None = Field(default=None, ge=1, le=3600)
    maximum: float | None = Field(default=None, ge=1, le=3600)
    include: list[Span] = Field(default_factory=list, max_length=250)
    exclude: list[Span] = Field(default_factory=list, max_length=250)


class CaptionStyle(Input):
    preset: Literal['impact', 'dynamic', 'clean']
    font: Literal['Arial', 'Verdana', 'Georgia', 'Trebuchet MS', 'DejaVu Sans', 'Liberation Sans']
    size: float = Field(ge=2, le=14)
    color: Hex
    highlight: Hex
    background: Hex
    position: Position
    box: bool


class Layer(Input):
    id: str = Field(pattern=r'^[a-zA-Z0-9-]{1,48}$')
    text: str = Field(max_length=160)
    color: Hex
    position: Position
    start: Seconds
    end: Seconds | None = None


class ClipEdit(Input):
    revision: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=100)
    start: Seconds
    end: Seconds
    ratio: Literal['original', '9:16', '16:9', '1:1']
    tracking: bool
    subject: str = Field(pattern=r'^(auto|[1-9][0-9]{0,8})$')
    focus: float = Field(ge=0, le=1)
    captions: bool
    style: CaptionStyle
    overrides: dict[Annotated[str, Field(pattern=r'^\d{1,9}$')], Annotated[str, Field(max_length=80)]] = Field(max_length=30000)
    layers: list[Layer] = Field(max_length=20)


class ExportRequest(Input):
    clips: list[Annotated[str, Field(pattern=ID)]] = Field(min_length=1, max_length=250)
    resolution: Literal['original', '480', '720', '1080', '2160'] = '1080'
    quality: Literal['high', 'balanced', 'small'] = 'high'
    captions: Literal['clip', 'off'] = 'clip'
    zip: bool = True

    @field_validator('clips')
    @classmethod
    def unique(cls, clips):
        if len(set(clips)) != len(clips):
            raise ValueError('A seleção tem cortes duplicados.')
        return clips


@asynccontextmanager
async def lifespan(_app):
    initialize()
    for path in (DATA / 'uploads').glob('*.part'):
        try:
            if path.is_file() and time.time() - path.stat().st_mtime > 86400:
                path.unlink(missing_ok=True)
        except OSError:
            continue
    yield


app = FastAPI(title='Recorte Studio', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware('http')
async def local_origin(request, call_next):
    if request.url.hostname not in ('127.0.0.1', 'localhost', '::1'):
        return JSONResponse({'detail': 'O Recorte Studio aceita apenas o acesso local.'}, status_code=403)
    origin = request.headers.get('origin')
    if origin and urlsplit(origin).netloc != request.headers.get('host'):
        return JSONResponse({'detail': 'Origem não autorizada.'}, status_code=403)
    if request.headers.get('sec-fetch-site') == 'cross-site':
        return JSONResponse({'detail': 'Origem não autorizada.'}, status_code=403)
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


def get_project(db, project_id):
    if not re.fullmatch(ID, project_id):
        raise HTTPException(404, 'Projeto não encontrado.')
    row = db.execute('SELECT * FROM projects WHERE id=?', (project_id,)).fetchone()
    if not row:
        raise HTTPException(404, 'Projeto não encontrado.')
    if not row['source']:
        raise HTTPException(409, 'O vídeo ainda está sendo importado. Acompanhe no Histórico.')
    return project_data(row)


def get_clip(db, project_id, clip_id):
    row = db.execute('SELECT * FROM clips WHERE project_id=? AND id=?', (project_id, clip_id)).fetchone()
    if not row:
        raise HTTPException(404, 'Corte não encontrado.')
    return clip_data(row)


def get_job(db, job_id):
    row = db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, 'Tarefa não encontrada.')
    return row


def describe_project(project):
    folder = project_dir(project['id'])
    return {**project, 'poster': (folder / 'poster.jpg').is_file(),
            'playable': project['media']['direct'] or (folder / 'proxy.mp4').is_file()}


@app.get('/api/status')
def status():
    with connect() as db:
        row = db.execute('SELECT updated FROM heartbeat WHERE id=1').fetchone()
    try:
        ffmpeg_ready = all(os.path.isfile(path) or shutil.which(path) for path in (ffmpeg(), ffprobe()))
    except RuntimeError:
        ffmpeg_ready = False
    return {'worker': bool(row and time.time() - row[0] < 15), 'ffmpeg': ffmpeg_ready, 'youtube_import': True,
            'provider': os.environ.get('RECORTE_SEMANTICS', 'embedding'),
            'whisper': os.environ.get('RECORTE_WHISPER_MODEL', 'base')}


@app.get('/api/projects')
def list_projects():
    with connect() as db:
        rows = db.execute("SELECT p.*, (SELECT COUNT(*) FROM clips c WHERE c.project_id=p.id) AS clip_count FROM projects p WHERE p.source<>'' ORDER BY updated DESC")
        return [describe_project(project_data(row)) for row in rows]


def persist_upload(temp, folder, project_id, source, name, media):
    folder.mkdir()
    moved = folder / source
    try:
        temp.replace(moved)
        with connect(write=True) as db:
            register_source(db, project_id, name, source, media)
            project = get_project(db, project_id)
    except Exception:
        moved.unlink(missing_ok=True)
        folder.rmdir()
        raise
    return describe_project(project)


def youtube_metadata(fetch, url):
    try:
        return fetch(youtube.video_id(url))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.post('/api/youtube/preview')
def youtube_preview(data: YouTubeLink):
    return youtube_metadata(youtube.preview, data.url)


@app.post('/api/youtube/options')
def youtube_options(data: YouTubeAuthorized):
    return youtube.describe_options(youtube_metadata(youtube.inspect, data.url))


@app.post('/api/youtube/import', status_code=202)
def queue_youtube(data: YouTubeImport):
    identity = youtube_metadata(lambda identity: identity, data.url)
    with connect(write=True) as db:
        now = time.time()
        project_id = uuid4().hex
        db.execute('INSERT INTO projects VALUES (?,?,?,?,?,?)',
                   (project_id, youtube.title_text(data.title), '', '{}', now, now))
        return enqueue(db, project_id, 'youtube', {'video': identity, 'height': data.height})


@app.post('/api/projects', status_code=201)
async def upload(request: Request, filename: Annotated[str, Query(min_length=1, max_length=512)]):
    name = re.sub(r'[\x00-\x1f\x7f]', '', re.split(r'[/\\]', filename)[-1]).strip()
    extension = '.' + name.lower().rsplit('.', 1)[-1] if '.' in name else ''
    if extension not in EXTENSIONS:
        raise HTTPException(415, 'Use MP4, MOV, AVI, MKV, WebM, M4V, MPEG ou MPG.')
    if request.headers.get('content-type', '').split(';')[0] != 'application/octet-stream':
        raise HTTPException(415, 'Envie o arquivo como application/octet-stream.')
    limit = max_upload_bytes()
    declared = request.headers.get('content-length')
    if declared and (not declared.isdecimal() or int(declared) > limit):
        raise HTTPException(413, 'O arquivo excede o limite configurado de upload.')
    if declared and int(declared) > shutil.disk_usage(DATA).free:
        raise HTTPException(507, 'Espaço em disco insuficiente para o vídeo.')
    project_id = uuid4().hex
    temp = DATA / 'uploads' / f'{project_id}.part'
    source = f'original{extension}'
    size = 0
    try:
        with temp.open('xb') as stream:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, 'O arquivo excede o limite configurado de upload.')
                if chunk:
                    await run_in_threadpool(stream.write, chunk)
        if not size or (declared and size != int(declared)):
            raise HTTPException(400, 'O envio está vazio ou incompleto.')
        media = await run_in_threadpool(probe, temp)
        browser_codec = media.pop('browser_codec')
        media['direct'] = extension == '.mp4' and browser_codec
        return await run_in_threadpool(persist_upload, temp, project_dir(project_id), project_id, source, name, media)
    except ClientDisconnect:
        raise HTTPException(499, 'Upload interrompido.')
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (TimeoutError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(422, 'A leitura dos metadados demorou demais.') from exc
    except OSError as exc:
        if exc.errno == errno.ENOSPC:
            raise HTTPException(507, 'Espaço em disco insuficiente para o vídeo.') from exc
        raise HTTPException(507, 'Não foi possível gravar ou ler o vídeo no disco.') from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    finally:
        temp.unlink(missing_ok=True)


@app.get('/api/projects/{project_id}')
def detail(project_id: str):
    with connect() as db:
        project = get_project(db, project_id)
        clips = [clip_data(row) for row in db.execute('SELECT * FROM clips WHERE project_id=? ORDER BY position', (project_id,))]
        jobs = project_jobs(db, project_id)
    folder = project_dir(project_id)
    tracking = read_json(folder / 'people.json')
    return {**describe_project(project), 'clips': clips, 'jobs': jobs,
            'transcribed': (folder / 'transcript.json').is_file(), 'people': tracking}


@app.get('/api/projects/{project_id}/words')
def words(project_id: str, start: Seconds = 0, end: Seconds = 10**7):
    with connect() as db:
        get_project(db, project_id)
    transcript = read_json(project_dir(project_id) / 'transcript.json')
    if transcript is None:
        return {'ready': False, 'words': []}
    return {'ready': True, 'words': [word for word in transcript['words'] if word['s'] < end and word['e'] > start]}


@app.get('/api/projects/{project_id}/media/{name}')
def project_media(project_id: str, name: str):
    with connect() as db:
        project = get_project(db, project_id)
    folder = project_dir(project_id)
    if name == 'video':
        path = folder / (project['source'] if project['media']['direct'] else 'proxy.mp4')
        media_type = 'video/mp4'
    elif name == 'poster' or re.fullmatch(r'person-[1-9][0-9]{0,8}', name):
        path = folder / f'{name}.jpg'
        media_type = 'image/jpeg'
    else:
        raise HTTPException(404, 'Mídia não encontrada.')
    if not path.is_file():
        raise HTTPException(404, 'Mídia ainda indisponível.')
    return FileResponse(path, media_type=media_type)


@app.post('/api/projects/{project_id}/manual', status_code=201)
def create_manual(project_id: str, data: ManualRequest):
    with connect(write=True) as db:
        project = get_project(db, project_id)
        try:
            clips = manual_clips(project['media']['duration'], data.mode, data.count, data.length,
                                 data.include, data.exclude, data.ranges, data.lengths)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return add_clips(db, project_id, clips)


def enqueue_unique(db, project_id, kind, payload):
    existing = db.execute("SELECT * FROM jobs WHERE project_id=? AND kind=? AND status IN ('queued','running') ORDER BY created DESC LIMIT 1",
                          (project_id, kind)).fetchone()
    if existing:
        if existing['payload'] == encode(payload):
            return job_data(existing)
        raise HTTPException(409, 'Já existe uma tarefa desse tipo na fila para este projeto.')
    return enqueue(db, project_id, kind, payload)


@app.post('/api/projects/{project_id}/smart', status_code=202)
def create_smart(project_id: str, data: SmartRequest):
    with connect(write=True) as db:
        project = get_project(db, project_id)
        if project['media']['audio_stream'] is None:
            raise HTTPException(422, 'O vídeo precisa de uma faixa de áudio para análise da fala.')
        try:
            allowed_ranges(project['media']['duration'], data.include, data.exclude)
            spec = interpret_request(data.prompt, data.count, data.target, data.maximum)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return enqueue_unique(db, project_id, 'smart', {**spec, 'include': data.include, 'exclude': data.exclude})


@app.post('/api/projects/{project_id}/prepare/{kind}', status_code=202)
def prepare(project_id: str, kind: Literal['transcribe', 'tracking', 'source']):
    with connect(write=True) as db:
        get_project(db, project_id)
        return enqueue_unique(db, project_id, kind, {})


@app.put('/api/projects/{project_id}/clips/{clip_id}')
def save_clip(project_id: str, clip_id: str, data: ClipEdit):
    with connect(write=True) as db:
        project = get_project(db, project_id)
        clip = get_clip(db, project_id, clip_id)
        if data.revision != clip['revision']:
            raise HTTPException(409, 'Este corte mudou em outra edição. Reabra o corte para atualizar a versão.')
        if not 0 <= data.start <= data.end - 0.099999 or data.end > project['media']['duration'] + 0.001:
            raise HTTPException(422, 'Selecione um trecho de pelo menos 0,1 s dentro do vídeo.')
        duration = data.end - data.start
        if any(layer.start >= duration or (layer.end is not None and layer.end <= layer.start) for layer in data.layers):
            raise HTTPException(422, 'Cada texto precisa começar dentro do corte e terminar depois do início.')
        body = {**clip, **data.model_dump(exclude={'revision'})}
        body.pop('id')
        body.pop('revision')
        body['start'] = round(data.start, 3)
        body['end'] = min(round(data.end, 3), project['media']['duration'])
        if body == {key: value for key, value in clip.items() if key not in ('id', 'revision')}:
            return clip
        db.execute('UPDATE clips SET revision=revision+1, body=? WHERE id=?', (encode(body), clip_id))
        db.execute('UPDATE projects SET updated=? WHERE id=?', (time.time(), project_id))
        return get_clip(db, project_id, clip_id)


@app.delete('/api/projects/{project_id}/clips/{clip_id}', status_code=204)
def delete_clip(project_id: str, clip_id: str):
    with connect(write=True) as db:
        get_clip(db, project_id, clip_id)
        db.execute('DELETE FROM clips WHERE id=?', (clip_id,))
        db.execute('UPDATE projects SET updated=? WHERE id=?', (time.time(), project_id))


@app.post('/api/projects/{project_id}/export', status_code=202)
def export(project_id: str, data: ExportRequest):
    crf, speed = {'high': (17, 'medium'), 'balanced': (21, 'fast'), 'small': (27, 'veryfast')}[data.quality]
    with connect(write=True) as db:
        get_project(db, project_id)
        clips = [get_clip(db, project_id, identity) for identity in data.clips]
        if data.captions == 'off':
            for clip in clips:
                clip['captions'] = False
        return enqueue(db, project_id, 'export', {'clips': clips, 'settings': {'resolution': data.resolution,
                       'crf': crf, 'speed': speed, 'zip': data.zip}})


@app.post('/api/projects/{project_id}/clips/{clip_id}/preview', status_code=202)
def preview(project_id: str, clip_id: str):
    with connect(write=True) as db:
        get_project(db, project_id)
        clip = get_clip(db, project_id, clip_id)
        return enqueue(db, project_id, 'preview', {'clips': [clip], 'settings': {'resolution': '480', 'crf': 24, 'speed': 'ultrafast', 'zip': False}})


@app.get('/api/jobs')
def list_jobs():
    with connect() as db:
        rows = db.execute('SELECT j.*,p.name AS project_name FROM jobs j JOIN projects p ON p.id=j.project_id ORDER BY j.created DESC LIMIT 500')
        return [job_data(row) for row in rows]


@app.post('/api/jobs/{job_id}/cancel')
def cancel(job_id: str):
    with connect(write=True) as db:
        row = get_job(db, job_id)
        if row['status'] == 'queued':
            db.execute("UPDATE jobs SET cancel=1, status='cancelled', stage='Cancelado', eta=NULL, finished=? WHERE id=?", (time.time(), job_id))
        elif row['status'] == 'running':
            db.execute("UPDATE jobs SET cancel=1, stage='Cancelando', eta=NULL WHERE id=?", (job_id,))
        return job_data(get_job(db, job_id))


@app.post('/api/jobs/{job_id}/resume')
def resume(job_id: str):
    with connect(write=True) as db:
        row = get_job(db, job_id)
        if row['status'] in ('cancelled', 'failed'):
            progress = row['progress'] if row['kind'] in ('export', 'preview') else 0
            db.execute("UPDATE jobs SET cancel=0, status='queued', stage='Na fila', progress=?, error=NULL, eta=NULL, finished=NULL WHERE id=?", (progress, job_id))
        return job_data(get_job(db, job_id))


@app.get('/api/jobs/{job_id}/files/{name}')
def job_file(job_id: str, name: str, download: bool = False):
    with connect() as db:
        job = job_data(get_job(db, job_id))
    types = {'job.log': 'text/plain; charset=utf-8'}
    if job['result'].get('zip'):
        types['cortes.zip'] = 'application/zip'
    types.update({entry['name']: 'video/mp4' for entry in job['result'].get('files', [])})
    if name not in types:
        raise HTTPException(404, 'Arquivo não encontrado.')
    path = job_dir(job['project_id'], job_id) / name
    if not path.is_file():
        raise HTTPException(404, 'Arquivo ainda indisponível.')
    return FileResponse(path, media_type=types[name], filename=name if download else None)


if (ROOT / 'dist' / 'assets').is_dir():
    app.mount('/assets', StaticFiles(directory=ROOT / 'dist' / 'assets'), name='assets')


@app.get('/', include_in_schema=False)
def home():
    path = ROOT / 'dist' / 'index.html'
    if not path.is_file():
        return JSONResponse({'detail': 'Compile a interface com npm run build ou abra o servidor Vite.'}, status_code=503)
    return FileResponse(path, headers={'Cache-Control': 'no-cache'})
