from __future__ import annotations

import argparse
import json
import mimetypes
import os
import subprocess
import sys
import threading
import time
import webbrowser
from contextlib import contextmanager
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import ProxyHandler, build_opener

import engine
from core import (
    UserError,
    default_download_dir,
    normalize_media_url,
    media_platform,
    parse_download_options,
    validate_output_dir,
)
from jobs import DuplicateJobError, EngineError, JobManager, inspect_with_worker


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
WORKER_PATH = ROOT / "worker.py"
MAX_BODY = 64 * 1024
APP_NAME = "MediaDrop"


class AlreadyRunning(Exception):
    def __init__(self, port: int):
        super().__init__(port)
        self.port = port


class LocalDownloaderServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows this option would let two servers share one port.
    allow_reuse_address = os.name != "nt"

    def __init__(self, address: tuple[str, int], manager: JobManager):
        super().__init__(address, LocalRequestHandler)
        self.manager = manager
        self._use = threading.Lock()
        self._open_pages = 0
        self._inspections = 0
        self._last_use = time.monotonic()

    def touch(self) -> None:
        with self._use:
            self._last_use = time.monotonic()

    @contextmanager
    def in_use(self, counter: str):
        with self._use:
            setattr(self, counter, getattr(self, counter) + 1)
        try:
            yield
        finally:
            with self._use:
                setattr(self, counter, getattr(self, counter) - 1)
                self._last_use = time.monotonic()

    def stop_when_unused(self, *, first_wait: float | None = 120, wait: float = 6) -> None:
        """Stop once every tab is closed and every download done. Reloading a tab is fine.

        first_wait limits the time until the first tab connects. None waits forever.
        """
        seen = False
        while True:
            time.sleep(0.25)
            if self.manager.has_active():
                self.touch()
            with self._use:
                seen = seen or self._open_pages > 0
                limit = wait if seen else first_wait
                unused = time.monotonic() - self._last_use
                if self._open_pages or self._inspections or limit is None or unused < limit:
                    continue
            self.shutdown()
            return


class LocalRequestHandler(BaseHTTPRequestHandler):
    server: LocalDownloaderServer

    def log_message(self, format: str, *args: object) -> None:
        return None

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' https: data:; "
            "script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        super().end_headers()

    def do_GET(self) -> None:
        if not self._trusted_request():
            return self._json_error("허용되지 않은 요청입니다.", HTTPStatus.FORBIDDEN)
        self.server.touch()
        parsed = urlparse(self.path)
        if parsed.path == "/api/alive":
            return self._stay_connected()
        if parsed.path == "/api/defaults":
            return self._send_json(
                {
                    "app": APP_NAME,
                    "engineVersion": engine.current_version(),
                    "outputDir": str(default_download_dir()),
                    "ffmpegAvailable": bool(self._find_ffmpeg()),
                }
            )
        if parsed.path == "/api/jobs":
            return self._send_json(self.server.manager.list_public())
        if parsed.path.startswith("/api/jobs/"):
            job_id = parsed.path.rsplit("/", 1)[-1]
            try:
                return self._send_json(self.server.manager.public(self.server.manager.get(job_id)))
            except UserError as error:
                return self._json_error(str(error), HTTPStatus.NOT_FOUND)
        return self._serve_static(parsed.path)

    def do_POST(self) -> None:
        if not self._trusted_request():
            return self._json_error("허용되지 않은 요청입니다.", HTTPStatus.FORBIDDEN)
        try:
            body = self._read_json()
            if self.path.startswith("/api/jobs/") and self.path.endswith("/retry"):
                parts = self.path.split("/")
                if len(parts) != 5 or not parts[3]:
                    return self._json_error("요청 경로를 찾을 수 없습니다.", HTTPStatus.NOT_FOUND)
                original = self.server.manager.get(parts[3])
                if (not original.options or original.options.mode != "image") and not self._find_ffmpeg():
                    raise UserError("FFmpeg를 찾을 수 없습니다. 설치와 PATH 설정을 확인해 주세요.")
                job = self.server.manager.retry(parts[3])
                return self._send_json(self.server.manager.public(job), HTTPStatus.ACCEPTED)
            if self.path == "/api/inspect":
                url = normalize_media_url(body.get("url"))
                with self.server.in_use("_inspections"):
                    video = inspect_with_worker(url, WORKER_PATH, update_engine=self.server.manager.update_engine)
                return self._send_json({"video": video})
            if self.path == "/api/jobs":
                url = normalize_media_url(body.get("url"))
                options = parse_download_options(body)
                if options.mode == "image" and media_platform(url) != "Instagram":
                    raise UserError("이미지 저장은 Instagram 게시물에서만 지원합니다.")
                output_dir = validate_output_dir(body.get("outputDir"))
                if options.mode != "image" and not self._find_ffmpeg():
                    raise UserError("FFmpeg를 찾을 수 없습니다. 설치와 PATH 설정을 확인해 주세요.")
                job = self.server.manager.start(
                    url,
                    options,
                    output_dir,
                    source_title=body.get("sourceTitle", ""),
                )
                return self._send_json(self.server.manager.public(job), HTTPStatus.ACCEPTED)
            if self.path == "/api/open-folder":
                output_dir = validate_output_dir(body.get("outputDir"), require_writable=False)
                self._open_folder(output_dir)
                return self._send_json({"ok": True})
            return self._json_error("요청 경로를 찾을 수 없습니다.", HTTPStatus.NOT_FOUND)
        except DuplicateJobError as error:
            return self._json_error(str(error), HTTPStatus.CONFLICT)
        except EngineError as error:
            return self._send_json({"error": str(error), "engine": error.engine.public()}, HTTPStatus.BAD_REQUEST)
        except UserError as error:
            return self._json_error(str(error), HTTPStatus.BAD_REQUEST)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return self._json_error("요청 형식이 올바르지 않습니다.", HTTPStatus.BAD_REQUEST)
        except OSError:
            return self._json_error("폴더를 열지 못했습니다.", HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_DELETE(self) -> None:
        if not self._trusted_request():
            return self._json_error("허용되지 않은 요청입니다.", HTTPStatus.FORBIDDEN)
        if not self.path.startswith("/api/jobs/"):
            return self._json_error("요청 경로를 찾을 수 없습니다.", HTTPStatus.NOT_FOUND)
        try:
            job_id = self.path.rsplit("/", 1)[-1]
            job = self.server.manager.cancel(job_id)
            return self._send_json(self.server.manager.public(job))
        except UserError as error:
            return self._json_error(str(error), HTTPStatus.NOT_FOUND)

    def _stay_connected(self) -> None:
        """A connection that lasts as long as the tab. When it breaks, the tab is closed."""
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with self.server.in_use("_open_pages"):
            try:
                while True:
                    self.wfile.write(b": alive\n\n")
                    self.wfile.flush()
                    time.sleep(1)
            except OSError:
                return

    def _trusted_request(self) -> bool:
        host_header = self.headers.get("Host", "")
        try:
            parsed_host = urlparse(f"//{host_header}")
            host = (parsed_host.hostname or "").lower()
            port = parsed_host.port
        except ValueError:
            return False
        if host not in {"127.0.0.1", "localhost"}:
            return False
        if port not in {None, self.server.server_port}:
            return False
        origin = self.headers.get("Origin")
        if not origin:
            return True
        try:
            parsed_origin = urlparse(origin)
            return (
                parsed_origin.scheme == "http"
                and (parsed_origin.hostname or "").lower() in {"127.0.0.1", "localhost"}
                and parsed_origin.port == self.server.server_port
            )
        except ValueError:
            return False

    def _read_json(self) -> dict[str, object]:
        if self.headers.get_content_type() != "application/json":
            raise UserError("JSON 요청만 사용할 수 있습니다.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise UserError("요청 크기가 올바르지 않습니다.") from error
        if length <= 0 or length > MAX_BODY:
            raise UserError("요청 크기가 올바르지 않습니다.")
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(body, dict):
            raise UserError("요청 형식이 올바르지 않습니다.")
        return body

    def _serve_static(self, path: str) -> None:
        routes = {"/": "index.html", "/app.js": "app.js", "/i18n.js": "i18n.js", "/styles.css": "styles.css"}
        filename = routes.get(path)
        if not filename:
            return self._json_error("페이지를 찾을 수 없습니다.", HTTPStatus.NOT_FOUND)
        content = (STATIC_DIR / filename).read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mimetypes.guess_type(filename)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _send_json(self, payload: dict[str, object], status: HTTPStatus = HTTPStatus.OK) -> None:
        content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _json_error(self, message: str, status: HTTPStatus) -> None:
        self._send_json({"error": message}, status)

    @staticmethod
    def _find_ffmpeg() -> str | None:
        import shutil

        return shutil.which("ffmpeg")

    @staticmethod
    def _open_folder(path: Path) -> None:
        if os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])


def is_mediadrop(port: int) -> bool:
    try:
        direct = build_opener(ProxyHandler({}))
        with direct.open(f"http://127.0.0.1:{port}/api/defaults", timeout=2) as response:
            return json.load(response).get("app") == APP_NAME
    except (OSError, ValueError, AttributeError):
        return False


def create_server(port: int = 8765) -> LocalDownloaderServer:
    manager = JobManager(WORKER_PATH, update_engine=engine.update)
    last_error: OSError | None = None
    ports = [port] if port == 0 else range(port, port + 10)
    for candidate in ports:
        try:
            return LocalDownloaderServer(("127.0.0.1", candidate), manager)
        except OSError as error:
            if is_mediadrop(candidate):
                raise AlreadyRunning(candidate) from None
            last_error = error
    raise RuntimeError("사용 가능한 로컬 포트를 찾지 못했습니다.") from last_error


def main() -> int:
    parser = argparse.ArgumentParser(description="MediaDrop")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    try:
        server = create_server(args.port)
    except AlreadyRunning as running:
        url = f"http://127.0.0.1:{running.port}"
        print(f"MediaDrop이 이미 실행 중입니다: {url}", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        return 0
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"MediaDrop: {url}", flush=True)
    print("브라우저 탭을 닫으면 진행 중인 다운로드를 마친 뒤 종료됩니다.", flush=True)
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    threading.Thread(target=engine.update, daemon=True).start()
    threading.Thread(
        target=server.stop_when_unused,
        kwargs={"first_wait": None if args.no_browser else 120},
        daemon=True,
    ).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.manager.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
