"use strict";

const $ = (selector) => document.querySelector(selector);
const url = $("#video-url");
const inspect = $("#inspect-button");
const download = $("#download-button");
const picker = $("#media-select");
const active = new Set(["queued", "downloading", "postprocessing", "updating"]);
let defaults;
let items = [];
let media;
let limited;
let inspecting;
let saving = false;
let jobs = [];
let pollTimer;
let revision = 0;
let currentNotice = "";
let currentEngine;
const languageMenu = $("#language");
const languageKey = "mediadrop.language";

function setLanguage(language) {
  applyLanguage(language);
  languageMenu.value = document.documentElement.lang;
  setTheme(document.documentElement.classList.contains("dark"));
  if (media) renderMediaText();
  notice(currentNotice, currentEngine);
  showEngineVersion();
  update();
  renderJobs();
}

languageMenu.onchange = () => {
  setLanguage(languageMenu.value);
  try {
    localStorage.setItem(languageKey, languageMenu.value);
  } catch {
    // Language switching also works when browser storage is disabled.
  }
};

function setTheme(dark) {
  document.documentElement.classList.toggle("dark", dark);
  $("#theme").setAttribute("aria-label", t(dark ? "light" : "dark"));
}

setTheme(matchMedia("(prefers-color-scheme: dark)").matches);
$("#theme").onclick = () => setTheme(!document.documentElement.classList.contains("dark"));
$("#help").onclick = () => {
  $("#guide").showModal();
  loadDefaults();  // An update may have finished since the page was opened.
};

async function api(path, body, method = body ? "POST" : "GET", signal) {
  let response;
  try {
    response = await fetch("/api/" + path, {
      method, signal,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: JSON.stringify(body),
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new Error("offline");
  }
  const result = await response.json();
  if (!response.ok) throw Object.assign(new Error(result.error || "requestFailed"), { engine: result.engine });
  return result;
}

function withEngine(message, engine) {
  const hint = engine && t(engine.checked ? "engineLatest" : "engineUnchecked", engine.version);
  return [errorText(message), hint].filter(Boolean).join("\n");
}

function notice(message = "", engine) {
  currentNotice = message;
  currentEngine = engine;
  $("#notice span").textContent = withEngine(message, engine);
  $("#notice").hidden = !message;
}
$("#notice button").onclick = () => notice();

function duration(seconds) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor(seconds / 60) % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return (hours ? hours + ":" + pad(minutes) : minutes) + ":" + pad(seconds % 60);
}

function mode() {
  return media?.type === "image" ? "image" : $('input[name="mode"]:checked').value;
}

function update() {
  const image = mode() === "image";
  $(".settings").classList.toggle("image", image);
  $(".tabs").hidden = image;
  $("#image-format").hidden = !image;
  $("#video-quality-field").hidden = mode() !== "video";
  $("#audio-format-field").hidden = mode() !== "audio";
  $("#ffmpeg-state").hidden = !defaults || defaults.ffmpegAvailable || image;
  $("#quality-state").hidden = !limited || mode() !== "video";
  $("#quality-state").textContent = limited ? t(limited === "runtime" ? "limitedRuntime" : "limitedFormats") : "";
  $("#paste").hidden = !!url.value;
  $("#reset").hidden = !url.value;
  inspect.disabled = !!inspecting;
  $("#inspect-button span").textContent = t(inspecting ? "analyzing" : "inspect");
  $("#download-button span").textContent = t(saving ? "adding" : "download");
  download.disabled = !media || !defaults || (!image && !defaults.ffmpegAvailable) || saving;
}

function clearMedia() {
  inspecting?.abort();
  inspecting = null;
  items = [];
  media = null;
  limited = null;
  $("#video-card").hidden = true;
  $("#thumbnail").removeAttribute("src");
  picker.replaceChildren();
  notice();
  update();
}

function select(item) {
  media = item;
  const photo = item.type === "image";
  const thumbnail = $("#thumbnail");
  thumbnail.hidden = !item.thumbnail;
  if (item.thumbnail) thumbnail.src = item.thumbnail;
  else thumbnail.removeAttribute("src");
  $("#video-card").classList.toggle("photo", photo);
  renderMediaText();
  $("#video-card").hidden = false;
  update();
}

// Translate generated placeholders only. Keep source titles and file names intact.
function mediaTitle(title = "") {
  if (title === "제목 없음") return t("untitled");
  return title.replace(/^(\S+) · 이미지 (\d+)$/, (_, author, index) => author + " · " + t("image") + " " + index);
}

function renderMediaText() {
  const selected = items.indexOf(media);
  picker.replaceChildren(...items.map(item => {
    const type = t(item.type === "image" ? "image" : "video");
    return new Option(type + " " + item.mediaIndex + " · " + mediaTitle(item.title), item.mediaIndex);
  }));
  picker.selectedIndex = selected;
  picker.hidden = items.length < 2;
  $("#duration").textContent = media.type === "image"
    ? (media.width && media.height ? media.width + " × " + media.height : t("image"))
    : media.duration ? duration(media.duration) : t("video");
  $("#video-title").textContent = mediaTitle(media.title);
  const channel = media.channel === "작성자 정보 없음" ? t("unknownCreator") : media.channel;
  $("#video-channel").textContent = [media.platform, channel].filter(Boolean).join(" · ");
}

$("#thumbnail").onerror = () => { $("#thumbnail").hidden = true; };
picker.onchange = () => select(items[picker.selectedIndex]);
url.oninput = clearMedia;
$(".tabs").onchange = update;
$("#reset").onclick = () => {
  url.value = "";
  clearMedia();
  url.focus();
};
$("#paste").onclick = async () => {
  try {
    url.value = (await navigator.clipboard.readText()).trim();
    clearMedia();
  } catch {
    notice("pasteManually");
  }
  url.focus();
};

$("#inspect-form").onsubmit = async (event) => {
  event.preventDefault();
  clearMedia();
  const controller = new AbortController();
  inspecting = controller;
  update();
  try {
    const { video } = await api("inspect", { url: url.value }, "POST", controller.signal);
    if (controller.signal.aborted) return;
    items = video.items || [video];
    limited = video.limited;
    select(items[0]);
  } catch (error) {
    if (!controller.signal.aborted) notice(error.message, error.engine);
  } finally {
    if (controller === inspecting) inspecting = null;
    update();
  }
};

download.onclick = async () => {
  if (download.disabled) return;
  const selected = media;
  saving = true;
  notice();
  update();
  try {
    const job = await api("jobs", {
      url: selected.webpageUrl || url.value, sourceTitle: selected.title,
      mediaIndex: selected.mediaIndex, mediaId: selected.id,
      mode: mode(), quality: $("#video-quality").value, audioFormat: $("#audio-format").value,
      outputDir: $("#output-dir").value.trim() || defaults.outputDir,
    });
    if (selected === media && items.length === 1) $("#reset").click();
    mergeJob(job);
  } catch (error) {
    notice(error.message);
  } finally {
    saving = false;
    update();
  }
};

function format(label) {
  if (label === "image-original") return t("original");
  if (label === "video-best") return "MP4 · " + t("best");
  if (label.startsWith("video-")) return "MP4 · " + label.slice(6);
  return label.slice(6).toUpperCase();
}

function statusText(job) {
  if (job.status === "queued" && job.queuePosition) return t("queuedAt", job.queuePosition);
  if (job.status === "downloading" && job.percent != null) return Math.round(job.percent) + "%";
  if (job.status === "complete" && job.alreadyExisted) return t("existing");
  return t(job.status);
}

function node(tag, content, className = "") {
  const element = document.createElement(tag);
  element.className = className;
  element.textContent = content;
  return element;
}

function jobRow(job) {
  const row = node("article", "", "job");
  const info = node("div", "", "info");
  const meta = node("p", "");
  const details = [job.platform, format(job.formatLabel)];
  if (job.status === "downloading") {
    if (job.speed) details.push((job.speed / 1048576).toFixed(1) + " MB/s");
    if (job.eta != null) details.push(t("remaining", duration(job.eta)));
  }
  meta.append(node("span", statusText(job), job.status === "failed" ? "error" : "status"),
              " · " + details.filter(Boolean).join(" · "));
  info.append(node("h3", job.outputName || mediaTitle(job.sourceTitle)), meta);
  if (job.status === "downloading") {
    const progress = document.createElement("progress");
    progress.max = 100;
    if (job.percent != null) progress.value = job.percent;
    progress.setAttribute("aria-label", t("progress"));
    info.append(progress);
  }
  if (job.error) info.append(node("p", withEngine(job.error, job.engine), "error"));
  row.append(info);
  if (job.status !== "cancelled") {
    const button = node("button", t(active.has(job.status) ? "cancel" : job.status === "failed" ? "retry" : "openFolder"));
    button.dataset.id = job.id;
    button.onclick = async () => {
      button.disabled = true;
      try {
        if (job.status === "complete") await api("open-folder", { outputDir: job.outputDir });
        else if (job.status === "failed") mergeJob(await api("jobs/" + job.id + "/retry", {}));
        else mergeJob(await api("jobs/" + job.id, undefined, "DELETE"));
      } catch (error) {
        notice(error.message);
      } finally {
        button.disabled = false;
      }
    };
    row.append(button);
  }
  return row;
}

function renderJobs() {
  const focusId = document.activeElement?.dataset.id;
  $("#empty").hidden = !!jobs.length;
  $("#jobs-summary").textContent = jobs.length ? t("count", jobs.length) : "";
  $("#job-list").replaceChildren(...jobs.map(jobRow));
  if (focusId) {
    [...$("#job-list").querySelectorAll("button")].find(button => button.dataset.id === focusId)?.focus({ preventScroll: true });
  }
  clearTimeout(pollTimer);
  if (jobs.some(job => active.has(job.status))) pollTimer = setTimeout(refreshJobs, 800);
}

function mergeJob(job) {
  revision++;
  jobs = [job, ...jobs.filter(existing => existing.id !== job.id)];
  renderJobs();
  refreshJobs();
}

async function refreshJobs() {
  const current = ++revision;
  try {
    const result = await api("jobs");
    if (current !== revision) return;
    jobs = result.jobs;
    renderJobs();
  } catch (error) {
    if (current !== revision) return;
    notice(error.message);
    clearTimeout(pollTimer);
    pollTimer = setTimeout(refreshJobs, 3000);
  }
}

function showEngineVersion() {
  $("#engine-version").textContent = defaults ? t("engineVersion", defaults.engineVersion) : "";
}

async function loadDefaults() {
  try {
    defaults = await api("defaults");
    showEngineVersion();
    update();
  } catch (error) {
    notice(error.message);
  }
}

let initialLanguage = "en";
try {
  initialLanguage = localStorage.getItem(languageKey) || "en";
} catch {
  // Use the default when storage is unavailable.
}
setLanguage(initialLanguage);
loadDefaults();
refreshJobs();

// This connection lasts as long as the tab. Closing the tab breaks it, and MediaDrop stops.
let offlineTimer;
const alive = new EventSource("/api/alive");
alive.onopen = () => {
  clearTimeout(offlineTimer);
  offlineTimer = null;
  if (currentNotice !== "offline") return;
  notice();
  loadDefaults();
  refreshJobs();
};
alive.onerror = () => {
  offlineTimer ??= setTimeout(() => notice("offline"), 4000);
};
