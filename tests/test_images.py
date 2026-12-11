from __future__ import annotations

import base64
import functools
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

from core import DownloadOptions, UserError, build_worker_config, parse_download_options
from test_worker import QuietHandler
from worker import _image_extension, _instagram_image_url, _instagram_product_entries, download, inspect_video


URL = "https://www.instagram.com/p/ABC/"
CDN = "https://scontent.cdninstagram.com/photo.png"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aP1cAAAAASUVORK5CYII=")


class ImageTests(unittest.TestCase):
    def test_images_share_carousel_indices_with_videos_and_use_largest_candidate(self):
        product = {"user": {"username": "creator"}, "carousel_media": [
            {"image_versions2": {"candidates": [
                {"url": CDN + "?small", "width": 320, "height": 320},
                {"url": CDN, "width": 1080, "height": 1080}]}},
            {"media_type": 2, "video_versions": [{"url": "video"}]},
            {"media_type": 2, "image_versions2": {"candidates": [{"url": CDN}]}},
            {"image_versions2": {"candidates": [{"url": CDN, "width": 720, "height": 1080}]}},
        ]}
        videos = {"_type": "playlist", "entries": [
            {"id": "one"}, {"id": "two", "formats": [{"url": "video"}]}, {"id": "cover"}, {"id": "four"}]}
        entries = _instagram_product_entries(product, videos)
        self.assertEqual([item["media_index"] for item in entries], [1, 2, 4])
        self.assertEqual([item["media_type"] for item in entries], ["image", "video", "image"])
        self.assertEqual(entries[0]["image_url"], CDN)
        self.assertEqual(entries[0]["width"], 1080)
        with patch("worker._instagram_entries", return_value=entries), patch("worker.emit") as emit:
            self.assertEqual(inspect_video(URL), 0)
        self.assertEqual([item["type"] for item in emit.call_args.kwargs["video"]["items"]], ["image", "video", "image"])

    def test_image_config_and_response_validation(self):
        self.assertEqual(parse_download_options({"mode": "image"}).label, "image-original")
        for header, ext in ((PNG, "png"), (b"\xff\xd8\xffjpeg", "jpg"), (b"RIFF1234WEBP", "webp")):
            self.assertEqual(_image_extension(header), ext)
        with self.assertRaises(UserError):
            _image_extension(b"<html>Login required</html>")
        self.assertTrue(_instagram_image_url(CDN))
        for url in ("http://scontent.cdninstagram.com/a.jpg", "https://cdninstagram.com.evil.test/a.jpg", "https://127.0.0.1/a.jpg"):
            self.assertFalse(_instagram_image_url(url))

    def test_download_selected_image_preserves_bytes_and_existing_files_and_cleans_failures(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "fixture.png").write_bytes(PNG)
            (root / "bad.html").write_bytes(b"<html>Login required</html>")
            http = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=directory))
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            entries = [{"id": "one", "media_index": 1, "media_type": "image", "image_url": CDN + "?wrong"},
                       {"id": "two", "media_index": 3, "media_type": "image", "image_url": CDN}]
            output = root / "output"
            output.mkdir()
            requested = []
            fixture = "fixture.png"

            def open_fixture(request, **kwargs):
                requested.append(request.full_url)
                response = urlopen(f"http://127.0.0.1:{http.server_port}/{fixture}", **kwargs)
                response.geturl = lambda: request.full_url
                return response

            def run(media_id="two", media_index=3):
                staging = output / ".mediadrop" / "test"
                staging.mkdir(parents=True)
                path = staging / "job.json"
                config = build_worker_config(url=URL, options=DownloadOptions("image", media_index=media_index, media_id=media_id),
                                             output_dir=output, temp_dir=staging)
                path.write_text(json.dumps(config), encoding="utf-8")
                with patch("worker._instagram_entries", return_value=entries), patch("worker.urlopen", side_effect=open_fixture), patch("worker.emit") as emit:
                    result = download(path)
                self.assertFalse(staging.exists())
                return result, emit

            try:
                result, emit = run()
                self.assertEqual(result, 0, emit.call_args_list)
                saved = output / "Instagram-two [image-original].png"
                self.assertEqual(saved.read_bytes(), PNG)
                self.assertEqual(requested, [CDN])
                saved.write_bytes(b"existing file")
                result, emit = run()
                self.assertEqual(result, 0)
                self.assertTrue(emit.call_args.kwargs["alreadyExisted"])
                self.assertEqual(saved.read_bytes(), b"existing file")
                requested.clear()
                for media_id, index in (("changed", 3), ("one", 2), ("", None)):
                    result, emit = run(media_id, index)
                    self.assertEqual(result, 1)
                    self.assertEqual(requested, [])
                fixture = "bad.html"
                result, emit = run()
                self.assertEqual(result, 1)
                self.assertEqual(saved.read_bytes(), b"existing file")
            finally:
                http.shutdown()
                http.server_close()
                thread.join(timeout=2)
