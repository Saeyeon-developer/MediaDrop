from __future__ import annotations

import json
import os
import signal
import shutil
import subprocess
import sys
import threading
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Deque

from engine import EngineState, is_newer
from core import (
    STAGING_DIR,
    DownloadOptions,
    UserError,
    build_worker_config,
    friendly_error,
    is_within,
    normalize_media_url,
    media_platform,
    validate_output_dir,
)


ACTIVE_STATES = {"queued", "downloading", "postprocessing", "updating"}
FINAL_STATES = {"complete", "failed", "cancelled"}


class BusyError(UserError):
    """Retained for callers that imported the old single-job error type."""

    pass


class DuplicateJobError(UserError):
    pass


class EngineError(UserError):
    """A failure that a newer yt-dlp might have fixed, with what is known about updates."""

    def __init__(self, message: str, engine: EngineState):
        super().__init__(message)
        self.engine = engine


@dataclass
class Job:
    id: str
    output_dir: Path
    temp_dir: Path
    url: str = ""
    options: DownloadOptions | None = None
    format_label: str = ""
    source_title: str = ""
    status: str = "queued"
    percent: float | None = 0
    speed: float | None = None
    eta: int | None = None
    output_name: str | None = None
    output_path: str | None = None
    already_existed: bool = False
    error: str | None = None
    failed_engine: str | None = None
    engine: EngineState | None = None
    cancel_requested: bool = False
    process: subprocess.Popen[str] | None = field(default=None, repr=False)
    finished: threading.Event = field(default_factory=threading.Event, repr=False)

    def public(self, *, queue_position: int | None = None) -> dict[str, object]:
        return {
            "id": self.id,
            "status": self.status,
            "sourceTitle": self.source_title,
            "formatLabel": self.format_label,
            "platform": media_platform(self.url) if self.url else "",
            "mediaIndex": self.options.media_index if self.options else None,
            "outputDir": str(self.output_dir),
            "queuePosition": queue_position,
            "percent": self.percent,
            "speed": self.speed,
            "eta": self.eta,
            "outputName": self.output_name,
            "alreadyExisted": self.already_existed,
            "error": self.error,
            "engine": self.engine.public() if self.engine and self.status == "failed" else None,
        }


def _creation_flags() -> int:
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def _worker_creation_flags() -> int:
    if os.name != "nt":
        return 0
    return subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP


def _utf8_subprocess_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def inspect_with_worker(
    url: str,
    worker_path: Path,
    *,
    timeout: int = 45,
    update_engine: Callable[[], EngineState] | None = None,
) -> dict[str, object]:
    """List the media behind a link. If that fails, update yt-dlp and try once more."""
    payload = _run_inspection(url, worker_path, timeout)
    used = payload.get("engine")
    state = None
    if used and update_engine:
        state = update_engine()
        if is_newer(state.version, used):
            payload = _run_inspection(url, worker_path, timeout)
    if payload.get("event") == "inspected" and isinstance(payload.get("video"), dict):
        return payload["video"]  # type: ignore[return-value]
    message = friendly_error(payload.get("message"))
    if state and payload.get("engine"):
        raise EngineError(message, state)
    raise UserError(message)


def _run_inspection(url: str, worker_path: Path, timeout: int) -> dict[str, object]:
    command = [sys.executable, str(worker_path), "--inspect", url]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=_creation_flags(),
            env=_utf8_subprocess_env(),
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise UserError("영상 정보 확인 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요.") from error
    except OSError as error:
        raise UserError("다운로드 엔진을 실행하지 못했습니다.") from error

    payload: dict[str, object] = {"event": "error", "message": result.stderr}
    for line in result.stdout.splitlines():
        try:
            candidate = json.loads(line)
            if isinstance(candidate, dict):
                payload = candidate
        except json.JSONDecodeError:
            continue
    return payload


class JobManager:
    def __init__(
        self,
        worker_path: Path,
        *,
        popen_factory: Callable[..., subprocess.Popen[str]] = subprocess.Popen,
        max_concurrent: int = 2,
        update_engine: Callable[[], EngineState] | None = None,
    ) -> None:
        if max_concurrent < 1:
            raise ValueError("max_concurrent must be at least 1")
        self.worker_path = worker_path.resolve()
        self.popen_factory = popen_factory
        self.max_concurrent = max_concurrent
        self.update_engine = update_engine
        self.jobs: dict[str, Job] = {}
        self.lock = threading.RLock()
        self._pending: Deque[str] = deque()
        self._running: set[str] = set()
        self._shutdown = False

    def start(
        self,
        url: str,
        options: DownloadOptions,
        output_dir: Path,
        *,
        source_title: str = "",
    ) -> Job:
        normalized_url = normalize_media_url(url)
        output_dir = output_dir.resolve()
        title = str(source_title or "").strip()[:200]
        with self.lock:
            if self._shutdown:
                raise UserError("다운로드 서버가 종료 중입니다.")
            duplicate_key = (normalized_url, options.label, os.path.normcase(str(output_dir)), options.media_index or 1)
            if any(
                self._job_key(job) == duplicate_key
                and (job.status in ACTIVE_STATES or job.id in self._running)
                for job in self.jobs.values()
            ):
                raise DuplicateJobError("같은 영상과 형식의 다운로드가 이미 대기 중입니다.")
            job_id = uuid.uuid4().hex
            staging_root = output_dir / STAGING_DIR
            temp_dir = (staging_root / job_id).resolve()
            if temp_dir.parent != staging_root:
                raise UserError("안전한 임시 폴더를 만들지 못했습니다.")
            job = Job(
                id=job_id,
                output_dir=output_dir,
                temp_dir=temp_dir,
                url=normalized_url,
                options=options,
                format_label=options.label,
                source_title=title or normalized_url,
            )
            self._stage(job)
            self.jobs[job_id] = job
            self._pending.append(job_id)

        self._dispatch()
        return job

    def retry(self, job_id: str) -> Job:
        with self.lock:
            original = self.get(job_id)
            if original.status != "failed":
                raise UserError("실패한 다운로드 작업만 다시 요청할 수 있습니다.")
            if original.options is None:
                raise UserError("이 작업의 다운로드 옵션을 확인할 수 없습니다.")
            output_dir = validate_output_dir(original.output_dir)
            return self.start(
                original.url,
                original.options,
                output_dir,
                source_title=original.source_title,
            )

    @staticmethod
    def _stage(job: Job) -> None:
        """Create the job's temporary folder with the instructions for the worker."""
        job.temp_dir.mkdir(parents=True, exist_ok=False)
        config = build_worker_config(
            url=job.url,
            options=job.options,
            output_dir=job.output_dir,
            temp_dir=job.temp_dir,
        )
        try:
            (job.temp_dir / "job.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        except OSError:
            shutil.rmtree(job.temp_dir, ignore_errors=True)
            raise

    def has_active(self) -> bool:
        with self.lock:
            return bool(self._running) or any(job.status in ACTIVE_STATES for job in self.jobs.values())

    def get(self, job_id: str) -> Job:
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                raise UserError("다운로드 작업을 찾을 수 없습니다.")
            return job

    def public(self, job: Job) -> dict[str, object]:
        with self.lock:
            payload = job.public(queue_position=self._queue_position(job.id))
            payload["runningCount"] = len(self._running)
            payload["maxConcurrent"] = self.max_concurrent
            return payload

    def list_public(self) -> dict[str, object]:
        with self.lock:
            active = [
                job
                for job in self.jobs.values()
                if job.status in ACTIVE_STATES or job.id in self._running
            ]
            active_ids = {job.id for job in active}
            finished = [job for job in self.jobs.values() if job.id not in active_ids]
            return {
                "jobs": [
                    job.public(queue_position=self._queue_position(job.id))
                    for job in (*active, *reversed(finished))
                ],
                "runningCount": len(self._running),
                "maxConcurrent": self.max_concurrent,
            }

    def cancel(self, job_id: str) -> Job:
        with self.lock:
            job = self.get(job_id)
            if job.status in FINAL_STATES:
                return job
            job.cancel_requested = True
            process = job.process
            is_running = job.id in self._running
            job.status = "cancelled"
            job.error = None
        if process and process.poll() is None:
            self._terminate_process_tree(process)
        self._cleanup(job)
        if not is_running:
            self._dispatch()
        return job

    def shutdown(self) -> None:
        with self.lock:
            self._shutdown = True
            active_ids = [job.id for job in self.jobs.values() if job.status in ACTIVE_STATES]
        for job_id in active_ids:
            self.cancel(job_id)

    @staticmethod
    def _job_key(job: Job) -> tuple[str, str, str, int]:
        return (job.url, job.format_label, os.path.normcase(str(job.output_dir)), (job.options.media_index or 1) if job.options else 1)

    def _queue_position(self, job_id: str) -> int | None:
        position = 0
        for pending_id in self._pending:
            pending = self.jobs.get(pending_id)
            if not pending or pending.status != "queued":
                continue
            position += 1
            if pending_id == job_id:
                return position
        return None

    def _dispatch(self) -> None:
        while True:
            failed_job: Job | None = None
            monitor: threading.Thread | None = None
            with self.lock:
                if self._shutdown or len(self._running) >= self.max_concurrent:
                    return
                job: Job | None = None
                while self._pending:
                    candidate = self.jobs.get(self._pending.popleft())
                    if candidate and candidate.status == "queued" and not candidate.cancel_requested:
                        job = candidate
                        break
                if job is None:
                    return

                self._running.add(job.id)
                try:
                    self._launch(job)
                except OSError:
                    self._running.discard(job.id)
                    job.status = "failed"
                    job.error = "다운로드 엔진을 실행하지 못했습니다."
                    failed_job = job
                else:
                    monitor = threading.Thread(target=self._monitor, args=(job,), daemon=True)
            if failed_job:
                self._cleanup(failed_job)
                continue
            if monitor:
                monitor.start()

    def _launch(self, job: Job) -> None:
        job.status = "downloading"
        job.process = self.popen_factory(
            [sys.executable, str(self.worker_path), "--job-file", str(job.temp_dir / "job.json")],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=_worker_creation_flags(),
            start_new_session=os.name != "nt",
            env=_utf8_subprocess_env(),
        )

    @staticmethod
    def _terminate_process_tree(process: subprocess.Popen[str]) -> None:
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    check=False,
                    timeout=5,
                )
            else:
                os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=4)
        except (OSError, subprocess.TimeoutExpired):
            try:
                if os.name != "nt":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            except OSError:
                pass

    def _monitor(self, job: Job) -> None:
        process = job.process
        if not process or not process.stdout:
            with self.lock:
                if job.cancel_requested:
                    job.status = "cancelled"
                    job.error = None
                else:
                    job.status = "failed"
                    job.error = "다운로드 상태를 확인하지 못했습니다."
                self._running.discard(job.id)
            self._cleanup(job)
            self._dispatch()
            return
        return_code = self._follow(job, process)
        if self._relaunch_with_new_engine(job):
            return_code = self._follow(job, job.process)
        with self.lock:
            if job.cancel_requested:
                job.status = "cancelled"
                job.error = None
            elif job.status not in FINAL_STATES:
                job.status = "failed"
                job.error = job.error or (
                    "다운로드 엔진이 예기치 않게 종료되었습니다."
                    if return_code
                    else "완료된 파일을 확인하지 못했습니다."
                )
                if not job.failed_engine:
                    job.engine = None  # The last failure has nothing to do with yt-dlp's version.
            self._running.discard(job.id)
        self._cleanup(job)
        self._dispatch()

    def _follow(self, job: Job, process: subprocess.Popen[str]) -> int:
        try:
            for line in process.stdout:
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(payload, dict):
                    self._apply_event(job, payload)
        finally:
            process.stdout.close()
        return process.wait()

    def _relaunch_with_new_engine(self, job: Job) -> bool:
        """After a failure, start the job once more if there is a newer yt-dlp."""
        with self.lock:
            used = job.failed_engine
            if not used or not self.update_engine or job.cancel_requested or job.status in FINAL_STATES:
                return False
            job.status = "updating"
            job.speed = job.eta = None
        state = self.update_engine()
        with self.lock:
            job.engine = state
            if job.cancel_requested or not is_newer(state.version, used):
                return False
            first_error, job.error = job.error, None
            job.failed_engine = None
            job.percent = 0
            try:
                shutil.rmtree(job.temp_dir, ignore_errors=True)
                self._stage(job)
                self._launch(job)
            except OSError:
                job.error = first_error
                return False
            return True

    def _apply_event(self, job: Job, payload: dict[str, object]) -> None:
        event = payload.get("event")
        with self.lock:
            if job.cancel_requested:
                return
            if event == "progress":
                status = str(payload.get("status") or "downloading")
                if status in {"downloading", "postprocessing"}:
                    job.status = status
                percent = payload.get("percent")
                job.percent = float(percent) if isinstance(percent, (int, float)) else None
                speed = payload.get("speed")
                job.speed = float(speed) if isinstance(speed, (int, float)) else None
                eta = payload.get("eta")
                job.eta = int(eta) if isinstance(eta, (int, float)) else None
            elif event == "complete":
                output_path = Path(str(payload.get("outputPath") or ""))
                if not output_path.is_absolute() or not is_within(output_path, job.output_dir):
                    job.status = "failed"
                    job.error = "완료 파일 경로를 안전하게 확인하지 못했습니다."
                    return
                job.status = "complete"
                job.percent = 100
                job.speed = None
                job.eta = None
                job.output_path = str(output_path)
                job.output_name = str(payload.get("outputName") or output_path.name)
                job.already_existed = bool(payload.get("alreadyExisted"))
                job.error = None
            elif event == "error":
                job.error = friendly_error(payload.get("message"))
                job.failed_engine = str(payload.get("engine") or "") or None

    def _cleanup(self, job: Job) -> None:
        staging_root = job.output_dir / STAGING_DIR
        if job.temp_dir.exists() and is_within(job.temp_dir, staging_root):
            shutil.rmtree(job.temp_dir, ignore_errors=True)
        try:
            staging_root.rmdir()
        except OSError:
            pass
        job.finished.set()
