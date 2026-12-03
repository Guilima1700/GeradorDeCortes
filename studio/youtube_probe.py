"""Run the pinned yt-dlp extractor with public-playability checks before fallback logic."""

import json
import sys

from yt_dlp import YoutubeDL
from yt_dlp.extractor.youtube import YoutubeIE
from yt_dlp.globals import plugin_dirs


class PublicYoutubeIE(YoutubeIE):
    @classmethod
    def ie_key(cls):
        return YoutubeIE.ie_key()

    def fetch_po_token(self, *args, **kwargs):
        return None

    def require_public_playback(self, response):
        if (not response or response.get('playabilityStatus', {}).get('status') != 'OK'
                or self._is_agegated(response)):
            raise RuntimeError('O YouTube restringiu a reprodução pública deste vídeo.')

    def _extract_player_responses(self, clients, video_id, webpage, webpage_client, webpage_ytcfg, is_premium_subscriber):
        initial = self._search_json(self._YT_INITIAL_PLAYER_RESPONSE_RE, webpage or '',
                                    'public player response', video_id, fatal=False)
        self.require_public_playback(initial)
        return super()._extract_player_responses(clients, video_id, webpage, webpage_client, webpage_ytcfg,
                                                  is_premium_subscriber)

    def _extract_player_response(self, *args, **kwargs):
        response = super()._extract_player_response(*args, **kwargs)
        self.require_public_playback(response)
        return response


def main(url):
    sys.stdout.reconfigure(encoding='utf-8')
    plugin_dirs.value = []
    settings = {'quiet': True, 'no_warnings': True, 'noplaylist': True, 'cachedir': False,
                'js_runtimes': {}, 'remote_components': set(), 'socket_timeout': 8, 'extractor_retries': 0,
                'ignore_no_formats_error': True, 'extractor_args': {'youtube': {'player_client': ['visionos']}}}
    with YoutubeDL(settings, auto_init=False) as downloader:
        downloader.add_info_extractor(PublicYoutubeIE())
        info = downloader.extract_info(url, download=False, process=False)
        print(json.dumps(downloader.sanitize_info(info), ensure_ascii=False))


if __name__ == '__main__':
    main(sys.argv[1])
