from __future__ import annotations

import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from engine import EngineState
from jobs import EngineError, Job, JobManager
from core import DownloadOptions
from server import AlreadyRunning, LocalDownloaderServer, create_server


class ServerApiTests(unittest.TestCase):
    def setUp(self) -> None:
        manager = JobManager(Path(__file__).resolve())
        self.server = LocalDownloaderServer(("127.0.0.1", 0), manager)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request_json(self, path: str, body: dict[str, object], *, origin: str | None = None):
        request = Request(
            self.base + path,
            data=json.dumps(body).encode("utf-8"),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Origin": origin or self.base,
            },
        )
        with urlopen(request, timeout=3) as response:
            return response.status, json.loads(response.read())

    def request_get_json(self, path: str):
        with urlopen(self.base + path, timeout=3) as response:
            return response.status, json.loads(response.read())

    def test_serves_product_ui_and_security_headers(self) -> None:
        with urlopen(self.base + "/", timeout=3) as response:
            html = response.read().decode("utf-8")
            self.assertIn("MediaDrop", html)
            self.assertIn('id="job-list"', html)
            self.assertNotIn('id="rights-confirmed"', html)
            self.assertEqual(response.headers["X-Frame-Options"], "DENY")

    def test_serves_english_ui_with_korean_language_option(self) -> None:
        with urlopen(self.base + "/", timeout=3) as response:
            html = response.read().decode("utf-8")
        self.assertIn('<html lang="en">', html)
        self.assertIn('id="language"', html)
        self.assertIn('lang="en">English</option>', html)
        self.assertIn('lang="ko">한국어</option>', html)
        self.assertIn('src="/i18n.js"', html)
        with urlopen(self.base + "/i18n.js", timeout=3) as response:
            self.assertIn("javascript", response.headers["Content-Type"])
            self.assertIn("새 다운로드", response.read().decode("utf-8"))

    def test_lists_empty_queue_with_concurrency_metadata(self) -> None:
        status, payload = self.request_get_json("/api/jobs")
        self.assertEqual(status, 200)
        self.assertEqual(payload["jobs"], [])
        self.assertEqual(payload["runningCount"], 0)
        self.assertEqual(payload["maxConcurrent"], 2)

    def test_inspects_normalized_single_video(self) -> None:
        video = {"id": "dQw4w9WgXcQ", "title": "Test", "duration": 10}
        with patch("server.inspect_with_worker", return_value=video) as inspect:
            status, payload = self.request_json("/api/inspect", {"url": "https://youtu.be/dQw4w9WgXcQ"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["video"]["title"], "Test")
        inspect.assert_called_once()
        self.assertEqual(inspect.call_args.args[0], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")

    def test_social_inspection_preserves_media_choices(self) -> None:
        video = {"platform": "Instagram", "id": "one", "items": [{"id": "one", "mediaIndex": 1}, {"id": "two", "mediaIndex": 2}]}
        with patch("server.inspect_with_worker", return_value=video) as inspect:
            status, payload = self.request_json("/api/inspect", {"url": "https://instagram.com/p/ABC/?igsh=tracking"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["video"]["items"][1]["id"], "two")
        self.assertEqual(inspect.call_args.args[0], "https://www.instagram.com/p/ABC/")

    def test_social_job_api_preserves_selection_and_rejects_invalid_indices(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            body = {"url": "https://x.com/creator/status/123456", "mode": "video", "outputDir": directory,
                    "mediaIndex": 2, "mediaId": "selected-video"}
            with patch("server.LocalRequestHandler._find_ffmpeg", return_value="ffmpeg"), patch.object(self.server.manager, "_dispatch"):
                status, payload = self.request_json("/api/jobs", body)
                self.assertEqual(status, 202)
                job = self.server.manager.get(payload["id"])
                self.assertEqual(job.options.media_index, 2)
                self.assertEqual(job.options.media_id, "selected-video")
                self.assertEqual(payload["platform"], "X")
                with self.assertRaises(HTTPError) as invalid:
                    self.request_json("/api/jobs", {**body, "mediaIndex": -1})
                self.assertEqual(invalid.exception.code, 400)
                invalid.exception.close()
                self.server.manager.shutdown()

    def test_inspection_failure_tells_what_is_known_about_updates(self) -> None:
        failure = EngineError("failed", EngineState("2026.12.12", True))
        with patch("server.inspect_with_worker", side_effect=failure), self.assertRaises(HTTPError) as failed:
            self.request_json("/api/inspect", {"url": "https://youtu.be/dQw4w9WgXcQ"})
        self.assertEqual(json.loads(failed.exception.read()),
                         {"error": "failed", "engine": {"version": "2026.12.12", "checked": True}})
        failed.exception.close()

    def watch(self, **waits) -> threading.Thread:
        watcher = threading.Thread(target=self.server.stop_when_unused, kwargs=waits, daemon=True)
        watcher.start()
        return watcher

    def test_stops_only_after_tabs_are_closed_and_downloads_done(self) -> None:
        with patch.object(self.server.manager, "has_active", return_value=True) as active:
            watcher = self.watch(first_wait=None, wait=0.6)
            watcher.join(1)
            self.assertTrue(watcher.is_alive(), "stopped before the first tab was open")
            page = urlopen(self.base + "/api/alive", timeout=3)
            page.readline()
            active.return_value = False
            watcher.join(1.5)
            self.assertTrue(watcher.is_alive(), "stopped while a tab was open")
            active.return_value = True
            page.close()
            watcher.join(3)
            self.assertTrue(watcher.is_alive(), "stopped during a download")
            active.return_value = False
            watcher.join(5)
            self.assertFalse(watcher.is_alive(), "still running without a tab or a download")

    def test_stops_if_no_tab_ever_opens(self) -> None:
        watcher = self.watch(first_wait=0.5)
        watcher.join(5)
        self.assertFalse(watcher.is_alive())

    def test_second_start_finds_the_running_server(self) -> None:
        with self.assertRaises(AlreadyRunning) as running:
            create_server(self.server.server_port)
        self.assertEqual(running.exception.port, self.server.server_port)

    def test_port_of_another_program_is_skipped(self) -> None:
        with socket.create_server(("127.0.0.1", 0)) as other, patch("server.is_mediadrop", return_value=False):
            port = other.getsockname()[1]
            server = create_server(port)
            self.addCleanup(server.server_close)
            self.assertGreater(server.server_port, port)

    def test_rejects_cross_origin_requests(self) -> None:
        with self.assertRaises(HTTPError) as blocked:
            self.request_json("/api/inspect", {"url": "https://youtu.be/dQw4w9WgXcQ"}, origin="https://evil.example")
        self.assertEqual(blocked.exception.code, 403)
        blocked.exception.close()

    def test_retry_endpoint_queues_existing_failed_job_without_request_options(self) -> None:
        new_job = Job(
            id="new-job",
            output_dir=Path.cwd(),
            temp_dir=Path.cwd() / ".mediadrop" / "new-job",
        )
        with patch("server.LocalRequestHandler._find_ffmpeg", return_value="ffmpeg"):
            with patch.object(self.server.manager, "get", return_value=new_job), patch.object(self.server.manager, "retry", return_value=new_job) as retry:
                status, payload = self.request_json("/api/jobs/failed-job/retry", {})
        self.assertEqual(status, 202)
        self.assertEqual(payload["id"], "new-job")
        retry.assert_called_once_with("failed-job")

    def test_instagram_images_can_queue_and_retry_without_ffmpeg(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            body = {"url": "https://instagram.com/p/ABC/", "mode": "image", "outputDir": directory,
                    "mediaIndex": 3, "mediaId": "photo-three"}
            with patch("server.LocalRequestHandler._find_ffmpeg", return_value=None), patch.object(self.server.manager, "_dispatch"):
                status, payload = self.request_json("/api/jobs", body)
                self.assertEqual(status, 202)
                job = self.server.manager.get(payload["id"])
                self.assertEqual(job.options, DownloadOptions("image", media_index=3, media_id="photo-three"))
                self.assertEqual(payload["formatLabel"], "image-original")
                job.status = "failed"
                status, retry = self.request_json(f"/api/jobs/{job.id}/retry", {})
                self.assertEqual(status, 202)
                self.assertEqual(self.server.manager.get(retry["id"]).options, job.options)
                for url in ("https://x.com/creator/status/123", "https://youtu.be/dQw4w9WgXcQ"):
                    with self.assertRaises(HTTPError) as invalid:
                        self.request_json("/api/jobs", {**body, "url": url})
                    self.assertEqual(invalid.exception.code, 400)
                    invalid.exception.close()
                self.server.manager.shutdown()


if __name__ == "__main__":
    unittest.main()
