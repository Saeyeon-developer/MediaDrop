"""Keep yt-dlp current without touching the locked environment.

uv.lock pins a version that is known to work. Newer versions are installed side by
side in .engine/, and every worker process loads the newest one when it starts. So an
update needs no restart, and a running download keeps the version it started with.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path


ROOT = Path(__file__).resolve().parent
ENGINE_DIR = ROOT / ".engine"
REQUIREMENT = "yt-dlp[default]"
# Some dependencies are compiled for one Python version only.
PYTHON_TAG = f"cp{sys.version_info.major}{sys.version_info.minor}-"
CHECK_TIMEOUT = 20
INSTALL_TIMEOUT = 180
_update_lock = threading.Lock()


@dataclass(frozen=True)
class EngineState:
    version: str
    checked: bool  # False if it is unknown whether a newer version exists.

    def public(self) -> dict[str, object]:
        return {"version": self.version, "checked": self.checked}


def version_key(version: object) -> tuple[int, ...]:
    return tuple(int(number) for number in re.findall(r"\d+", str(version or "")))


def is_newer(version: object, than: object) -> bool:
    return version_key(version) > version_key(than)


def _side_installs() -> list[Path]:
    """Finished installs for this Python, newest first."""
    try:
        found = [path for path in ENGINE_DIR.iterdir() if path.name.startswith(PYTHON_TAG)]
    except OSError:
        return []
    return sorted(found, key=lambda path: version_key(path.name.removeprefix(PYTHON_TAG)), reverse=True)


def _current() -> tuple[str, Path | None]:
    try:
        locked = metadata.version("yt-dlp")
    except metadata.PackageNotFoundError:
        locked = ""
    for path in _side_installs()[:1]:
        version = path.name.removeprefix(PYTHON_TAG)
        if is_newer(version, locked):
            return version, path
    return locked, None


def current_version() -> str:
    return _current()[0]


def activate() -> None:
    """Make this process import the newest installed yt-dlp."""
    path = _current()[1]
    if path:
        sys.path.insert(1, str(path))


def _run(command: list[str], *, timeout: int, stdin: str = "") -> str | None:
    try:
        result = subprocess.run(
            command,
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=ROOT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def _uv() -> str | None:
    return os.environ.get("UV") or shutil.which("uv")


def _latest(uv: str) -> tuple[str, list[str]] | None:
    """Ask PyPI for the newest release and the exact dependencies it needs."""
    output = _run(
        [uv, "pip", "compile", "-", "--quiet", "--no-header", "--no-annotate", "--python", sys.executable],
        timeout=CHECK_TIMEOUT,
        stdin=REQUIREMENT,
    )
    pins = [line.strip() for line in (output or "").splitlines() if "==" in line]
    for pin in pins:
        match = re.match(r"yt-dlp(?:\[[^\]]*\])?==([0-9.]+)", pin)
        if match:
            return match[1], pins
    return None


def _install(uv: str, version: str, pins: list[str]) -> bool:
    staging = ENGINE_DIR / f"tmp-{uuid.uuid4().hex}"
    target = ENGINE_DIR / f"{PYTHON_TAG}{version}"
    try:
        ENGINE_DIR.mkdir(exist_ok=True)
        installed = _run(
            [uv, "pip", "install", "--quiet", "--no-deps", "--python", sys.executable, "--target", str(staging), *pins],
            timeout=INSTALL_TIMEOUT,
        )
        if installed is None:
            return False
        # Only a version that really starts may replace the one in use.
        probe = "import sys; sys.path.insert(0, sys.argv[1]); import yt_dlp; print(yt_dlp.version.__version__)"
        reported = _run([sys.executable, "-c", probe, str(staging)], timeout=60)
        if reported is None or version_key(reported) != version_key(version):
            return False
        for _ in range(10):
            try:
                staging.rename(target)
                return True
            except OSError:
                if target.exists():
                    return True  # Another MediaDrop process was faster.
                time.sleep(0.3)  # A virus scanner may still be reading the new files.
        return False
    except OSError:
        return False
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _remove_old_installs() -> None:
    # The previous version stays, as a running download may still be using it.
    keep = {path.name for path in _side_installs()[:2]}
    try:
        others = [path for path in ENGINE_DIR.iterdir() if path.name not in keep]
    except OSError:
        return
    for path in others:
        if not path.name.startswith("tmp-") or time.time() - path.stat().st_mtime > 3600:
            shutil.rmtree(path, ignore_errors=True)


def update() -> EngineState:
    """Install the newest yt-dlp if there is one. Never raises: the old version stays usable."""
    with _update_lock:
        uv = _uv()
        latest = _latest(uv) if uv else None
        if not latest:
            return EngineState(current_version(), checked=False)
        version, pins = latest
        if is_newer(version, current_version()):
            if not _install(uv, version, pins):
                return EngineState(current_version(), checked=False)
            _remove_old_installs()
        return EngineState(current_version(), checked=True)


def main() -> int:
    before = current_version()
    print(f"yt-dlp {before}: 새 버전을 확인합니다...", flush=True)
    state = update()
    if is_newer(state.version, before):
        print(f"yt-dlp {state.version} 버전으로 업데이트했습니다. MediaDrop을 다시 켤 필요는 없습니다.")
    elif state.checked:
        print("이미 최신 버전입니다.")
    else:
        print("업데이트하지 못했습니다. 인터넷 연결을 확인한 뒤 다시 시도해 주세요.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
