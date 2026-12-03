import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from studio import api, store, worker, youtube
from studio.media import ffmpeg
from studio.youtube_probe import PublicYoutubeIE, YoutubeIE


ID = 'aqz-KE-bpKQ'
URL = youtube.watch_url(ID)


def stream(**overrides):
    return {'url': 'https://rr1.example.googlevideo.com/videoplayback', 'protocol': 'https',
            'height': 144, 'vcodec': 'avc1', 'acodec': 'mp4a', 'ext': 'mp4', **overrides}


def metadata(**overrides):
    return {'id': ID, 'title': 'Trecho de teste', 'duration': 2, 'availability': 'public',
            'age_limit': 0, 'live_status': 'not_live', 'formats': [stream()], **overrides}


class StreamResponse:
    status_code = 200

    def __init__(self, content):
        self.content = content
        self.headers = {'content-type': 'video/mp4', 'content-length': str(len(content))}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def iter_content(self, chunk_size):
        for index in range(0, len(self.content), chunk_size):
            yield self.content[index:index + chunk_size]


class YouTubeTest(unittest.TestCase):
    def test_link_formats_and_reject_lookalikes(self):
        for link in (URL, f'youtu.be/{ID}?si=token', f'https://youtube.com/shorts/{ID}',
                     f'https://m.youtube.com/live/{ID}', f'https://www.youtube.com/embed/{ID}'):
            self.assertEqual(youtube.video_id(link), ID)
        for link in ('https://youtube.com.evil.test/watch?v=' + ID, f'https://youtube.com@evil.test/{ID}',
                     f'https://youtube.com:8443/watch?v={ID}', 'https://youtube.com/playlist?list=foo',
                     f'https://youtu.be/{ID}/extra', URL + f'&v={ID}', 'file:///etc/passwd'):
            with self.subTest(link=link), self.assertRaises(ValueError):
                youtube.video_id(link)

    def test_reject_restricted_metadata_and_player_responses(self):
        for info in (metadata(availability='private'), metadata(availability='unlisted'),
                     metadata(availability='subscriber_only'), metadata(has_drm=True), metadata(age_limit=18),
                     metadata(live_status='is_live'), metadata(id='aaaaaaaaaaa')):
            with patch.object(youtube.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=json.dumps(info))):
                with self.assertRaises(ValueError):
                    youtube.inspect(ID)
        extractor = PublicYoutubeIE()
        extractor.require_public_playback({'playabilityStatus': {'status': 'OK'}})
        for status in ('LOGIN_REQUIRED', 'AGE_CHECK_REQUIRED', 'UNPLAYABLE', 'LIVE_STREAM_OFFLINE'):
            with self.assertRaises(RuntimeError):
                extractor.require_public_playback({'playabilityStatus': {'status': status}})
        with (patch.object(extractor, '_search_json', return_value={'playabilityStatus': {'status': 'AGE_CHECK_REQUIRED'}}),
              patch.object(YoutubeIE, '_extract_player_responses') as fallbacks):
            with self.assertRaises(RuntimeError):
                extractor._extract_player_responses(['visionos'], ID, '', 'web', {}, False)
            fallbacks.assert_not_called()

    def test_quality_requires_video_audio_and_public_cdn(self):
        items = [stream(height=360), stream(height=720, acodec='none'), stream(height=None, vcodec='none'),
                 stream(height=1080, has_drm=True), stream(height=2160, url='https://googlevideo.com.evil.test/video'),
                 stream(height=4320, protocol='m3u8_native')]
        options = youtube.qualities(metadata(formats=items))
        self.assertEqual(sorted(options), [360, 720])
        self.assertEqual(len(options[720]), 2)

    def test_worker_imports_to_the_same_editor_and_exports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            media = root / 'fixture.mp4'
            subprocess.run([ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=256x144:rate=20',
                            '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '2', '-c:v', 'libx264',
                            '-c:a', 'aac', str(media)], check=True, capture_output=True)
            data = root / 'storage'
            with (patch.multiple(store, DATA=data, PROJECTS=data / 'projects', MODELS=data / 'models'),
                  patch.object(api, 'DATA', data), TestClient(api.app, base_url='http://127.0.0.1') as client):
                request = {'url': URL, 'title': 'Trecho de teste', 'height': 144}
                self.assertEqual(client.post('/api/youtube/import', json={**request, 'authorized': False}).status_code, 422)
                self.assertEqual(client.post('/api/youtube/preview', json={'url': 'https://example.com/'}).status_code, 422)
                with (patch.object(youtube, 'inspect', return_value=metadata()),
                      patch.object(youtube.requests, 'get', return_value=StreamResponse(media.read_bytes())) as download):
                    options = client.post('/api/youtube/options', json={'url': URL, 'authorized': True})
                    self.assertEqual(options.json(), {'duration': 2, 'qualities': [144]})
                    job = client.post('/api/youtube/import', json={**request, 'authorized': True})
                    self.assertEqual(job.status_code, 202)
                    project = job.json()['project_id']
                    route = '/api/projects/' + project
                    self.assertEqual(client.get('/api/projects').json(), [])
                    self.assertEqual(client.get(route).status_code, 409)
                    worker.run_job(worker.claim())
                    download.assert_called_once()
                self.assertEqual(client.get(route).status_code, 200)
                self.assertEqual(client.get(route + '/media/video', headers={'Range': 'bytes=0-31'}).status_code, 206)
                result = client.post(route + '/manual', json={'mode': 'sequence', 'count': 2, 'length': 1})
                self.assertEqual(result.status_code, 201)
                export = client.post(route + '/export', json={'clips': [clip['id'] for clip in result.json()],
                                                              'captions': 'off', 'zip': True}).json()
                worker.run_job(worker.claim())
                completed = next(item for item in client.get('/api/jobs').json() if item['id'] == export['id'])
                self.assertEqual(completed['status'], 'done', completed.get('error'))
                self.assertEqual(len(completed['result']['files']), 2)
                self.assertTrue(completed['result']['zip'])


if __name__ == '__main__':
    unittest.main()
