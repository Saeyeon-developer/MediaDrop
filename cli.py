"""Non-interactive entry point. Each invocation writes one JSON result to stdout."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import engine
from core import DownloadOptions, UserError, normalize_media_url, parse_download_options
from jobs import EngineError, JobManager, inspect_with_worker


WORKER = Path(__file__).with_name("worker.py").resolve()
FOLDERS = {"video": "videos", "image": "images", "audio": "audio"}


class CliError(Exception):
    def __init__(self, code: str, message: str, **details: object):
        super().__init__(message)
        self.code = code
        self.details = details


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise CliError("invalid_arguments", message)


def arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = Parser(description="MediaDrop JSON media downloader")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="List available items without downloading")
    inspect.add_argument("url")
    save = commands.add_parser("download", allow_abbrev=False, help="Save media inside a project and report final paths")
    save.add_argument("url")
    save.add_argument("--project", type=Path, default=Path.cwd(), help="Existing project root (default cwd)")
    save.add_argument("--output-dir", type=Path, help="Destination inside the project (default assets/<type>)")
    save.add_argument("--format", choices=["auto", "mp4", "mp3", "m4a", "image"], default="auto")
    save.add_argument("--quality", choices=["720", "1080", "best"], default="1080")
    select = save.add_mutually_exclusive_group()
    select.add_argument("--index", type=int, help="Use mediaIndex from inspect")
    select.add_argument("--all", action="store_true", help="Save all matching items from this post")
    # Keep older agent commands working without requiring a confirmation flag.
    save.add_argument("--confirm-rights", action="store_true", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def project_directory(args: argparse.Namespace) -> Path:
    project = args.project.expanduser().resolve()
    if not project.is_dir():
        raise CliError("invalid_project", "기존 프로젝트 폴더를 지정해 주세요.")
    return project


def destination(project: Path, override: Path | None, mode: str) -> Path:
    path = (project / (override or Path("assets") / FOLDERS[mode])).resolve()
    if not path.is_relative_to(project) or (path.exists() and not path.is_dir()):
        raise CliError("invalid_output", "프로젝트 안의 저장 폴더를 지정해 주세요.")
    return path


def select_items(args: argparse.Namespace, items: list[dict]) -> list[tuple[dict, DownloadOptions]]:
    matches = []
    for item in items:
        if args.index is not None and item["mediaIndex"] != args.index:
            continue
        image = item["type"] == "image"
        if args.format != "auto" and image != (args.format == "image"):
            continue
        mode = "image" if image else "audio" if args.format in {"mp3", "m4a"} else "video"
        options = parse_download_options({
            "mode": mode,
            "quality": args.quality,
            "audioFormat": args.format if mode == "audio" else "mp3",
            "mediaIndex": item["mediaIndex"],
            "mediaId": item["id"],
        })
        matches.append((item, options))
    if not matches:
        raise CliError("no_match", "번호와 형식에 맞는 항목이 없습니다.", items=items)
    if len(matches) > 1 and not args.all:
        raise CliError("selection_required", "--index 또는 --all을 지정해 주세요.",
                       items=[item for item, _ in matches])
    return matches


def run(args: argparse.Namespace, files: list[dict]) -> dict:
    url = normalize_media_url(args.url)
    if args.command == "download":
        project = project_directory(args)
        if args.output_dir:
            destination(project, args.output_dir, "video")

    # Signed thumbnail URLs and tracking parameters do not belong in agent logs.
    inspection = inspect_with_worker(url, WORKER, update_engine=engine.update)
    items = [{key: value for key, value in item.items() if key not in {"thumbnail", "webpageUrl"}}
             for item in inspection["items"]]
    # Say so when YouTube may offer more qualities than yt-dlp could see.
    limited = {"limited": inspection["limited"]} if inspection.get("limited") else {}
    if args.command == "inspect":
        return {"ok": True, "items": items, **limited}

    selected = select_items(args, items)
    if any(opts.mode != "image" for _, opts in selected) and not shutil.which("ffmpeg"):
        raise CliError("ffmpeg_required", "영상과 오디오 저장에는 FFmpeg가 필요합니다.")
    manager = JobManager(WORKER, update_engine=engine.update)
    try:
        for item, options in selected:
            folder = destination(project, args.output_dir, options.mode)
            folder.mkdir(parents=True, exist_ok=True)
            job = manager.start(url, options, folder, source_title=item["title"])
            while not job.finished.wait(0.5):
                pass  # Timed waits allow Ctrl+C to interrupt on Windows.
            if job.status != "complete" or not job.output_path:
                known = {"engine": job.engine.public()} if job.engine else {}
                raise CliError("download_failed", job.error or "저장하지 못했습니다.", mediaIndex=options.media_index, **known)
            path = Path(job.output_path).resolve()
            if path.parent != folder or not path.is_file() or not path.stat().st_size:
                raise CliError("invalid_file", "완료된 파일을 확인할 수 없습니다.", mediaIndex=options.media_index)
            files.append({
                "mediaIndex": options.media_index, "mediaId": options.media_id,
                "type": options.mode, "path": str(path), "relativePath": path.relative_to(project).as_posix(),
                "bytes": path.stat().st_size, "alreadyExisted": job.already_existed,
            })
    finally:
        manager.shutdown()
    return {"ok": True, "files": files, **limited}


def main(argv: list[str] | None = None) -> int:
    files = []
    try:
        result = run(arguments(argv), files)
    except CliError as error:
        result = {"ok": False, "code": error.code, "error": str(error), **error.details}
    except EngineError as error:
        result = {"ok": False, "code": "media_error", "error": str(error), "engine": error.engine.public()}
    except UserError as error:
        result = {"ok": False, "code": "media_error", "error": str(error)}
    except (OSError, RuntimeError, ValueError):
        result = {"ok": False, "code": "path_error", "error": "저장 경로와 폴더 권한을 확인해 주세요."}
    except KeyboardInterrupt:
        result = {"ok": False, "code": "cancelled", "error": "다운로드를 취소했습니다."}
    if not result["ok"]:
        result["files"] = files
    print(json.dumps(result, ensure_ascii=True))
    if result["ok"]:
        return 0
    return 2 if result["code"] == "invalid_arguments" else 1


if __name__ == "__main__":
    raise SystemExit(main())
