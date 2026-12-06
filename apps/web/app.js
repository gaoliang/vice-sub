const zh = navigator.language.toLowerCase().startsWith("zh");
const copy = (zh ? {
  brand: "罪城同声", language: "字幕", loading: "正在连接电脑", online: "已连接电脑", offline: "与电脑断开",
  ready: "等待电脑开始收音", permission: "请在电脑上允许麦克风访问", listening: "电脑正在收音",
  preparing: "正在加载识别资源", ended: "录音回放已结束", failed: "收音停止，请查看电脑", recording: "电脑正在回放录音",
  start: "开始电脑收音", stop: "停止电脑收音", playing: "正在播放", checking: "正在重新确认歌曲",
  subtitles: "字幕", lyrics: "歌词", radio: "电台", podcast: "播客", npc: "街头对白", police: "警用电台",
  radioMatched: "已识别电台", unauthorized: "请扫描电脑上的二维码或打开配对链接。",
  resources: "先在电脑 App 中下载并启用所需资源。", busy: "电脑正在处理另一段音频。", notListening: "电脑已停止收音。",
  failure: "暂时无法控制电脑。", connecting: "请确认手机或平板与电脑在同一局域网。",
  fullscreen: "横屏全屏", exitFullscreen: "退出全屏", rotate: "横过设备阅读字幕。",
} : {
  brand: "ViceSub", language: "Captions", loading: "Connecting to desktop", online: "Connected to desktop", offline: "Desktop disconnected",
  ready: "Waiting for desktop audio", permission: "Allow microphone access on your computer", listening: "The desktop is listening",
  preparing: "Loading recognition resources", ended: "Replay finished", failed: "Audio stopped. Check your computer.", recording: "The desktop is replaying audio",
  start: "Start desktop capture", stop: "Stop desktop capture", playing: "Now playing", checking: "Checking song",
  subtitles: "Captions", lyrics: "Lyrics", radio: "Radio", podcast: "Podcast", npc: "Street dialogue", police: "Police radio",
  radioMatched: "Radio matched", unauthorized: "Open the pairing link or scan the QR code shown on your computer.",
  resources: "Download and enable recognition resources in the desktop app.", busy: "The desktop is handling another audio source.", notListening: "The desktop has stopped listening.",
  failure: "Could not control the desktop.", connecting: "Connect this device and your computer to the same local network.",
  fullscreen: "Landscape full screen", exitFullscreen: "Exit full screen", rotate: "Turn your device sideways to read captions.",
});

const find = name => document.getElementById(name);
const controls = {
  connection: find("connection"), status: find("status"), notice: find("notice"),
  listen: find("listen"), lang: find("language"), radio: find("radio"), stage: find("stage"),
  captions: find("captions"), music: find("music"), musicState: find("music-state"),
  song: find("song-title"), artist: find("song-artist"),
  fullscreen: find("fullscreen"),
};
const phases = { idle: "ready", permission: "permission", loading: "preparing", listening: "listening", ended: "ended", failed: "failed" };
const busyPhases = new Set(["permission", "loading", "listening"]);
const channelNames = { radio: copy.radio, podcast: copy.podcast, npc: copy.npc, police: copy.police, police_unified: copy.police };

document.documentElement.lang = zh ? "zh-Hans" : "en";
for (const element of document.querySelectorAll("[data-copy]")) element.textContent = copy[element.dataset.copy];
controls.stage.setAttribute("aria-label", copy.subtitles);
controls.music.setAttribute("aria-label", copy.playing);
controls.listen.textContent = copy.start;
controls.fullscreen.textContent = copy.fullscreen;

const page = document.documentElement;
let immersive = false;
let nativeFullscreen = false;

function setImmersive(enabled) {
  immersive = enabled;
  page.classList.toggle("immersive", enabled);
  controls.fullscreen.textContent = enabled ? copy.exitFullscreen : copy.fullscreen;
}

function fullscreenElement() {
  return document.fullscreenElement || document.webkitFullscreenElement;
}

async function syncFullscreen() {
  const active = fullscreenElement() === page;
  if (nativeFullscreen === active) return;
  nativeFullscreen = active;
  setImmersive(active);
  const orientation = window.screen.orientation;
  try {
    if (active) await orientation?.lock?.("landscape");
    else orientation?.unlock?.();
  } catch {
    // Orientation lock is optional even when fullscreen is supported.
  }
}

document.addEventListener("fullscreenchange", syncFullscreen);
document.addEventListener("webkitfullscreenchange", syncFullscreen);
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && immersive && !fullscreenElement()) setImmersive(false);
});
controls.fullscreen.addEventListener("click", async () => {
  controls.fullscreen.disabled = true;
  try {
    if (immersive) {
      const exit = document.exitFullscreen ?? document.webkitExitFullscreen;
      if (fullscreenElement() === page && exit) await exit.call(document);
      else setImmersive(false);
    } else {
      setImmersive(true);
      const enter = page.requestFullscreen ?? page.webkitRequestFullscreen;
      if (enter) await enter.call(page);
    }
    syncFullscreen();
  } catch {
    // The immersive layout remains available if native fullscreen is denied.
  } finally {
    controls.fullscreen.disabled = false;
  }
});

const fragment = new URLSearchParams(location.hash.slice(1));
const pairing = fragment.get("key");
if (pairing) {
  sessionStorage.setItem("vicesub-key", pairing);
  history.replaceState(null, "", location.pathname);
}
const token = pairing || sessionStorage.getItem("vicesub-key");
controls.lang.value = localStorage.getItem("vicesub-captions") || (zh ? "bilingual" : "english");

let state;
let captionKey = "";
let isSending = false;
let actionError = "";
let connected = false;

function textElement(tag, className, text) {
  const element = document.createElement(tag);
  element.className = className;
  element.textContent = text;
  return element;
}

function renderCaptions(song) {
  const mode = controls.lang.value;
  const rows = [];
  for (const line of state?.captions || []) {
    const chinese = line.translated_text?.trim() || "";
    const original = line.source_text?.trim() || "";
    const primary = mode === "english" ? original : mode === "chinese" ? chinese : chinese || original;
    if (!primary) continue;
    const translation = mode === "bilingual" && chinese && chinese !== original ? original : "";
    const kind = line.source_kind || line.channel;
    const heading = line.channel === "music" && song ? copy.lyrics : [channelNames[kind], line.title].filter(Boolean).join(" · ");
    rows.push({ heading, primary, translation });
  }
  const currentKey = JSON.stringify(rows);
  if (currentKey === captionKey) return;
  captionKey = currentKey;
  controls.captions.replaceChildren(...rows.map(row => {
    const element = textElement("article", "caption", "");
    if (row.heading) element.append(textElement("p", "source", row.heading));
    element.append(textElement("p", "line", row.primary));
    if (row.translation) element.append(textElement("p", "translation", row.translation));
    return element;
  }));
}

function render() {
  controls.connection.textContent = connected ? copy.online : token ? copy.offline : copy.loading;
  controls.connection.classList.toggle("online", connected);
  const song = state?.song;
  controls.music.hidden = !song?.title;
  controls.radio.hidden = !state?.radio;
  if (song?.title) {
    controls.musicState.textContent = song.reacquiring ? copy.checking : copy.playing;
    controls.song.textContent = song.title;
    controls.artist.textContent = song.artist || "";
  }
  const busy = busyPhases.has(state?.phase);
  const desktopCapture = busy && ["mac", "windows"].includes(state?.source);
  const status = busy && state.source === "recording" && state.phase === "listening" ? "recording" : phases[state?.phase];
  controls.status.textContent = status ? copy[status] : "";
  controls.listen.textContent = desktopCapture ? copy.stop : copy.start;
  controls.listen.disabled = !connected || isSending || state.pending || (busy ? !desktopCapture : !state.canListen);
  controls.notice.textContent = actionError || (!token ? copy.unauthorized :
    !connected ? copy.connecting : !state.canListen && !busy ? copy.resources : "");
  renderCaptions(song);
}

async function request(path, method = "GET") {
  const abort = new AbortController();
  const timeout = setTimeout(() => abort.abort(), 4000);
  try {
    const response = await fetch(path, {
      method, headers: { Authorization: "Bearer " + token }, cache: "no-store", signal: abort.signal,
    });
    if (!response.ok) {
      const code = (await response.json()).error;
      throw new Error(code);
    }
    return method === "GET" ? await response.json() : undefined;
  } finally {
    clearTimeout(timeout);
  }
}

async function refresh() {
  try {
    state = await request("/api/state");
    connected = true;
    if (actionError === copy.unauthorized) actionError = "";
  } catch (error) {
    state = undefined;
    connected = false;
    if (error.message === "unauthorized") actionError = copy.unauthorized;
  }
  render();
}

async function poll() {
  await refresh();
  setTimeout(poll, document.hidden ? 1250 : 320);
}

controls.lang.addEventListener("change", () => {
  localStorage.setItem("vicesub-captions", controls.lang.value);
  renderCaptions(state?.song);
});
controls.listen.addEventListener("click", async () => {
  const stop = ["mac", "windows"].includes(state?.source) && busyPhases.has(state.phase);
  isSending = true;
  actionError = "";
  render();
  try {
    await request(stop ? "/api/stop" : "/api/listen", "POST");
    await refresh();
  } catch (error) {
    actionError = copy[error.message] || copy.failure;
  } finally {
    isSending = false;
    render();
  }
});

if (token) poll();
else render();
