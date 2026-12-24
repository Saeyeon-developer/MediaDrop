from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse


VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com"}
STAGING_DIR = ".mediadrop"


class UserError(ValueError):
    """An expected error that is safe to show in the local UI."""


@dataclass(frozen=True)
class DownloadOptions:
    mode: str
    quality: str = "1080"
    audio_format: str = "mp3"
    media_index: int | None = None
    media_id: str = ""

    @property
    def label(self) -> str:
        if self.mode == "image":
            return "image-original"
        if self.mode == "video":
            return f"video-{self.quality}p" if self.quality != "best" else "video-best"
        return f"audio-{self.audio_format}"


def _valid_video_id(value: str | None) -> str:
    if not value or not VIDEO_ID.fullmatch(value):
        raise UserError("올바른 YouTube 영상 링크를 입력해 주세요.")
    return value


def normalize_youtube_url(value: object) -> str:
    raw = str(value or "").strip()
    if not raw:
        raise UserError("YouTube 링크를 입력해 주세요.")
    if len(raw) > 2_048:
        raise UserError("링크가 너무 깁니다.")

    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
        raise UserError("http 또는 https 형식의 YouTube 링크만 사용할 수 있습니다.")
    host = (parsed.hostname or "").lower().rstrip(".")
    try:
        port = parsed.port
    except ValueError as error:
        raise UserError("올바른 YouTube 링크를 입력해 주세요.") from error
    if port not in {None, 80, 443}:
        raise UserError("일반 YouTube 링크만 사용할 수 있습니다.")

    if host == "youtu.be":
        video_id = _valid_video_id(parsed.path.strip("/").split("/", 1)[0])
        return f"https://www.youtube.com/watch?v={video_id}"

    if host not in YOUTUBE_HOSTS:
        raise UserError("YouTube 영상 또는 Shorts 링크만 사용할 수 있습니다.")

    segments = [segment for segment in parsed.path.split("/") if segment]
    if segments and segments[0].lower() == "playlist":
        raise UserError("재생목록은 지원하지 않습니다. 영상 한 편의 링크를 입력해 주세요.")

    if segments and segments[0].lower() == "shorts":
        video_id = _valid_video_id(segments[1] if len(segments) > 1 else None)
        return f"https://www.youtube.com/watch?v={video_id}"

    if parsed.path in {"/watch", "watch"}:
        video_id = _valid_video_id(parse_qs(parsed.query).get("v", [None])[0])
        return f"https://www.youtube.com/watch?v={video_id}"

    raise UserError("일반 영상 또는 Shorts 한 편의 링크를 입력해 주세요.")


def normalize_media_url(value: object) -> str:
    raw = str(value or "").strip()
    if not raw:
        raise UserError("YouTube, Instagram, TikTok 또는 X 영상 링크를 입력해 주세요.")
    if len(raw) > 2_048 or any(char.isspace() or ord(char) < 32 for char in raw):
        raise UserError("올바른 영상 링크를 입력해 주세요.")
    try:
        parsed = urlparse(raw)
        host = (parsed.hostname or "").lower().rstrip(".")
        port = parsed.port
    except ValueError as error:
        raise UserError("올바른 영상 링크를 입력해 주세요.") from error
    if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password or port not in {None, 80, 443}:
        raise UserError("일반 http 또는 https 영상 링크만 사용할 수 있습니다.")
    if host in YOUTUBE_HOSTS or host == "youtu.be":
        return normalize_youtube_url(raw)
    path = parsed.path.rstrip("/")
    if host in {"instagram.com", "www.instagram.com", "m.instagram.com"}:
        if re.fullmatch(r"/(?:p|reel|tv)/[A-Za-z0-9_-]+", path):
            return f"https://www.instagram.com{path}/"
        raise UserError("Instagram 게시물 또는 Reels 영상 링크를 입력해 주세요.")
    if host in {"tiktok.com", "www.tiktok.com", "m.tiktok.com"}:
        if re.fullmatch(r"/@[A-Za-z0-9_.-]+/video/[0-9]+", path) or re.fullmatch(r"/t/[A-Za-z0-9_]+", path):
            return f"https://www.tiktok.com{path}"
        raise UserError("TikTok 영상 또는 공유 링크를 입력해 주세요. 사진·프로필·라이브는 지원하지 않습니다.")
    if host in {"vm.tiktok.com", "vt.tiktok.com"}:
        if re.fullmatch(r"/[A-Za-z0-9_]+", path):
            return f"https://{host}{path}/"
        raise UserError("올바른 TikTok 공유 링크를 입력해 주세요.")
    if host in {"x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"}:
        match = re.fullmatch(r"/(?:[A-Za-z0-9_]+|i/web)/status/([0-9]+)(/video/[1-9][0-9]*)?", path)
        if match:
            return f"https://x.com/i/web/status/{match[1]}{match[2] or ''}"
        raise UserError("영상이 포함된 X 게시물 링크를 입력해 주세요.")
    raise UserError("YouTube, Instagram, TikTok, X의 영상 링크만 지원합니다.")


def media_platform(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if host in YOUTUBE_HOSTS or host == "youtu.be":
        return "YouTube"
    if host.endswith("instagram.com"):
        return "Instagram"
    if host.endswith("tiktok.com"):
        return "TikTok"
    return "X"


def parse_download_options(body: dict[str, object]) -> DownloadOptions:
    mode = str(body.get("mode") or "")
    quality = str(body.get("quality") or "1080")
    audio_format = str(body.get("audioFormat") or "mp3")
    media_index = body.get("mediaIndex")
    media_id = body.get("mediaId", "")
    if mode not in {"video", "audio", "image"}:
        raise UserError("영상, 오디오 또는 이미지 출력 형식을 선택해 주세요.")
    if quality not in {"720", "1080", "best"}:
        raise UserError("지원하지 않는 영상 화질입니다.")
    if audio_format not in {"mp3", "m4a"}:
        raise UserError("지원하지 않는 오디오 형식입니다.")
    if media_index is not None and (type(media_index) is not int or not 1 <= media_index <= 50):
        raise UserError("저장할 항목을 올바르게 선택해 주세요.")
    if not isinstance(media_id, str) or len(media_id) > 200:
        raise UserError("선택한 영상 정보가 올바르지 않습니다.")
    return DownloadOptions(mode=mode, quality=quality, audio_format=audio_format, media_index=media_index, media_id=media_id)


def default_download_dir() -> Path:
    home = Path.home()
    downloads = home / "Downloads"
    return downloads if downloads.is_dir() else home


def validate_output_dir(value: object, *, require_writable: bool = True) -> Path:
    raw = str(value or "").strip().strip('"')
    if not raw:
        raise UserError("저장 폴더를 입력해 주세요.")
    path = Path(os.path.expandvars(raw)).expanduser()
    if not path.is_absolute():
        raise UserError("저장 폴더는 전체 경로로 입력해 주세요.")
    try:
        path = path.resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise UserError("저장 폴더를 찾을 수 없습니다.") from error
    if not path.is_dir():
        raise UserError("저장 위치는 폴더여야 합니다.")
    if require_writable and not os.access(path, os.W_OK):
        raise UserError("이 폴더에 파일을 저장할 권한이 없습니다.")
    return path


def build_worker_config(
    *, url: str, options: DownloadOptions, output_dir: Path, temp_dir: Path
) -> dict[str, str]:
    return {
        "url": normalize_media_url(url),
        "mode": options.mode,
        "quality": options.quality,
        "audio_format": options.audio_format,
        "label": options.label,
        "output_dir": str(output_dir),
        "temp_dir": str(temp_dir),
        "media_index": str(options.media_index or ""),
        "media_id": options.media_id,
    }


def friendly_error(message: object) -> str:
    text = str(message or "").strip()
    lowered = text.lower()
    rules = (
        (("winerror 10013",), "네트워크 연결이 Windows 보안 설정에 의해 차단되었습니다. 방화벽 또는 보안 프로그램에서 Python과 yt-dlp의 인터넷 연결을 허용해 주세요. (WinError 10013)"),
        (("ffmpeg", "not found"), "FFmpeg를 찾을 수 없습니다. FFmpeg 설치와 PATH 설정을 확인해 주세요."),
        (("private video",), "비공개 영상은 다운로드할 수 없습니다."),
        (("members-only",), "멤버십 전용 영상은 지원하지 않습니다."),
        (("sign in",), "로그인이 필요한 영상은 지원하지 않습니다."),
        (("login",), "플랫폼이 로그인을 요구하여 이 영상을 받을 수 없습니다. 로그인 없이 볼 수 있는 공개 영상 링크를 사용해 주세요."),
        (("log in",), "플랫폼이 로그인을 요구하여 이 영상을 받을 수 없습니다. 로그인 없이 볼 수 있는 공개 영상 링크를 사용해 주세요."),
        (("cookies",), "플랫폼이 쿠키 또는 추가 인증을 요구합니다. 현재는 로그인 없이 접근 가능한 공개 영상만 지원합니다."),
        (("ip address", "blocked"), "플랫폼이 현재 접속 IP를 차단하여 영상을 받을 수 없습니다. 잠시 후 다시 시도해 주세요."),
        (("429",), "플랫폼의 요청 제한에 걸렸습니다. 잠시 후 다시 시도해 주세요. (HTTP 429)"),
        (("403",), "플랫폼이 요청을 거부했습니다. 링크를 브라우저에서 확인하고 잠시 후 다시 시도해 주세요. (HTTP 403)"),
        (("age-restricted",), "연령 확인이 필요한 영상은 지원하지 않습니다."),
        (("video unavailable",), "삭제되었거나 사용할 수 없는 영상입니다."),
        (("this live event",), "라이브 또는 예약 방송은 지원하지 않습니다."),
        (("unsupported url",), "지원하지 않는 영상 링크입니다."),
        (("no video formats",), "선택한 형식으로 받을 수 있는 영상 스트림이 없습니다."),
        (("no video",), "이 게시물에서 저장 가능한 영상을 찾지 못했습니다. Instagram 사진은 이미지 형식을 선택해 주세요."),
        (("requested format is not available",), "선택한 화질 또는 형식을 이 영상에서 사용할 수 없습니다."),
    )
    for needles, friendly in rules:
        if all(needle in lowered for needle in needles):
            return friendly
    if not text:
        return "다운로드를 처리하지 못했습니다. 잠시 후 다시 시도해 주세요."
    clean = re.sub(r"(?i)^error:\s*", "", text)
    clean = re.sub(r"https?://\S+", "영상 링크", clean)
    return clean[:400]


def may_be_outdated(error: object) -> bool:
    """Tell whether a newer yt-dlp could fix this failure. The post itself is the cause of others."""
    if isinstance(error, UserError):
        return False
    lowered = str(error or "").lower()
    return not any(cause in lowered for cause in (
        "private video", "members-only", "age-restricted", "this live event", "unsupported url",
        "winerror 10013", "getaddrinfo", "failed to resolve", "no space left",
    )) and not ("ffmpeg" in lowered and "not found" in lowered)


def is_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except (ValueError, OSError, RuntimeError):
        return False
