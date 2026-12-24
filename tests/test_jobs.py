from __future__ import annotations

import tempfile
import json
import textwrap
import threading
import time
import unittest
from unittest.mock import patch
from pathlib import Path

from core import DownloadOptions, UserError
from engine import EngineState
from jobs import DuplicateJobError, EngineError, JobManager, inspect_with_worker


URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def wait_for(job, statuses: set[str], timeout: float = 5) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if job.status in statuses:
            return
        time.sleep(0.03)
    raise AssertionError(f"job remained {job.status}")


def wait_for_path(path: Path, timeout: float = 5) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.exists():
            return
        time.sleep(0.03)
    raise AssertionError(f"path was not created: {path}")


class JobManagerTests(unittest.TestCase):
    def test_social_selection_survives_queue_deduplication_and_retry(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manager = JobManager(Path(__file__).resolve())
            options = DownloadOptions("video", media_index=2, media_id="selected-video")
            with patch.object(manager, "_dispatch"):
                original = manager.start("https://twitter.com/creator/status/123456", options, root)
                config = json.loads((original.temp_dir / "job.json").read_text(encoding="utf-8"))
                self.assertEqual(config["url"], "https://x.com/i/web/status/123456")
                self.assertEqual(config["media_index"], "2")
                self.assertEqual(config["media_id"], "selected-video")
                with self.assertRaises(DuplicateJobError):
                    manager.start("https://x.com/other/status/123456", options, root)
                other = manager.start(original.url, DownloadOptions("video", media_index=1), root)
                self.assertEqual(other.status, "queued")
                original.status = "failed"
                retried = manager.retry(original.id)
                self.assertEqual(retried.options, options)
                self.assertEqual(manager.public(retried)["platform"], "X")
                self.assertEqual(manager.public(retried)["mediaIndex"], 2)
                manager.shutdown()

    def make_worker(self, root: Path, source: str) -> Path:
        worker = root / "mock_worker.py"
        worker.write_text(textwrap.dedent(source), encoding="utf-8")
        return worker

    def test_tracks_progress_and_completion(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            worker = self.make_worker(
                root,
                """
                import argparse, json, shutil
                from pathlib import Path
                parser = argparse.ArgumentParser(); parser.add_argument('--job-file'); args = parser.parse_args()
                config_path = Path(args.job_file); config = json.loads(config_path.read_text(encoding='utf-8'))
                print(json.dumps({'event':'progress','status':'downloading','percent':42,'speed':1024,'eta':5}), flush=True)
                destination = Path(config['output_dir']) / 'reference [id] [video-1080p].mp4'
                destination.write_bytes(b'video')
                shutil.rmtree(config['temp_dir'])
                print(json.dumps({'event':'complete','outputPath':str(destination),'outputName':destination.name,'alreadyExisted':False}), flush=True)
                """,
            )
            manager = JobManager(worker)
            job = manager.start(URL, DownloadOptions("video", "1080"), root)
            wait_for(job, {"complete"})
            self.assertEqual(job.percent, 100)
            self.assertEqual(job.output_name, "reference [id] [video-1080p].mp4")
            self.assertFalse(job.temp_dir.exists())

    def test_failure_cleans_only_job_staging_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            keep = root / "keep.txt"
            keep.write_text("keep", encoding="utf-8")
            worker = self.make_worker(
                root,
                """
                import argparse, json
                parser = argparse.ArgumentParser(); parser.add_argument('--job-file'); parser.parse_args()
                print(json.dumps({'event':'error','message':'[WinError 10013] 액세스 권한에 의해 소켓이 차단되었습니다.'}, ensure_ascii=False), flush=True)
                raise SystemExit(1)
                """,
            )
            manager = JobManager(worker)
            job = manager.start(URL, DownloadOptions("audio", audio_format="mp3"), root)
            wait_for(job, {"failed"})
            self.assertIn("Windows 보안", job.error or "")
            self.assertNotIn("�", job.error or "")
            self.assertFalse(job.temp_dir.exists())
            self.assertEqual(keep.read_text(encoding="utf-8"), "keep")

    def test_retry_failed_job_reuses_original_request_and_creates_new_job(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            worker = self.make_worker(
                root,
                """
                import argparse, json
                from pathlib import Path
                parser = argparse.ArgumentParser(); parser.add_argument('--job-file'); args = parser.parse_args()
                config = json.loads(Path(args.job_file).read_text(encoding='utf-8'))
                marker = Path(config['output_dir']) / 'attempt.json'
                if not marker.exists():
                    marker.write_text(json.dumps(config), encoding='utf-8')
                    print(json.dumps({'event':'error','message':'unable to download video data: HTTP Error 403: Forbidden'}), flush=True)
                    raise SystemExit(1)
                destination = Path(config['output_dir']) / 'retried.mp3'
                destination.write_bytes(b'audio')
                print(json.dumps({'event':'complete','outputPath':str(destination),'outputName':destination.name}), flush=True)
                """,
            )
            manager = JobManager(worker)
            options = DownloadOptions("audio", audio_format="mp3")
            original = manager.start(URL, options, root, source_title="Reference title")
            wait_for(original, {"failed"})
            self.assertIn("403", original.error or "")

            retried = manager.retry(original.id)
            wait_for(retried, {"complete"})
            self.assertNotEqual(retried.id, original.id)
            self.assertNotEqual(retried.temp_dir, original.temp_dir)
            self.assertEqual(retried.url, original.url)
            self.assertEqual(retried.options, options)
            self.assertEqual(retried.output_dir, root)
            self.assertEqual(retried.source_title, "Reference title")
            self.assertEqual(retried.output_name, "retried.mp3")
            self.assertEqual(original.status, "failed")

    def test_retry_only_accepts_failed_jobs_and_blocks_duplicate_attempts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            worker = self.make_worker(
                root,
                """
                import argparse, json, time
                from pathlib import Path
                parser = argparse.ArgumentParser(); parser.add_argument('--job-file'); args = parser.parse_args()
                config = json.loads(Path(args.job_file).read_text(encoding='utf-8'))
                marker = Path(config['output_dir']) / 'first-attempt'
                if not marker.exists():
                    marker.write_text('failed', encoding='utf-8')
                    print(json.dumps({'event':'error','message':'HTTP Error 403: Forbidden'}), flush=True)
                    raise SystemExit(1)
                time.sleep(30)
                """,
            )
            manager = JobManager(worker)
            with self.assertRaises(UserError):
                manager.retry("missing")
            original = manager.start(URL, DownloadOptions("video", "720"), root)
            with self.assertRaises(UserError):
                manager.retry(original.id)
            wait_for(original, {"failed"})
            retried = manager.retry(original.id)
            with self.assertRaises(DuplicateJobError):
                manager.retry(original.id)
            manager.shutdown()
            wait_for(retried, {"cancelled"})

    # Fails like an outdated yt-dlp until the version file holds a newer version.
    OUTDATED_WORKER = """
        import json, sys
        from pathlib import Path
        root = Path(__file__).parent
        version = (root / 'version').read_text()
        with (root / 'runs').open('a') as runs: runs.write(version + ' ')
        if version == 'old 1':
            print(json.dumps({'event':'error','message':'HTTP Error 403: Forbidden','engine':'1'}))
        elif version == 'broken 2':
            print(json.dumps({'event':'error','message':'HTTP Error 403: Forbidden','engine':'2'}))
        elif sys.argv[1] == '--inspect':
            print(json.dumps({'event':'inspected','video':{'id':'one'}}))
        else:
            config = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))
            destination = Path(config['output_dir']) / 'saved.mp4'
            destination.write_bytes(b'video')
            print(json.dumps({'event':'complete','outputPath':str(destination)}))
        """

    def updater(self, root: Path, version: str, *, checked: bool = True):
        def update() -> EngineState:
            (root / "version").write_text(version)
            return EngineState(version.split()[1], checked)
        return update

    def test_failure_updates_engine_and_tries_once_more(self) -> None:
        cases = (("new 2", "complete", "old 1 new 2 "), ("broken 2", "failed", "old 1 broken 2 "),
                 ("old 1", "failed", "old 1 "))
        for after, expected, runs in cases:
            with self.subTest(after=after), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "version").write_text("old 1")
                worker = self.make_worker(root, self.OUTDATED_WORKER)
                manager = JobManager(worker, update_engine=self.updater(root, after))
                job = manager.start(URL, DownloadOptions("video", "720"), root)
                self.assertTrue(manager.has_active())
                self.assertTrue(job.finished.wait(10))
                self.assertEqual(job.status, expected)
                self.assertEqual((root / "runs").read_text(), runs)
                self.assertFalse(job.temp_dir.exists())
                self.assertFalse(manager.has_active())
                engine = manager.public(job)["engine"]
                if expected == "failed":
                    self.assertIn("403", job.error)
                    self.assertEqual(engine, {"version": after.split()[1], "checked": True})
                else:
                    self.assertIsNone(job.error)
                    self.assertIsNone(engine)

    def test_cancel_while_updating_does_not_start_again(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "version").write_text("old 1")
            worker = self.make_worker(root, self.OUTDATED_WORKER)
            reached, resume = threading.Event(), threading.Event()

            def update() -> EngineState:
                reached.set()
                resume.wait(5)
                return self.updater(root, "new 2")()

            manager = JobManager(worker, update_engine=update)
            job = manager.start(URL, DownloadOptions("video", "720"), root)
            self.assertTrue(reached.wait(5))
            self.assertEqual(job.status, "updating")
            manager.cancel(job.id)
            resume.set()
            deadline = time.time() + 5
            while manager.has_active() and time.time() < deadline:
                time.sleep(0.03)
            self.assertFalse(manager.has_active())
            self.assertEqual(job.status, "cancelled")
            self.assertEqual((root / "runs").read_text(), "old 1 ")
            self.assertFalse((root / "saved.mp4").exists())

    def test_inspection_updates_engine_and_tries_once_more(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "version").write_text("old 1")
            worker = self.make_worker(root, self.OUTDATED_WORKER)
            with self.assertRaises(EngineError) as offline:
                inspect_with_worker(URL, worker, update_engine=self.updater(root, "old 1", checked=False))
            self.assertEqual(offline.exception.engine, EngineState("1", False))
            self.assertEqual((root / "runs").read_text(), "old 1 ")
            video = inspect_with_worker(URL, worker, update_engine=self.updater(root, "new 2"))
            self.assertEqual(video, {"id": "one"})
            self.assertEqual((root / "runs").read_text(), "old 1 old 1 new 2 ")

    def test_cancel_terminates_worker_and_cleans_staging(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            worker = self.make_worker(
                root,
                """
                import argparse, json, time
                parser = argparse.ArgumentParser(); parser.add_argument('--job-file'); parser.parse_args()
                print(json.dumps({'event':'progress','status':'downloading','percent':1}), flush=True)
                time.sleep(30)
                """,
            )
            manager = JobManager(worker)
            job = manager.start(URL, DownloadOptions("video", "720"), root)
            wait_for(job, {"downloading"})
            manager.cancel(job.id)
            wait_for(job, {"cancelled"})
            self.assertFalse(job.temp_dir.exists())

    def test_runs_two_jobs_and_dispatches_fifo_queue(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            worker = self.make_worker(
                root,
                """
                import argparse, json, time
                from pathlib import Path
                from urllib.parse import parse_qs, urlparse
                parser = argparse.ArgumentParser(); parser.add_argument('--job-file'); args = parser.parse_args()
                config = json.loads(Path(args.job_file).read_text(encoding='utf-8'))
                video_id = parse_qs(urlparse(config['url']).query)['v'][0]
                marker_root = Path(config['temp_dir']).parent
                (marker_root / f'started-{video_id}').write_text('started', encoding='utf-8')
                release = marker_root / f'release-{video_id}'
                while not release.exists():
                    time.sleep(0.02)
                destination = Path(config['output_dir']) / f'{video_id}.mp4'
                destination.write_bytes(video_id.encode())
                print(json.dumps({'event':'complete','outputPath':str(destination),'outputName':destination.name}), flush=True)
                """,
            )
            manager = JobManager(worker)
            jobs = [
                manager.start(f"https://www.youtube.com/watch?v={video_id}", DownloadOptions("video", "720"), root)
                for video_id in ("aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc")
            ]
            for video_id in ("aaaaaaaaaaa", "bbbbbbbbbbb"):
                wait_for_path(root / ".mediadrop" / f"started-{video_id}")
            self.assertEqual(jobs[2].status, "queued")
            self.assertEqual(manager.public(jobs[2])["queuePosition"], 1)
            self.assertEqual(manager.list_public()["runningCount"], 2)

            (root / ".mediadrop" / "release-bbbbbbbbbbb").write_text("go", encoding="utf-8")
            wait_for(jobs[1], {"complete"})
            wait_for_path(root / ".mediadrop" / "started-ccccccccccc")
            self.assertEqual(jobs[2].status, "downloading")

            for video_id in ("aaaaaaaaaaa", "ccccccccccc"):
                (root / ".mediadrop" / f"release-{video_id}").write_text("go", encoding="utf-8")
            for job in jobs:
                wait_for(job, {"complete"})
            manager.shutdown()

    def test_cancelling_queued_job_never_starts_it(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            worker = self.make_worker(
                root,
                """
                import argparse, json, time
                from pathlib import Path
                from urllib.parse import parse_qs, urlparse
                parser = argparse.ArgumentParser(); parser.add_argument('--job-file'); args = parser.parse_args()
                config = json.loads(Path(args.job_file).read_text(encoding='utf-8'))
                video_id = parse_qs(urlparse(config['url']).query)['v'][0]
                marker_root = Path(config['temp_dir']).parent
                (marker_root / f'started-{video_id}').write_text('started', encoding='utf-8')
                time.sleep(30)
                """,
            )
            manager = JobManager(worker, max_concurrent=1)
            first = manager.start("https://www.youtube.com/watch?v=aaaaaaaaaaa", DownloadOptions("video", "720"), root)
            second = manager.start("https://www.youtube.com/watch?v=bbbbbbbbbbb", DownloadOptions("video", "720"), root)
            wait_for_path(root / ".mediadrop" / "started-aaaaaaaaaaa")
            self.assertEqual(second.status, "queued")

            manager.cancel(second.id)
            self.assertEqual(second.status, "cancelled")
            self.assertFalse((root / ".mediadrop" / "started-bbbbbbbbbbb").exists())
            self.assertFalse(second.temp_dir.exists())
            manager.cancel(first.id)
            wait_for(first, {"cancelled"})

    def test_rejects_duplicate_active_job_but_allows_other_format(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            worker = self.make_worker(
                root,
                """
                import argparse, time
                parser = argparse.ArgumentParser(); parser.add_argument('--job-file'); parser.parse_args()
                time.sleep(30)
                """,
            )
            manager = JobManager(worker)
            manager.start(URL, DownloadOptions("video", "1080"), root)
            with self.assertRaises(DuplicateJobError):
                manager.start(URL, DownloadOptions("video", "1080"), root)
            other = manager.start(URL, DownloadOptions("audio", audio_format="mp3"), root)
            self.assertIn(other.status, {"downloading", "queued"})
            manager.shutdown()


if __name__ == "__main__":
    unittest.main()
