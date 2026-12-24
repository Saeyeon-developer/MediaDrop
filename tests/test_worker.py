from __future__ import annotations

import functools
import json
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from core import DownloadOptions, UserError, build_worker_config
from worker import QuietLogger, _extraction_options, _media_entries, _select_media, _validate_media, download, inspect_video


URL = "https://x.com/i/web/status/123456"


def video(video_id: str, *, url: str = "https://video.example/clip.mp4", ext: str = "mp4") -> dict:
    return {
        "id": video_id, "title": f"Clip {video_id}", "duration": 1,
        "extractor": "twitter", "extractor_key": "Twitter", "webpage_url": URL,
        "formats": [{"format_id": "http", "url": url, "ext": ext, "protocol": "http",
                     "width": 160, "height": 90, "vcodec": "vp9" if ext == "webm" else "h264",
                     "acodec": "opus" if ext == "webm" else "aac"}],
    }


class WorkerSelectionTests(unittest.TestCase):
    def test_inspection_returns_platform_and_multiple_video_choices(self) -> None:
        class Extractor:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def extract_info(self, url, download):
                return {"_type": "playlist", "entries": [video("one"), video("two")]}

        with patch("worker._require_yt_dlp") as module, patch("worker.emit") as emit:
            module.return_value.YoutubeDL.return_value = Extractor()
            self.assertEqual(inspect_video("https://twitter.com/creator/status/123456"), 0)
        summary = emit.call_args.kwargs["video"]
        self.assertEqual(summary["platform"], "X")
        self.assertEqual([item["mediaIndex"] for item in summary["items"]], [1, 2])
        self.assertEqual(summary["webpageUrl"], URL)

    def test_reports_missing_qualities_and_the_reason(self) -> None:
        no_runtime = ("[youtube] No supported JavaScript runtime could be found. YouTube extraction without a "
                      "JS runtime has been deprecated, and some formats may be missing. See https://example.org")
        unsolved = "[youtube] abc: n challenge solving failed: Some (or all) formats may be missing. Ensure ..."
        for warnings, expected in (([], None), (["[youtube] something else"], None), ([unsolved], "formats"),
                                   ([no_runtime, unsolved], "runtime"), ([unsolved, no_runtime], "runtime")):
            with self.subTest(warnings=warnings):
                logger = QuietLogger()
                for warning in warnings:
                    logger.warning(warning)
                self.assertEqual(logger.limited, expected)

    def test_installed_engine_knows_the_javascript_programs(self) -> None:
        import yt_dlp
        import yt_dlp_ejs  # noqa: F401  (solves the challenges, comes with yt-dlp[default])

        logger = QuietLogger()
        with patch.object(logger, "warning") as warning, yt_dlp.YoutubeDL(_extraction_options(logger)) as downloader:
            self.assertEqual(set(downloader.params["js_runtimes"]), {"deno", "node"})
        warning.assert_not_called()

    def test_failures_name_the_engine_only_if_an_update_could_help(self) -> None:
        for message, named in (("HTTP Error 403: Forbidden", True), ("Private video", False)):
            with self.subTest(message=message), patch("worker._require_yt_dlp", side_effect=RuntimeError(message)), \
                    patch("worker.engine.current_version", return_value="1.2.3"), patch("worker.emit") as emit:
                self.assertEqual(inspect_video(URL), 1)
                self.assertEqual(emit.call_args.kwargs.get("engine"), "1.2.3" if named else None)

    def test_preserves_selection_indices_when_photos_are_skipped(self) -> None:
        info = {"_type": "playlist", "entries": [
            {"id": "photo", "url": "https://image.example/a.jpg", "ext": "jpg"}, video("one"), video("two")
        ]}
        self.assertEqual([index for index, _ in _media_entries(info)], [2, 3])
        self.assertEqual(_select_media(info, {"media_index": "3", "media_id": "two"})["id"], "two")
        for config in ({}, {"media_index": "1"}, {"media_index": "3", "media_id": "old-id"}):
            with self.subTest(config=config), self.assertRaises(UserError):
                _select_media(info, config)

    def test_rejects_photo_only_live_private_and_drm_media(self) -> None:
        with self.assertRaises(UserError):
            _media_entries({"id": "photo", "url": "https://image.example/a.jpg", "ext": "jpg"})
        for fields in ({"is_live": True}, {"availability": "needs_auth"}, {"age_limit": 18}, {"has_drm": True}):
            with self.subTest(fields=fields), self.assertRaises(UserError):
                _validate_media({**video("one"), **fields})


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg integration requires ffmpeg and ffprobe")
class WorkerDownloadTests(unittest.TestCase):
    def test_reselects_single_file_after_inspection_selected_separate_streams(self) -> None:
        import yt_dlp

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "fixture.mp4"
            flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=160x90:d=0.3",
                "-f", "lavfi", "-i", "sine=frequency=800:duration=0.3", "-c:v", "libx264", "-c:a", "aac",
                "-shortest", "-y", str(source),
            ], check=True, timeout=20, creationflags=flags, capture_output=True)
            http = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(root)))
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                media_url = f"http://127.0.0.1:{http.server_port}/fixture.mp4"
                info = video("chosen", url=media_url)
                direct = info["formats"][0]
                info["formats"] = [direct,
                    {**direct, "format_id": "video", "ext": "webm", "vcodec": "vp9", "acodec": "none"},
                    {**direct, "format_id": "audio", "ext": "webm", "vcodec": "none", "acodec": "opus"},
                ]
                with yt_dlp.YoutubeDL({"quiet": True, "format": "bv+ba"}) as downloader:
                    inspected = downloader.process_ie_result(info, download=False)
                self.assertEqual(len(inspected["requested_formats"]), 2)
                staging = root / ".mediadrop" / "regression"
                staging.mkdir(parents=True)
                config_path = staging / "job.json"
                config_path.write_text(json.dumps(build_worker_config(
                    url=URL, options=DownloadOptions(mode="video"), output_dir=root, temp_dir=staging,
                )), encoding="utf-8")
                with patch.object(yt_dlp.YoutubeDL, "extract_info", return_value=inspected), patch("worker.emit") as emit:
                    self.assertEqual(download(config_path), 0, str(emit.call_args_list))
                completed = next(call.kwargs for call in emit.call_args_list if call.args == ("complete",))
                self.assertEqual(Path(completed["outputPath"]).read_bytes(), source.read_bytes())
                self.assertFalse(staging.exists())
            finally:
                http.shutdown()
                http.server_close()
                thread.join(timeout=2)

    def test_real_engine_downloads_only_selected_video_and_converts_outputs(self) -> None:
        import yt_dlp

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "fixture.webm"
            flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=160x90:d=0.3",
                "-f", "lavfi", "-i", "sine=frequency=800:duration=0.3", "-c:v", "libvpx-vp9", "-c:a", "libopus",
                "-shortest", "-y", str(source),
            ], check=True, timeout=20, creationflags=flags, capture_output=True)
            silent = root / "silent.webm"
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(source), "-an", "-c:v", "copy", "-y", str(silent),
            ], check=True, timeout=20, creationflags=flags, capture_output=True)
            http = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(root)))
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            media_url = f"http://127.0.0.1:{http.server_port}/fixture.webm"
            info = {"_type": "playlist", "entries": [
                video("wrong", url="http://127.0.0.1:1/must-not-download.webm", ext="webm"),
                video("chosen", url=media_url, ext="webm"),
            ]}
            try:
                for mode, audio_format, expected_ext, is_silent, instagram in (
                    ("video", "mp3", "mp4", False, False), ("audio", "mp3", "mp3", False, False),
                    ("audio", "m4a", "m4a", False, False), ("video", "mp3", "mp4", True, False),
                    ("video", "mp3", "mp4", False, True),
                ):
                    with self.subTest(mode=mode, audio_format=audio_format, is_silent=is_silent):
                        if is_silent:
                            info["entries"][1]["formats"][0].update(url=media_url.replace("fixture.webm", "silent.webm"), acodec="none")
                        output = root / f"output-{mode}-{audio_format}-{is_silent}-{instagram}"
                        output.mkdir()
                        staging = output / ".mediadrop" / "test"
                        staging.mkdir(parents=True)
                        config_path = staging / "job.json"
                        config = build_worker_config(
                            url="https://www.instagram.com/p/ABC/" if instagram else URL,
                            options=DownloadOptions(mode, audio_format=audio_format, media_index=3 if instagram else 2, media_id="chosen"),
                            output_dir=output, temp_dir=staging,
                        )
                        instagram_entries = [
                            {"id": "photo", "media_type": "image", "media_index": 1, "ext": "jpg"},
                            {**video("chosen", url=media_url, ext="webm"), "media_index": 3,
                             "extractor": "instagram", "extractor_key": "Instagram"},
                        ]
                        config_path.write_text(json.dumps(config), encoding="utf-8")
                        with patch.object(yt_dlp.YoutubeDL, "extract_info", return_value=info), patch("worker._instagram_entries", return_value=instagram_entries), patch("worker.emit") as emit:
                            self.assertEqual(download(config_path), 0, str(emit.call_args_list))
                        completed = [call.kwargs for call in emit.call_args_list if call.args[0] == "complete"]
                        self.assertEqual(len(completed), 1)
                        saved = Path(completed[0]["outputPath"])
                        self.assertEqual(saved.suffix, f".{expected_ext}")
                        self.assertIn("Instagram-chosen" if instagram else "Twitter-chosen", saved.name)
                        self.assertFalse(staging.exists())
                        self.assertEqual(len(list(output.glob(f"*.{expected_ext}"))), 1)
                        subprocess.run(["ffprobe", "-v", "error", str(saved)], check=True, timeout=10, creationflags=flags, capture_output=True)
            finally:
                http.shutdown()
                http.server_close()
                thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
