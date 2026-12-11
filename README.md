# MediaDrop

공개 영상과 Instagram 사진을 컴퓨터에 저장하는 로컬 도구입니다. 브라우저에서 미리 보고 저장하거나, AI 에이전트가 명령 한 번으로 프로젝트에 파일을 추가할 수 있습니다.

## 시작하기

[uv](https://docs.astral.sh/uv/)를 설치하세요. 영상·오디오에는 [FFmpeg](https://ffmpeg.org/download.html)도 필요합니다. Python 3.11 이상과 yt-dlp는 uv가 준비합니다.

Windows에서는 `start.cmd`를 더블클릭하세요. 다른 환경에서는 프로젝트 루트에서 다음 명령을 실행하세요.

```sh
uv run --frozen python server.py
```

브라우저에서 링크를 분석하고 저장할 항목과 형식을 선택하세요. 폴더를 비워 두면 기본 다운로드 폴더를 사용합니다. 직접 입력할 때는 기존 폴더의 전체 경로를 사용하세요. 최대 두 작업이 동시에 실행되며 나머지는 순서대로 대기합니다. 터미널에서 Ctrl+C로 종료합니다.

## AI 에이전트로 저장하기

스킬을 지원하는 에이전트에서는 저장소 전체를 `mediadrop` 폴더로 설치하세요. 예를 들어 Codex에서는 `~/.agents/skills/mediadrop/SKILL.md` 옆에 `cli.py`와 나머지 프로젝트 파일이 있어야 합니다. 다른 에이전트에는 [실행 지침](SKILL.md)과 도구 경로를 알려주세요.

> 이 영상은 내가 촬영했어. 링크의 영상을 현재 프로젝트의 기존 영상 폴더에 최고 화질로 저장하고 상대 경로를 알려줘.

에이전트는 지정한 폴더와 기존 프로젝트 구조를 우선합니다. 따로 지정하지 않으면 CLI가 파일 종류에 따라 아래 경로를 만듭니다. 다운로드가 끝나면 해당 폴더에 바로 저장하므로 파일을 다시 옮길 필요가 없습니다.

| 콘텐츠 | 기본 경로 | 형식 |
| --- | --- | --- |
| YouTube 일반 영상·Shorts, Instagram 게시물·Reels, TikTok, X·Twitter | `assets/videos/` | MP4, 최대 1080p 기본 |
| Instagram 게시물 사진 | `assets/images/` | 최고 해상도의 JPG, PNG, WebP 원본 |
| 영상에서 추출한 오디오 | `assets/audio/` | MP3 192kbps 또는 M4A |

## CLI

웹 서버 없이 사용합니다. 아래 예시의 `URL`과 `../my-project`를 실제 링크와 기존 프로젝트 경로로 바꾸세요. 본인 소유, 공개 라이선스 등으로 저장 권한이 확인된 경우에만 `--confirm-rights`를 사용하세요.

```sh
uv run --frozen python cli.py inspect "URL"
uv run --frozen python cli.py download "URL" --project "../my-project" --confirm-rights
uv run --frozen python cli.py download "URL" --project "../my-project" --output-dir "public/clips" --format mp4 --quality best --confirm-rights
uv run --frozen python cli.py download "URL" --project "../my-project" --format image --all --confirm-rights
```

- `--project` 생략 시 명령을 호출한 현재 폴더를 사용합니다. `--output-dir`은 프로젝트 안의 상대 경로나 절대 경로입니다.
- `--format`은 `auto`가 기본이며 `mp4`, `mp3`, `m4a`, `image`를 지정할 수 있습니다. `--quality`는 영상에만 적용하며 `720`, `1080`, `best`를 지원합니다.
- 항목이 여러 개면 `selection_required`와 목록을 반환합니다. 원래 게시물의 `mediaIndex`를 `--index 3`처럼 지정하거나 `--all`로 해당 게시물에서 조건에 맞는 모든 항목을 받으세요.
- 표준 출력은 JSON 객체 하나입니다. 종료 코드는 성공 시 0, 처리 실패 시 1, 인수 오류 시 2입니다. 같은 이름의 파일은 덮어쓰지 않습니다. 여러 건 중 실패하면 그 시점에 중단하고 완료한 항목을 `files`에 유지합니다.

성공 응답 예시

```json
{
  "ok": true,
  "files": [{
    "mediaIndex": 1,
    "mediaId": "example",
    "type": "image",
    "path": "/project/assets/images/Instagram-example [image-original].jpg",
    "relativePath": "assets/images/Instagram-example [image-original].jpg",
    "bytes": 125760,
    "alreadyExisted": false
  }]
}
```

## 지원 범위와 개인정보

재생목록, 채널 일괄 저장, 라이브, 스토리, 로그인이나 별도 인증이 필요한 콘텐츠, DRM 콘텐츠는 지원하지 않습니다. 공개 게시물도 플랫폼의 요청 제한이나 정책 변경으로 실패할 수 있습니다.

웹 서버는 `127.0.0.1`에서만 열립니다. 링크 분석과 다운로드 시 해당 플랫폼에 접속하며 미리보기 이미지는 브라우저에서 불러옵니다. 웹 작업 목록은 서버 종료 시 사라집니다. 저장 경로를 브라우저에 영구 기록하지 않습니다. CLI 결과의 절대 경로와 작업 중 생성되는 `.mediadrop/` 폴더는 공개 로그나 저장소에 포함하지 마세요.

## 유지보수

Windows에서 `update.cmd`를 실행하거나 `uv lock --upgrade-package yt-dlp`로 의존성을 갱신하세요. 테스트는 로컬 예제 파일을 사용합니다. 변환 테스트에는 FFmpeg와 ffprobe가 필요합니다.

```sh
uv run --frozen python -m unittest discover -s tests -v
node --check static/app.js
```
