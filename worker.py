from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import engine
from core import STAGING_DIR, UserError, friendly_error, may_be_outdated, media_platform, normalize_media_url


def emit(event: str, **payload: object) -> None:
    # ASCII-only JSON keeps the worker protocol readable even when a Windows
    # console is configured for a legacy code page such as CP949.
    print(json.dumps({"event": event, **payload}, ensure_ascii=True), flush=True)


def emit_failure(error: Exception) -> None:
    # The version lets the caller judge whether an update is worth another try.
    details = {"engine": engine.current_version()} if may_be_outdated(error) else {}
    emit("error", message=friendly_error(error), **details)


class QuietLogger:
    """Keep yt-dlp silent, but remember when it could not see every quality."""

    def __init__(self) -> None:
        self.limited: str | None = None

    def debug(self, message: str) -> None:
        return None

    def warning(self, message: str) -> None:
        if "formats may be missing" in message:
            runtime = "No supported JavaScript runtime" in message
            self.limited = "runtime" if runtime else self.limited or "formats"

    def error(self, message: str) -> None:
        return None


def _require_yt_dlp():
    try:
        import yt_dlp  # type: ignore
    except ImportError as error:
        raise RuntimeError("yt-dlp가 설치되지 않았습니다. start.cmd로 실행해 주세요.") from error
    return yt_dlp


# YouTube hides some formats behind JavaScript challenges. yt-dlp solves them with
# whichever of these programs is installed.
JS_RUNTIMES = {"deno": {}, "node": {}}


def _extraction_options(logger: QuietLogger | None = None) -> dict[str, object]:
    return {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "playlistend": 50,
        "allowed_extractors": ["youtube$", "instagram$", "tiktok$", "vm\\.tiktok$", "twitter$"],
        "format": "bv*+ba/bv*/ba/b",
        "socket_timeout": 20,
        "js_runtimes": JS_RUNTIMES,
        "logger": logger or QuietLogger(),
    }


def _media_entries(info: object) -> list[tuple[int, dict[str, object]]]:
    if not isinstance(info, dict):
        raise UserError("영상 정보를 가져오지 못했습니다.")
    raw_entries = info.get("entries") if info.get("_type") in {"playlist", "multi_video"} else [info]
    result = []
    for index, entry in enumerate(raw_entries or [], 1):
        if index > 50:
            break
        if not isinstance(entry, dict):
            continue
        index = int(entry.get("media_index") or index)
        formats = entry.get("formats") or [entry]
        if any(
            isinstance(fmt, dict) and fmt.get("url") and fmt.get("vcodec") != "none"
            and fmt.get("ext") not in {"mp3", "m4a", "ogg", "opus", "wav", "jpg", "jpeg", "png", "webp"}
            for fmt in formats
        ):
            result.append((index, entry))
    if not result:
        raise UserError("이 게시물에서 저장 가능한 영상을 찾지 못했습니다. Instagram 사진은 이미지 형식을 선택해 주세요.")
    return result


def _validate_media(info: dict[str, object]) -> None:
    if info.get("is_live") or info.get("live_status") in {"is_live", "is_upcoming", "post_live"}:
        raise UserError("라이브 또는 예약 방송은 지원하지 않습니다.")
    if info.get("availability") in {"private", "premium_only", "subscriber_only", "needs_auth"}:
        raise UserError("로그인 또는 별도 권한이 필요한 영상은 지원하지 않습니다.")
    if float(info.get("age_limit") or 0) >= 18:
        raise UserError("연령 확인이 필요한 영상은 지원하지 않습니다.")
    if info.get("has_drm"):
        raise UserError("DRM으로 보호된 영상은 지원하지 않습니다.")


def _media_summary(info: dict[str, object], url: str, index: int) -> dict[str, object]:
    thumbnails = info.get("thumbnails") or []
    thumbnail = str(info.get("thumbnail") or (thumbnails[-1].get("url") if thumbnails else "") or "")
    if urlparse(thumbnail).scheme != "https":
        thumbnail = ""
    return {
        "id": str(info.get("id") or ""),
        "title": str(info.get("title") or "제목 없음"),
        "channel": str(info.get("channel") or info.get("uploader") or info.get("uploader_id") or "작성자 정보 없음"),
        "duration": int(info.get("duration") or 0),
        "thumbnail": thumbnail,
        "webpageUrl": url,
        "platform": media_platform(url),
        "mediaIndex": index,
        "type": info.get("media_type", "video"),
        "width": int(info.get("width") or 0),
        "height": int(info.get("height") or 0),
    }


def _instagram_product_entries(product: dict, video_info: dict) -> list[dict]:
    """Keep carousel positions and IDs shared with yt-dlp's video extractor."""
    children = product.get("carousel_media") or [product]
    entries = video_info.get("entries") if video_info.get("_type") == "playlist" else [video_info]
    result = []
    for index, (child, entry) in enumerate(zip(children, entries), 1):
        if index > 50:
            break
        if entry.get("formats"):
            result.append({**entry, "media_type": "video", "media_index": index})
            continue
        if child.get("media_type") == 2 or child.get("video_versions"):
            continue  # A video cover is not a photo in the post.
        candidates = [image for image in (child.get("image_versions2") or {}).get("candidates", [])
                      if isinstance(image, dict) and _instagram_image_url(image.get("url"))]
        if not candidates:
            continue
        image = max(candidates, key=lambda item: int(item.get("width") or 0) * int(item.get("height") or 0))
        result.append({**entry, "media_type": "image", "media_index": index,
                       "title": f"{product.get('user', {}).get('username') or 'Instagram'} · 이미지 {index}",
                       "image_url": image["url"], "thumbnail": image["url"],
                       "width": image.get("width") or child.get("original_width", 0),
                       "height": image.get("height") or child.get("original_height", 0)})
    return result


def _instagram_image_url(value: object) -> bool:
    parsed = urlparse(str(value or ""))
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and not parsed.username and not parsed.password and any(
        host.endswith("." + domain) for domain in ("cdninstagram.com", "fbcdn.net"))


def _instagram_entries(url: str) -> list[dict]:
    # Extend only media parsing; yt-dlp still owns anonymous access, login gates,
    # session setup and changing Instagram request details.
    from yt_dlp.extractor.instagram import InstagramIE

    class InstagramMediaIE(InstagramIE):
        def _extract_product(self, product_info, video_id=None, get_comments=True):
            product = product_info[0] if isinstance(product_info, list) else product_info
            videos = super()._extract_product(product, video_id, get_comments=False)
            return {"_type": "playlist", "id": video_id,
                    "entries": _instagram_product_entries(product, videos)}

    with _require_yt_dlp().YoutubeDL(_extraction_options()) as downloader:
        # Avoid YoutubeDL's video-only format processing for photo entries.
        info = InstagramMediaIE(downloader).extract(url)
    entries = list(info.get("entries") or [])
    if not entries:
        raise UserError("이 게시물에서 저장 가능한 영상이나 이미지를 찾지 못했습니다.")
    for entry in entries:
        _validate_media(entry)
        entry.setdefault("extractor", "instagram")
        entry.setdefault("extractor_key", "Instagram")
        entry.setdefault("webpage_url", url)
    return entries


def _select_media(info: object, config: dict[str, str]) -> dict[str, object]:
    entries = _media_entries(info)
    requested = config.get("media_index")
    if not requested and len(entries) != 1:
        raise UserError("게시물에 영상이 여러 개 있습니다. 링크를 분석한 뒤 저장할 영상을 선택해 주세요.")
    index = int(requested) if requested else entries[0][0]
    selected = next((entry for item_index, entry in entries if item_index == index), None)
    if selected is None or (config.get("media_id") and str(selected.get("id") or "") != config["media_id"]):
        raise UserError("선택한 영상이 변경되었거나 없어졌습니다. 링크를 다시 분석해 주세요.")
    _validate_media(selected)
    return selected


def inspect_video(url: str) -> int:
    try:
        url = normalize_media_url(url)
        if media_platform(url) == "Instagram":
            entries = _instagram_entries(url)
            items = [_media_summary(entry, url, entry["media_index"]) for entry in entries]
            emit("inspected", video={**items[0], "items": items})
            return 0
        yt_dlp = _require_yt_dlp()
        logger = QuietLogger()
        with yt_dlp.YoutubeDL(_extraction_options(logger)) as downloader:
            info = downloader.extract_info(url, download=False)
        entries = _media_entries(info)
        for _, entry in entries:
            _validate_media(entry)
        items = [_media_summary(entry, url, index) for index, entry in entries]
        emit("inspected", video={**items[0], "items": items, "limited": logger.limited})
        return 0
    except Exception as error:
        emit_failure(error)
        return 1


def _format_selector(config: dict[str, str]) -> str:
    if config["mode"] == "audio":
        return "bestaudio[ext=m4a]/bestaudio/best"
    height = config["quality"]
    limit = "" if height == "best" else f"[height<=?{height}]"
    return (
        f"bv*[ext=mp4]{limit}+ba[ext=m4a]/b[ext=mp4]{limit}"
        f"/bv*{limit}+ba/bv*{limit}/b{limit}"
    )


def _postprocessors(config: dict[str, str]) -> list[dict[str, object]]:
    if config["mode"] != "audio":
        return [{"key": "FFmpegVideoConvertor", "preferedformat": "mp4"}]
    if config["audio_format"] == "mp3":
        return [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]
    return [{"key": "FFmpegExtractAudio", "preferredcodec": "m4a", "preferredquality": "0"}]


def _safe_cleanup(temp_dir: Path, output_dir: Path) -> None:
    if temp_dir.exists() and temp_dir.resolve().parent == output_dir / STAGING_DIR:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _publish(source: Path, destination: Path) -> bool:
    """Publish a complete file without replacing another concurrent job's output."""
    if source.is_symlink() or not source.stat().st_size:
        raise UserError("다운로드한 파일을 확인하지 못했습니다.")
    try:
        if os.name == "nt":
            source.rename(destination)  # Windows refuses an existing destination.
        else:
            os.link(source, destination)  # The staging directory is on the same volume.
    except FileExistsError:
        if destination.is_symlink() or not destination.is_file() or not destination.stat().st_size:
            raise UserError("같은 이름의 파일을 사용할 수 없습니다. 저장 위치를 확인해 주세요.")
        return True
    return False


def _pick_final_file(temp_dir: Path, config_path: Path) -> Path:
    candidates = [
        path
        for path in temp_dir.iterdir()
        if path.is_file()
        and path.resolve() != config_path.resolve()
        and not path.name.endswith((".part", ".ytdl", ".temp"))
    ]
    if not candidates:
        raise RuntimeError("완료된 파일을 찾을 수 없습니다.")
    if len(candidates) != 1:
        raise RuntimeError("완료 파일이 여러 개입니다. 저장할 영상 하나를 선택해 주세요.")
    return candidates[0]


def download(config_path: Path) -> int:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    output_dir = Path(config["output_dir"]).resolve()
    temp_dir = Path(config["temp_dir"]).resolve()
    if temp_dir.parent != output_dir / STAGING_DIR or config_path.resolve().parent != temp_dir:
        emit("error", message="안전하지 않은 임시 저장 경로입니다.")
        return 1
    temp_dir.mkdir(parents=True, exist_ok=True)
    if config["mode"] == "image":
        return _download_image(config, temp_dir, output_dir)
    yt_dlp = _require_yt_dlp()
    suffix = str(config["label"])
    identifier = "%(id)s" if media_platform(config["url"]) == "YouTube" else "%(extractor_key)s-%(id)s"

    def progress_hook(data: dict[str, object]) -> None:
        status = str(data.get("status") or "")
        if status == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            downloaded = data.get("downloaded_bytes") or 0
            percent = (float(downloaded) / float(total) * 100) if total else None
            emit(
                "progress",
                status="downloading",
                percent=round(percent, 1) if percent is not None else None,
                speed=data.get("speed"),
                eta=data.get("eta"),
            )
        elif status == "finished":
            emit("progress", status="postprocessing", percent=100)

    def postprocessor_hook(data: dict[str, object]) -> None:
        if data.get("status") == "started":
            emit("progress", status="postprocessing", percent=100)

    options: dict[str, object] = {
        "format": _format_selector(config),
        "outtmpl": str(temp_dir / f"%(title).160B [{identifier}] [{suffix}].%(ext)s"),
        "windowsfilenames": True,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "overwrites": False,
        "continuedl": True,
        "socket_timeout": 20,
        "js_runtimes": JS_RUNTIMES,
        "logger": QuietLogger(),
        "progress_hooks": [progress_hook],
        "postprocessor_hooks": [postprocessor_hook],
        "postprocessors": _postprocessors(config),
    }
    if config["mode"] == "video":
        options["merge_output_format"] = "mp4"

    try:
        emit("progress", status="downloading", percent=0, speed=None, eta=None)
        url = normalize_media_url(config["url"])
        if media_platform(url) == "Instagram":
            source_info = {"_type": "playlist", "entries": _instagram_entries(url)}
        else:
            with yt_dlp.YoutubeDL(_extraction_options()) as downloader:
                source_info = downloader.extract_info(url, download=False)
        selected = _select_media(source_info, config)
        # extract_info(download=False) already selects a format. A later
        # selection can switch from separate streams to a single file, so
        # discard the earlier merge plan before processing the entry again.
        selected = {key: value for key, value in selected.items()
                    if key not in {"requested_formats", "requested_downloads"}}
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.process_ie_result(selected, download=True)
        if not isinstance(info, dict):
            raise RuntimeError("다운로드 결과를 확인하지 못했습니다.")
        source = _pick_final_file(temp_dir, config_path)
        destination = output_dir / source.name
        already_existed = _publish(source, destination)
        emit(
            "complete",
            outputPath=str(destination),
            outputName=destination.name,
            alreadyExisted=already_existed,
        )
        return 0
    except Exception as error:
        emit_failure(error)
        return 1
    finally:
        _safe_cleanup(temp_dir, output_dir)


def _image_extension(header: bytes) -> str:
    if header.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "webp"
    raise UserError("서버가 올바른 이미지 파일을 보내지 않았습니다. 링크를 다시 분석해 주세요.")


def _download_image(config: dict[str, str], temp_dir: Path, output_dir: Path) -> int:
    try:
        url = normalize_media_url(config["url"])
        if media_platform(url) != "Instagram":
            raise UserError("이미지 저장은 Instagram 게시물에서만 지원합니다.")
        emit("progress", status="downloading", percent=0, speed=None, eta=None)
        images = [item for item in _instagram_entries(url) if item["media_type"] == "image"]
        requested = config.get("media_index")
        if not images or (not requested and len(images) != 1):
            raise UserError("링크를 분석한 뒤 저장할 이미지를 선택해 주세요.")
        index = int(requested) if requested else images[0]["media_index"]
        selected = next((item for item in images if item["media_index"] == index), None)
        if selected is None or (config.get("media_id") and selected["id"] != config["media_id"]):
            raise UserError("선택한 이미지가 변경되었거나 없어졌습니다. 링크를 다시 분석해 주세요.")
        image_url = selected["image_url"]
        if not _instagram_image_url(image_url):
            raise UserError("이미지 주소를 안전하게 확인하지 못했습니다.")
        request = Request(image_url, headers={"Referer": "https://www.instagram.com/", "User-Agent": "Mozilla/5.0"})
        source = temp_dir / "image.part"
        with urlopen(request, timeout=20) as response, source.open("wb") as target:
            if not _instagram_image_url(response.geturl()):
                raise UserError("이미지 주소를 안전하게 확인하지 못했습니다.")
            total = int(response.headers.get("Content-Length") or 0)
            downloaded = 0
            header = response.read(512)
            extension = _image_extension(header)
            while header:
                target.write(header)
                downloaded += len(header)
                emit("progress", status="downloading", percent=round(downloaded / total * 100, 1) if total else None)
                header = response.read(256 * 1024)
            if total and downloaded != total:
                raise UserError("이미지를 끝까지 받지 못했습니다. 다시 다운로드해 주세요.")
        name = re.sub(r"[^A-Za-z0-9_-]", "_", str(selected["id"]))[:100]
        destination = output_dir / f"Instagram-{name} [image-original].{extension}"
        already_existed = _publish(source, destination)
        emit("complete", outputPath=str(destination), outputName=destination.name, alreadyExisted=already_existed)
        return 0
    except Exception as error:
        emit_failure(error)
        return 1
    finally:
        _safe_cleanup(temp_dir, output_dir)


def main() -> int:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--inspect")
    group.add_argument("--job-file", type=Path)
    args = parser.parse_args()
    engine.activate()
    if args.inspect:
        return inspect_video(args.inspect)
    return download(args.job_file.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
