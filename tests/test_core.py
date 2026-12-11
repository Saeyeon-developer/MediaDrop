from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import (
    DownloadOptions,
    UserError,
    build_worker_config,
    friendly_error,
    normalize_youtube_url,
    normalize_media_url,
    parse_download_options,
    validate_output_dir,
)


class UrlValidationTests(unittest.TestCase):
    def test_normalizes_watch_short_and_shortlink_urls(self) -> None:
        expected = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        self.assertEqual(normalize_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=4"), expected)
        self.assertEqual(normalize_youtube_url("https://youtu.be/dQw4w9WgXcQ?si=abc"), expected)
        self.assertEqual(normalize_youtube_url("https://www.youtube.com/shorts/dQw4w9WgXcQ"), expected)

    def test_watch_url_inside_playlist_is_treated_as_one_video(self) -> None:
        self.assertEqual(
            normalize_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123"),
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )

    def test_rejects_playlist_non_youtube_and_invalid_ids(self) -> None:
        rejected = [
            "https://www.youtube.com/playlist?list=PL123",
            "https://example.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=short",
            "https://www.youtube.com/@creator",
            "javascript:alert(1)",
        ]
        for url in rejected:
            with self.subTest(url=url), self.assertRaises(UserError):
                normalize_youtube_url(url)


class ConfigurationTests(unittest.TestCase):
    def test_validates_media_selection(self) -> None:
        options = parse_download_options({"mode": "video", "mediaIndex": 2, "mediaId": "clip-2"})
        self.assertEqual(options.media_index, 2)
        self.assertEqual(options.media_id, "clip-2")
        for value in (0, -1, 51, True, "2", 1.5):
            with self.subTest(value=value), self.assertRaises(UserError):
                parse_download_options({"mode": "video", "mediaIndex": value})
    def test_accepts_planned_output_options(self) -> None:
        self.assertEqual(parse_download_options({"mode": "video", "quality": "720"}).label, "video-720p")
        self.assertEqual(parse_download_options({"mode": "video", "quality": "1080"}).label, "video-1080p")
        self.assertEqual(parse_download_options({"mode": "video", "quality": "best"}).label, "video-best")
        self.assertEqual(parse_download_options({"mode": "audio", "audioFormat": "mp3"}).label, "audio-mp3")
        self.assertEqual(parse_download_options({"mode": "audio", "audioFormat": "m4a"}).label, "audio-m4a")

    def test_builds_worker_config_without_shell_commands(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory).resolve()
            temp_dir = output_dir / ".mediadrop" / "abc"
            config = build_worker_config(
                url="https://youtu.be/dQw4w9WgXcQ",
                options=DownloadOptions(mode="video", quality="1080"),
                output_dir=output_dir,
                temp_dir=temp_dir,
            )
        self.assertEqual(config["quality"], "1080")
        self.assertEqual(config["label"], "video-1080p")
        self.assertNotIn("command", config)

    def test_validates_existing_absolute_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(validate_output_dir(directory), Path(directory).resolve())
        with self.assertRaises(UserError):
            validate_output_dir("relative/path")

    def test_translates_common_downloader_errors(self) -> None:
        self.assertIn("비공개", friendly_error("ERROR: Private video"))
        self.assertIn("FFmpeg", friendly_error("ffmpeg not found"))
        self.assertIn("라이브", friendly_error("This live event is not supported"))
        self.assertIn("Windows 보안", friendly_error("[WinError 10013] 액세스 권한에 의해 소켓이 차단되었습니다."))


class SocialUrlTests(unittest.TestCase):
    def test_normalizes_posts_and_tiktok_share_links(self) -> None:
        cases = {
            "https://instagram.com/reel/ABC_123-/?igsh=tracking": "https://www.instagram.com/reel/ABC_123-/",
            "https://www.instagram.com/p/ABC123/": "https://www.instagram.com/p/ABC123/",
            "https://m.tiktok.com/@creator/video/123456?share=1": "https://www.tiktok.com/@creator/video/123456",
            "https://vm.tiktok.com/ZABC123/?share=1": "https://vm.tiktok.com/ZABC123/",
            "https://vt.tiktok.com/ZABC123/": "https://vt.tiktok.com/ZABC123/",
            "https://www.tiktok.com/t/ZABC123/": "https://www.tiktok.com/t/ZABC123",
            "https://twitter.com/creator/status/123456?s=20": "https://x.com/i/web/status/123456",
            "https://x.com/creator/status/123456/video/2": "https://x.com/i/web/status/123456/video/2",
            "https://youtu.be/dQw4w9WgXcQ": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalize_media_url(raw), expected)

    def test_rejects_profiles_photos_stories_and_unsafe_hosts(self) -> None:
        cases = (
            "https://www.instagram.com/creator/", "https://www.instagram.com/stories/creator/123/",
            "https://www.tiktok.com/@creator", "https://www.tiktok.com/@creator/photo/123",
            "https://x.com/creator", "https://x.com/creator/status/abc",
            "https://instagram.com.evil.example/p/ABC/", "https://evil.example/reel/ABC/",
            "https://instagram.com@127.0.0.1/p/ABC/", "https://x.com:9000/creator/status/123",
            "https://127.0.0.1/video/123", "file:///C:/video.mp4",
            "https://www.instagram.com/p/ABC/\nother", "https://[invalid/",
        )
        for raw in cases:
            with self.subTest(raw=raw), self.assertRaises(UserError):
                normalize_media_url(raw)


if __name__ == "__main__":
    unittest.main()
