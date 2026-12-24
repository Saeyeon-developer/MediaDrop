"use strict";

const messages = {
  language: { en: "Language", ko: "언어" },
  tools: { en: "Tools", ko: "도구" },
  help: { en: "Help", ko: "사용법" },
  dark: { en: "Switch to dark mode", ko: "어두운 테마" },
  light: { en: "Switch to light mode", ko: "밝은 테마" },
  newDownload: { en: "New download", ko: "새 다운로드" },
  platforms: { en: "Supported platforms", ko: "지원 플랫폼" },
  link: { en: "Video or post link", ko: "영상 또는 게시물 링크" },
  pasteHint: { en: "Paste a video or post link", ko: "영상 또는 게시물 링크를 붙여넣으세요" },
  pasteClipboard: { en: "Paste from clipboard", ko: "클립보드에서 붙여넣기" },
  paste: { en: "Paste", ko: "붙여넣기" },
  clear: { en: "Clear link", ko: "링크 지우기" },
  inspect: { en: "Analyze link", ko: "링크 분석" },
  dismiss: { en: "Dismiss notification", ko: "알림 닫기" },
  chooseItem: { en: "Item to download", ko: "저장할 항목" },
  format: { en: "Format", ko: "저장 형식" },
  video: { en: "Video", ko: "영상" },
  audio: { en: "Audio", ko: "오디오" },
  image: { en: "Image", ko: "이미지" },
  original: { en: "Original image", ko: "원본 이미지" },
  quality: { en: "Quality", ko: "화질" },
  best: { en: "Best", ko: "최고 화질" },
  fileType: { en: "File type", ko: "파일 형식" },
  folder: { en: "Save to", ko: "저장 폴더" },
  defaultFolder: { en: "Default downloads folder", ko: "기본 다운로드 폴더" },
  ffmpeg: { en: "Install FFmpeg to download video or audio.", ko: "영상·오디오는 FFmpeg를 설치한 후 저장할 수 있습니다." },
  limitedRuntime: { en: "Some YouTube qualities may be missing. Install Node.js 22 or later, or Deno, then start MediaDrop again.", ko: "YouTube 일부 화질이 빠질 수 있습니다. Node.js 22 이상 또는 Deno를 설치한 뒤 MediaDrop을 다시 켜 주세요." },
  limitedFormats: { en: "YouTube did not offer every quality of this video. It may be saved in a lower quality than you choose.", ko: "YouTube가 이 영상의 일부 화질을 주지 않았습니다. 선택한 것보다 낮은 화질로 저장될 수 있습니다." },
  engineLatest: { en: "yt-dlp is up to date ({value}). If the site changed recently, a fix usually comes with a later update.", ko: "yt-dlp는 최신 버전입니다({value}). 사이트가 최근에 바뀌었다면 이후 업데이트에서 해결될 수 있습니다." },
  engineUnchecked: { en: "Could not check for a yt-dlp update. Check your internet connection.", ko: "yt-dlp 업데이트를 확인하지 못했습니다. 인터넷 연결을 확인해 주세요." },
  download: { en: "Download", ko: "다운로드" },
  downloads: { en: "Downloads", ko: "다운로드 목록" },
  empty: { en: "No downloads yet", ko: "아직 다운로드한 파일이 없습니다" },
  close: { en: "Close", ko: "닫기" },
  guideLinks: { en: "Paste a public link from YouTube, Instagram, TikTok, or X and select Analyze link. Instagram photos keep their original format.", ko: "YouTube, Instagram, TikTok, X의 공개 게시물 링크를 분석하세요. Instagram 사진은 원본 형식으로 저장됩니다." },
  guideFolder: { en: "Leave the destination blank to use your Downloads folder, or enter the full path to an existing folder.", ko: "저장 폴더를 비워 두면 기본 다운로드 폴더를 사용합니다. 다른 위치에 저장하려면 기존 폴더의 전체 경로를 입력하세요." },
  guideAccess: { en: "Only download content you own or have permission to save. Posts that require sign-in and live streams are unsupported.", ko: "직접 소유하거나 저장 허가를 받은 콘텐츠에만 사용하세요. 로그인 전용 게시물과 라이브는 지원하지 않습니다." },
  guideUpdate: { en: "MediaDrop updates its download engine, yt-dlp, when it starts and when a download fails. To stop MediaDrop, close this tab. Downloads in progress finish first.", ko: "다운로드 엔진인 yt-dlp는 MediaDrop을 켤 때와 다운로드가 실패했을 때 자동으로 업데이트됩니다. 이 탭을 닫으면 진행 중인 다운로드를 마친 뒤 MediaDrop이 꺼집니다." },
  engineVersion: { en: "yt-dlp version: {value}", ko: "yt-dlp 버전: {value}" },
  analyzing: { en: "Analyzing…", ko: "분석 중" },
  adding: { en: "Adding…", ko: "추가 중…" },
  pasteManually: { en: "Paste the link directly into the link field.", ko: "링크 입력란에 직접 붙여넣어 주세요." },
  requestFailed: { en: "Could not process the request.", ko: "요청을 처리하지 못했습니다." },
  offline: { en: "MediaDrop has stopped. Start it again to continue.", ko: "MediaDrop이 꺼졌습니다. 계속하려면 다시 실행해 주세요." },
  untitled: { en: "Untitled", ko: "제목 없음" },
  unknownCreator: { en: "Unknown creator", ko: "작성자 정보 없음" },
  queuedAt: { en: "Queued #{value}", ko: "대기 {value}번" },
  queued: { en: "Queued", ko: "대기 중" },
  downloading: { en: "Downloading", ko: "다운로드 중" },
  updating: { en: "Updating yt-dlp", ko: "yt-dlp 업데이트 중" },
  postprocessing: { en: "Converting", ko: "변환 중" },
  existing: { en: "Already saved", ko: "기존 파일" },
  complete: { en: "Complete", ko: "완료" },
  failed: { en: "Failed", ko: "실패" },
  cancelled: { en: "Cancelled", ko: "취소됨" },
  remaining: { en: "{value} left", ko: "{value} 남음" },
  progress: { en: "Download progress", ko: "다운로드 진행률" },
  cancel: { en: "Cancel", ko: "취소" },
  retry: { en: "Retry", ko: "다시 시도" },
  openFolder: { en: "Open folder", ko: "폴더 열기" },
  count: { en: "{value}", ko: "{value}개" },
};

// The worker and API use Korean messages. Translate only known errors, leaving
// third-party details intact and keeping the CLI protocol independent of the UI.
const englishErrors = {
  "올바른 YouTube 영상 링크를 입력해 주세요.": "Enter a valid YouTube video link.",
  "YouTube 링크를 입력해 주세요.": "Enter a YouTube link.",
  "링크가 너무 깁니다.": "This link is too long.",
  "http 또는 https 형식의 YouTube 링크만 사용할 수 있습니다.": "Use an HTTP or HTTPS YouTube link.",
  "올바른 YouTube 링크를 입력해 주세요.": "Enter a valid YouTube link.",
  "일반 YouTube 링크만 사용할 수 있습니다.": "Use a standard YouTube link.",
  "YouTube 영상 또는 Shorts 링크만 사용할 수 있습니다.": "Use a YouTube video or Shorts link.",
  "재생목록은 지원하지 않습니다. 영상 한 편의 링크를 입력해 주세요.": "Playlists are unsupported. Paste a link to a single video.",
  "일반 영상 또는 Shorts 한 편의 링크를 입력해 주세요.": "Paste a link to a single video or Short.",
  "YouTube, Instagram, TikTok 또는 X 영상 링크를 입력해 주세요.": "Enter a YouTube, Instagram, TikTok, or X link.",
  "올바른 영상 링크를 입력해 주세요.": "Enter a valid video link.",
  "일반 http 또는 https 영상 링크만 사용할 수 있습니다.": "Use a standard HTTP or HTTPS link.",
  "Instagram 게시물 또는 Reels 영상 링크를 입력해 주세요.": "Enter an Instagram post or Reel link.",
  "TikTok 영상 또는 공유 링크를 입력해 주세요. 사진·프로필·라이브는 지원하지 않습니다.": "Enter a TikTok video or share link. Photos, profiles, and live streams are unsupported.",
  "올바른 TikTok 공유 링크를 입력해 주세요.": "Enter a valid TikTok share link.",
  "영상이 포함된 X 게시물 링크를 입력해 주세요.": "Enter a link to an X post with a video.",
  "YouTube, Instagram, TikTok, X의 영상 링크만 지원합니다.": "Only YouTube, Instagram, TikTok, and X links are supported.",
  "영상, 오디오 또는 이미지 출력 형식을 선택해 주세요.": "Choose video, audio, or image output.",
  "지원하지 않는 영상 화질입니다.": "This video quality is unsupported.",
  "지원하지 않는 오디오 형식입니다.": "This audio format is unsupported.",
  "저장할 항목을 올바르게 선택해 주세요.": "Choose a valid item to save.",
  "선택한 영상 정보가 올바르지 않습니다.": "The selected video details are invalid.",
  "저장 폴더를 입력해 주세요.": "Enter a destination folder.",
  "저장 폴더는 전체 경로로 입력해 주세요.": "Enter the full path to the destination folder.",
  "저장 폴더를 찾을 수 없습니다.": "The destination folder could not be found.",
  "저장 위치는 폴더여야 합니다.": "The destination must be a folder.",
  "이 폴더에 파일을 저장할 권한이 없습니다.": "You do not have permission to save files in this folder.",
  "네트워크 연결이 Windows 보안 설정에 의해 차단되었습니다. 방화벽 또는 보안 프로그램에서 Python과 yt-dlp의 인터넷 연결을 허용해 주세요. (WinError 10013)": "Windows blocked the network connection. Check firewall access for Python and yt-dlp. (WinError 10013)",
  "FFmpeg를 찾을 수 없습니다. FFmpeg 설치와 PATH 설정을 확인해 주세요.": "FFmpeg was not found. Check the installation and your PATH.",
  "비공개 영상은 다운로드할 수 없습니다.": "Private videos cannot be downloaded.",
  "멤버십 전용 영상은 지원하지 않습니다.": "Members-only videos are unsupported.",
  "로그인이 필요한 영상은 지원하지 않습니다.": "Videos that require sign-in are unsupported.",
  "플랫폼이 로그인을 요구하여 이 영상을 받을 수 없습니다. 로그인 없이 볼 수 있는 공개 영상 링크를 사용해 주세요.": "This video requires sign-in. Try a public video that opens without signing in.",
  "플랫폼이 쿠키 또는 추가 인증을 요구합니다. 현재는 로그인 없이 접근 가능한 공개 영상만 지원합니다.": "This site requires cookies or additional verification. Only public videos available without sign-in are supported.",
  "플랫폼이 현재 접속 IP를 차단하여 영상을 받을 수 없습니다. 잠시 후 다시 시도해 주세요.": "The site blocked this IP address. Try again later.",
  "플랫폼의 요청 제한에 걸렸습니다. 잠시 후 다시 시도해 주세요. (HTTP 429)": "The site is limiting requests. Try again later. (HTTP 429)",
  "플랫폼이 요청을 거부했습니다. 링크를 브라우저에서 확인하고 잠시 후 다시 시도해 주세요. (HTTP 403)": "The site denied the request. Check the link in your browser and try again later. (HTTP 403)",
  "연령 확인이 필요한 영상은 지원하지 않습니다.": "Videos that require age verification are unsupported.",
  "삭제되었거나 사용할 수 없는 영상입니다.": "This video was removed or is unavailable.",
  "라이브 또는 예약 방송은 지원하지 않습니다.": "Live and scheduled streams are unsupported.",
  "지원하지 않는 영상 링크입니다.": "This video link is unsupported.",
  "선택한 형식으로 받을 수 있는 영상 스트림이 없습니다.": "No video stream is available in the selected format.",
  "이 게시물에서 저장 가능한 영상을 찾지 못했습니다. Instagram 사진은 이미지 형식을 선택해 주세요.": "No downloadable video was found. For Instagram photos, choose an image.",
  "선택한 화질 또는 형식을 이 영상에서 사용할 수 없습니다.": "This quality or format is unavailable for the video.",
  "다운로드를 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.": "The download failed. Try again later.",
  "영상 링크": "video link",
  "영상 정보 확인 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요.": "Link analysis timed out. Try again later.",
  "다운로드 엔진을 실행하지 못했습니다.": "Could not start the download engine.",
  "다운로드 서버가 종료 중입니다.": "The download server is shutting down.",
  "같은 영상과 형식의 다운로드가 이미 대기 중입니다.": "This video is already queued in the same format.",
  "안전한 임시 폴더를 만들지 못했습니다.": "Could not create a safe temporary folder.",
  "실패한 다운로드 작업만 다시 요청할 수 있습니다.": "Only failed downloads can be retried.",
  "이 작업의 다운로드 옵션을 확인할 수 없습니다.": "The download settings for this job are unavailable.",
  "다운로드 작업을 찾을 수 없습니다.": "Download job not found.",
  "다운로드 상태를 확인하지 못했습니다.": "Could not check the download status.",
  "다운로드 엔진이 예기치 않게 종료되었습니다.": "The download engine stopped unexpectedly.",
  "완료된 파일을 확인하지 못했습니다.": "Could not verify the completed file.",
  "완료 파일 경로를 안전하게 확인하지 못했습니다.": "Could not verify the destination file path.",
  "허용되지 않은 요청입니다.": "This request is not allowed.",
  "요청 경로를 찾을 수 없습니다.": "The requested endpoint was not found.",
  "FFmpeg를 찾을 수 없습니다. 설치와 PATH 설정을 확인해 주세요.": "FFmpeg was not found. Check the installation and your PATH.",
  "이미지 저장은 Instagram 게시물에서만 지원합니다.": "Only Instagram posts support image downloads.",
  "요청 형식이 올바르지 않습니다.": "Invalid request format.",
  "폴더를 열지 못했습니다.": "Could not open the folder.",
  "JSON 요청만 사용할 수 있습니다.": "Only JSON requests are supported.",
  "요청 크기가 올바르지 않습니다.": "Invalid request size.",
  "페이지를 찾을 수 없습니다.": "Page not found.",
  "yt-dlp가 설치되지 않았습니다. start.cmd로 실행해 주세요.": "yt-dlp is missing. Run MediaDrop with start.cmd.",
  "영상 정보를 가져오지 못했습니다.": "Could not retrieve the video details.",
  "로그인 또는 별도 권한이 필요한 영상은 지원하지 않습니다.": "Videos that require sign-in or special access are unsupported.",
  "DRM으로 보호된 영상은 지원하지 않습니다.": "DRM-protected videos are unsupported.",
  "이 게시물에서 저장 가능한 영상이나 이미지를 찾지 못했습니다.": "No downloadable video or image was found in this post.",
  "게시물에 영상이 여러 개 있습니다. 링크를 분석한 뒤 저장할 영상을 선택해 주세요.": "This post contains multiple videos. Analyze the link and choose a video to save.",
  "선택한 영상이 변경되었거나 없어졌습니다. 링크를 다시 분석해 주세요.": "The selected video changed or is no longer available. Analyze the link again.",
  "다운로드한 파일을 확인하지 못했습니다.": "Could not verify the downloaded file.",
  "같은 이름의 파일을 사용할 수 없습니다. 저장 위치를 확인해 주세요.": "A file with this name cannot be used. Check the destination folder.",
  "완료된 파일을 찾을 수 없습니다.": "Could not find the completed file.",
  "완료 파일이 여러 개입니다. 저장할 영상 하나를 선택해 주세요.": "Multiple files were found. Select one video to save.",
  "안전하지 않은 임시 저장 경로입니다.": "Unsafe temporary folder path.",
  "다운로드 결과를 확인하지 못했습니다.": "Could not verify the download result.",
  "서버가 올바른 이미지 파일을 보내지 않았습니다. 링크를 다시 분석해 주세요.": "The server returned an invalid image. Analyze the link again.",
  "링크를 분석한 뒤 저장할 이미지를 선택해 주세요.": "Analyze the link and choose an image to save.",
  "선택한 이미지가 변경되었거나 없어졌습니다. 링크를 다시 분석해 주세요.": "The selected image changed or is no longer available. Analyze the link again.",
  "이미지 주소를 안전하게 확인하지 못했습니다.": "Could not verify the image URL.",
  "이미지를 끝까지 받지 못했습니다. 다시 다운로드해 주세요.": "The image download was incomplete. Try again."
};

function t(key, value = "") {
  return messages[key][document.documentElement.lang].replace("{value}", () => value);
}

function errorText(message) {
  if (!message) return "";
  if (["offline", "pasteManually", "requestFailed"].includes(message)) return t(message);
  if (document.documentElement.lang === "ko") return message;
  return Object.hasOwn(englishErrors, message)
    ? englishErrors[message]
    : message.replaceAll("영상 링크", "video link");
}

function applyLanguage(language) {
  document.documentElement.lang = language === "ko" ? "ko" : "en";
  for (const element of document.querySelectorAll("[data-i18n]")) {
    element.textContent = t(element.dataset.i18n);
  }
  for (const attribute of ["aria-label", "placeholder", "title"]) {
    const key = "data-i18n-" + attribute;
    for (const element of document.querySelectorAll("[" + key + "]")) {
      element.setAttribute(attribute, t(element.getAttribute(key)));
    }
  }
}
