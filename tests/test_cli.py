from __future__ import annotations

import contextlib
import io
import json
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

import cli
from core import STAGING_DIR
from test_images import PNG


URL = "https://instagram.com/p/ABC/?igsh=tracking"


class CliTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.project = self.root / "작업 프로젝트"
        self.project.mkdir()
        self.items = [
            {"mediaIndex": index, "id": str(index), "type": kind, "title": "Example",
             "thumbnail": "https://cdn.example/?signature", "webpageUrl": URL}
            for index, kind in [(1, "image"), (3, "video")]
        ]
        self.inspect = self.enterContext(patch("cli.inspect_with_worker", return_value={"items": self.items}))

    def invoke(self, *args, status=0):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(cli.main(list(args)), status, output.getvalue())
        result = json.loads(output.getvalue())
        self.assertEqual(result["ok"], status == 0)
        return result

    def save(self, *args, status=0):
        return self.invoke("download", URL, "--project", str(self.project), *args, status=status)

    def test_validation_before_network_or_writes(self):
        self.assertEqual(self.save("--index", "1", "--all", status=2)["code"], "invalid_arguments")
        self.assertEqual(self.invoke("inspect", "https://example.org", status=1)["code"], "media_error")
        for path in ("../outside", str(self.root / "outside")):
            self.assertEqual(self.save("--output-dir", path, status=1)["code"], "invalid_output")
        self.inspect.assert_not_called()
        self.assertFalse((self.root / "outside").exists())

    def test_legacy_confirmation_flag_is_optional(self):
        self.assertEqual(self.save(status=1), self.save("--confirm-rights", status=1))
        with contextlib.redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit):
            cli.main(["download", "--help"])
        self.assertNotIn("--confirm-rights", output.getvalue())

    def test_help_works_with_legacy_terminal_encoding(self):
        buffer = io.BytesIO()
        with io.TextIOWrapper(buffer, encoding="cp949") as stdout, contextlib.redirect_stdout(stdout):
            for args in (["--help"], ["download", "--help"]):
                with self.assertRaises(SystemExit) as result:
                    cli.main(args)
                self.assertEqual(result.exception.code, 0)

    def test_inspection_and_ambiguous_selection(self):
        result = self.invoke("inspect", URL)
        self.assertNotIn("signature", str(result))
        self.assertNotIn("tracking", str(result))
        self.assertEqual(self.inspect.call_args.args[0], "https://www.instagram.com/p/ABC/")
        self.assertEqual(self.save(status=1)["code"], "selection_required")
        self.assertEqual(self.save("--index", "2", status=1)["code"], "no_match")
        self.assertEqual(self.save("--format", "image", "--index", "3", status=1)["code"], "no_match")
        with patch("cli.shutil.which", return_value=None):
            self.assertEqual(self.save("--all", status=1)["code"], "ffmpeg_required")
        self.assertEqual(list(self.project.iterdir()), [])

    def test_cli_runs_image_worker_without_a_server_or_ffmpeg(self):
        # Replace only the external Instagram and CDN calls in the child process.
        worker = self.root / "fixture.py"
        worker.write_text(textwrap.dedent(f"""
            import io, sys
            sys.path.insert(0, {str(cli.WORKER.parent)!r})
            import worker
            cdn = "https://fixture.cdninstagram.com/photo"
            worker._instagram_entries = lambda url: [
                dict(media_index=1, id="first", media_type="image", image_url=cdn)]
            response = io.BytesIO({PNG!r})
            response.headers = {{}}
            response.geturl = lambda: cdn
            worker.urlopen = lambda *args, **kwargs: response
            raise SystemExit(worker.main())
        """), encoding="utf-8")
        from jobs import inspect_with_worker
        with patch("cli.inspect_with_worker", inspect_with_worker), patch("cli.WORKER", worker), \
                patch("cli.shutil.which", return_value=None):
            file = self.save()["files"][0]
            self.assertEqual(file["relativePath"], "assets/images/Instagram-first [image-original].png")
            self.assertEqual(Path(file["path"]).read_bytes(), PNG)
            self.assertEqual(file["bytes"], len(PNG))
            self.assertFalse(file["alreadyExisted"])
            self.assertTrue(self.save()["files"][0]["alreadyExisted"])
        self.assertFalse(list(self.project.rglob(STAGING_DIR)))

    def test_reports_missing_qualities_and_engine_state(self):
        from engine import EngineState
        from jobs import EngineError
        self.inspect.return_value = {"items": self.items, "limited": "runtime"}
        self.assertEqual(self.invoke("inspect", URL)["limited"], "runtime")
        self.inspect.side_effect = EngineError("failed", EngineState("2026.12.12", True))
        result = self.invoke("inspect", URL, status=1)
        self.assertEqual(result["code"], "media_error")
        self.assertEqual(result["engine"], {"version": "2026.12.12", "checked": True})

    def test_all_formats_and_partial_failure(self):
        worker = self.root / "fixture.py"
        worker.write_text(textwrap.dedent("""
            import json, sys
            from pathlib import Path
            data = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
            assert data["media_index"] == data["media_id"]
            if data["quality"] == "720" and data["mode"] == "video":
                print(json.dumps(dict(event="error", message="failed")))
                raise SystemExit(1)
            path = Path(data["output_dir"]) / data["label"]
            path.write_bytes(b"fixture")
            print(json.dumps(dict(event="complete", outputPath=str(path))))
        """), encoding="utf-8")
        with patch("cli.WORKER", worker), patch("cli.shutil.which", return_value="ffmpeg"):
            files = self.save("--all")["files"]
            self.assertEqual([f["relativePath"] for f in files], ["assets/images/image-original", "assets/videos/video-1080p"])
            audio = self.save("--format", "mp3")["files"][0]
            self.assertEqual(audio["relativePath"], "assets/audio/audio-mp3")
            manual = self.save("--index", "3", "--output-dir", "편집 자료", "--quality", "best")
            self.assertEqual(manual["files"][0]["relativePath"], "편집 자료/video-best")
            failure = self.save("--all", "--quality", "720", status=1)
            self.assertEqual(failure["code"], "download_failed")
            self.assertEqual(failure["mediaIndex"], 3)
            self.assertEqual(len(failure["files"]), 1)
        self.assertFalse(list(self.project.rglob(STAGING_DIR)))


if __name__ == "__main__":
    unittest.main()
