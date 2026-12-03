import argparse
import logging
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from uuid import uuid4

import uvicorn

from .store import DATA, initialize


def main():
    parser = argparse.ArgumentParser(description='Recorte Studio')
    parser.add_argument('command', choices=['serve', 'worker', 'api', 'prepare'])
    parser.add_argument('--port', default=8765, type=int)
    parser.add_argument('--open', action='store_true')
    parser.add_argument('--parent', type=int)
    parser.add_argument('--stop-file', type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    initialize()
    if args.command == 'prepare':
        from .intelligence import embedding_model, prepare_face_model, whisper_model
        failures = []
        for name, load in [('Whisper', whisper_model), ('Modelo semântico', embedding_model), ('YuNet', prepare_face_model)]:
            print(f'Preparando {name}...', flush=True)
            try:
                load()
            except Exception as error:
                print(f'{name}: {error}', file=sys.stderr)
                failures.append(name)
        return bool(failures)
    if args.command == 'worker':
        from .worker import work_forever
        work_forever(args.parent, args.stop_file)
        return 0
    worker, stop_path = None, None
    if args.command == 'serve':
        stop_path = DATA / f'.worker-stop-{uuid4().hex}'
        worker = subprocess.Popen([sys.executable, '-m', 'studio', 'worker', '--parent', str(os.getpid()), '--stop-file', str(stop_path)],
                                  creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0)
    if args.open:
        timer = threading.Timer(1.2, lambda: webbrowser.open(f'http://127.0.0.1:{args.port}'))
        timer.daemon = True
        timer.start()
    try:
        uvicorn.run('studio.api:app', host='127.0.0.1', port=args.port, access_log=False, timeout_graceful_shutdown=3)
    finally:
        if worker and worker.poll() is None:
            stop_path.touch()
            try:
                worker.wait(12)
            except subprocess.TimeoutExpired:
                worker.terminate()
                worker.wait()
            finally:
                stop_path.unlink(missing_ok=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
