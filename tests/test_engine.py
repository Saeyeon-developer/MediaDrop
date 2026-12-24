from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine
from core import UserError, may_be_outdated


class EngineTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name) / ".engine"
        self.enterContext(patch.object(engine, "ENGINE_DIR", self.folder))
        self.enterContext(patch.object(engine.metadata, "version", return_value="2026.11.23"))
        self.enterContext(patch.object(engine, "_uv", return_value="uv"))

    def put(self, name: str) -> Path:
        path = self.folder / name
        path.mkdir(parents=True)
        return path

    def fake_uv(self, latest: str | None, *, starts: bool = True):
        """Stand in for uv and for the start check of a freshly installed version."""
        def run(command, *, timeout, stdin=""):
            if "compile" in command:
                self.assertEqual(stdin, "yt-dlp[default]")
                return latest and f"certifi==1.0\nyt-dlp[default]=={latest}\nyt-dlp-ejs==0.9.0\n"
            if "install" in command:
                self.assertIn("yt-dlp-ejs==0.9.0", command)
                Path(command[command.index("--target") + 1]).mkdir()
                return ""
            return latest if starts else None
        return patch.object(engine, "_run", side_effect=run)

    def test_versions_are_compared_as_numbers(self) -> None:
        self.assertTrue(engine.is_newer("2026.12.2", "2026.9.30"))
        self.assertTrue(engine.is_newer("2026.12.12.1", "2026.12.12"))
        self.assertFalse(engine.is_newer("2026.12.06", "2026.12.6"))
        self.assertFalse(engine.is_newer("", "2026.12.6"))

    def test_uses_newest_install_for_this_python_only(self) -> None:
        self.assertEqual(engine.current_version(), "2026.11.23")
        self.put(engine.PYTHON_TAG + "2026.9.1")
        self.assertEqual(engine._current(), ("2026.11.23", None))
        newest = self.put(engine.PYTHON_TAG + "2026.12.12")
        self.put(engine.PYTHON_TAG + "2026.12.6")
        self.put("cp27-2027.1.1")
        self.put("tmp-unfinished")
        self.assertEqual(engine._current(), ("2026.12.12", newest))
        with patch.object(sys, "path", ["here", "library"]):
            engine.activate()
            self.assertEqual(sys.path, ["here", str(newest), "library"])

    def test_installs_newer_version_and_keeps_the_previous_one(self) -> None:
        for version in ("2026.12.1", "2026.12.2", "2026.12.3"):
            with self.fake_uv(version):
                self.assertEqual(engine.update(), engine.EngineState(version, checked=True))
        self.assertEqual(sorted(path.name.removeprefix(engine.PYTHON_TAG) for path in self.folder.iterdir()),
                         ["2026.12.2", "2026.12.3"])

    def test_nothing_is_installed_when_up_to_date(self) -> None:
        with self.fake_uv("2026.11.23") as run:
            self.assertEqual(engine.update(), engine.EngineState("2026.11.23", checked=True))
        self.assertEqual(run.call_count, 1)
        self.assertFalse(self.folder.exists())

    def test_old_version_stays_when_update_is_impossible_or_broken(self) -> None:
        old = engine.EngineState("2026.11.23", checked=False)
        with self.fake_uv(None):
            self.assertEqual(engine.update(), old)
        with self.fake_uv("2026.12.12", starts=False):
            self.assertEqual(engine.update(), old)
        self.assertEqual(list(self.folder.iterdir()), [])
        with patch.object(engine, "_uv", return_value=None):
            self.assertEqual(engine.update(), old)

    def test_only_failures_that_an_update_could_fix_count(self) -> None:
        for message in ("HTTP Error 403: Forbidden", "Sign in to confirm you're not a bot", "Unable to extract data"):
            self.assertTrue(may_be_outdated(RuntimeError(message)), message)
        for error in (UserError("anything"), RuntimeError("ERROR: Private video"), RuntimeError("Unsupported URL: x"),
                      RuntimeError("Failed to resolve 'www.youtube.com' (getaddrinfo failed)"),
                      RuntimeError("ffmpeg not found")):
            self.assertFalse(may_be_outdated(error), str(error))


if __name__ == "__main__":
    unittest.main()
