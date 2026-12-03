import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get('RECORTE_DATA', ROOT / 'data')).resolve()
PROJECTS = DATA / 'projects'
MODELS = Path(os.environ.get('RECORTE_MODELS', DATA / 'models')).resolve()
SCHEMA = '''
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL,
    media TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS clips (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
    position INTEGER NOT NULL, revision INTEGER NOT NULL DEFAULT 1, body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS clip_order ON clips(project_id, position);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), kind TEXT NOT NULL,
    status TEXT NOT NULL, progress REAL NOT NULL DEFAULT 0, stage TEXT NOT NULL,
    eta REAL, payload TEXT NOT NULL, result TEXT NOT NULL DEFAULT '{}',
    error TEXT, cancel INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL,
    started REAL, finished REAL
);
CREATE INDEX IF NOT EXISTS job_project ON jobs(project_id, created);
CREATE INDEX IF NOT EXISTS job_queue ON jobs(status, created);
CREATE TABLE IF NOT EXISTS heartbeat (id INTEGER PRIMARY KEY CHECK (id=1), updated REAL NOT NULL);
'''


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


@contextmanager
def connect(write=False):
    db = sqlite3.connect(DATA / 'studio.sqlite3', timeout=20)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    try:
        if write:
            db.execute('BEGIN IMMEDIATE')
        yield db
        if write:
            db.commit()
    finally:
        db.close()


def initialize():
    PROJECTS.mkdir(parents=True, exist_ok=True)
    MODELS.mkdir(parents=True, exist_ok=True)
    (DATA / 'uploads').mkdir(exist_ok=True)
    with connect() as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript(SCHEMA)


def project_dir(project_id):
    return PROJECTS / project_id


def max_upload_bytes():
    return int(os.environ.get('RECORTE_MAX_UPLOAD_BYTES', str(100 * 1024**3)))


def job_dir(project_id, job_id):
    return project_dir(project_id) / 'jobs' / job_id


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return default


def save_json(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(encode(value), encoding='utf-8')
    temp.replace(path)


def project_data(row):
    return {**dict(row), 'media': json.loads(row['media'])}


def clip_data(row):
    return {**json.loads(row['body']), 'id': row['id'], 'revision': row['revision']}


def job_data(row):
    job = dict(row)
    job.pop('payload')
    job['cancel'] = bool(job['cancel'])
    job['result'] = json.loads(job['result'])
    return job


def add_clips(db, project_id, clips):
    start = db.execute('SELECT COALESCE(MAX(position), 0) FROM clips WHERE project_id=?', (project_id,)).fetchone()[0]
    items = []
    for position, clip in enumerate(clips, start + 1):
        clip_id = uuid4().hex
        db.execute('INSERT INTO clips(id,project_id,position,body) VALUES (?,?,?,?)',
                   (clip_id, project_id, position, encode(clip)))
        items.append({**clip, 'id': clip_id, 'revision': 1})
    db.execute('UPDATE projects SET updated=? WHERE id=?', (time.time(), project_id))
    return items


def enqueue(db, project_id, kind, payload):
    job_id = uuid4().hex
    db.execute('INSERT INTO jobs(id,project_id,kind,status,stage,payload,created) VALUES (?,?,?,?,?,?,?)',
               (job_id, project_id, kind, 'queued', 'Na fila', encode(payload), time.time()))
    return job_data(db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone())


def register_source(db, project_id, name, source, media):
    now = time.time()
    saved = db.execute('''INSERT INTO projects VALUES (?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET name=excluded.name, source=excluded.source,
            media=excluded.media, updated=excluded.updated WHERE projects.source='' ''',
        (project_id, name, source, encode(media), now, now))
    if not saved.rowcount:
        raise RuntimeError('O projeto já possui um vídeo original.')
    enqueue(db, project_id, 'source', {})


def project_jobs(db, project_id):
    rows = db.execute('SELECT * FROM jobs WHERE project_id=? ORDER BY created DESC', (project_id,))
    return [job_data(row) for row in rows]
