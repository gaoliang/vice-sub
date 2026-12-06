"""ViceSub for Windows. Capture, recognition and rendering run locally."""

import base64
import io
import json
import locale
import os
from pathlib import Path
from queue import Empty, Full, Queue
import sys
from tempfile import NamedTemporaryFile
from threading import Event, Thread
import tkinter as tk
from tkinter import filedialog, font, ttk
import traceback
import wave
import webbrowser

from dpi import enable_per_monitor_dpi, window_dpi

for variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(variable, "1")
sys.path.insert(0, str(Path(__file__).with_name("Worker")))
from portable_session import PortableSession, accelerate_radio
from resource_store import install_release, installed, load_selected, releases
from viewer import Viewer, addresses


COPY = {
    "app": ("ViceSub", "罪城同声"),
    "resources": ("Resources", "资源管理"),
    "radio": ("Radio & podcasts", "电台与播客"),
    "music": ("Music & lyrics", "歌曲与歌词"),
    "npc": ("Street dialogue", "路人对白"),
    "police": ("Police radio", "警用电台"),
    "download": ("Download", "下载"),
    "download_busy": ("Downloading and preparing {0}…", "正在下载并准备{0}…"),
    "ready": ("Choose an audio input, then start listening.", "选择音频输入后，开始监听。"),
    "need": ("Download and enable a library in Resources.", "请在「资源管理」下载并启用字幕库。"),
    "start": ("Start listening", "开始监听"),
    "stop": ("Stop", "停止"),
    "wait": ("Preparing recognition…", "正在准备识别…"),
    "listen": ("Listening", "正在监听"),
    "unavailable": ("Listening · {0} unavailable", "正在监听 · {0}暂不可用"),
    "replaying": ("Replaying audio", "正在回放录音"),
    "fullscreen": ("Full screen", "全屏字幕"),
    "exit": ("Exit full screen", "退出全屏"),
    "test": ("Replay WAV", "回放 WAV"),
    "demo": ("Try example", "试播示例"),
    "default": ("Default microphone", "默认麦克风"),
    "refresh": ("Refresh inputs", "刷新音频输入"),
    "error": ("ViceSub could not complete the operation.", "罪城同声未能完成此操作。"),
    "caption_lang": ("Caption language", "字幕语言"),
    "caption_size": ("Caption size", "字幕字号"),
    "standard": ("Standard", "标准"),
    "large": ("Large", "加大"),
    "distant": ("TV size", "远看加大"),
    "close": ("Close", "关闭"),
    "now_playing": ("Now playing", "正在播放"),
    "reacquiring": ("Checking song", "正在确认歌曲"),
    "radio_match": ("Radio matched", "已识别电台"),
    "web": ("Web viewer", "网页副屏"),
    "web_start": ("Start web viewer", "开启网页副屏"),
    "web_stop": ("Stop web viewer", "关闭网页副屏"),
    "web_connect": ("Scan this code on a device on the same network.", "用同一局域网里的设备扫描二维码。"),
    "web_no_network": ("Connect to Wi-Fi or Ethernet first.", "请先连接 Wi-Fi 或有线网络。"),
    "web_copied": ("Link copied", "已复制链接"),
    "web_copy": ("Copy link", "复制链接"),
    "web_address": ("Network address", "网络地址"),
    "web_port": ("Port", "端口"),
    "about": ("About", "关于"),
    "project": ("Project on GitHub", "项目 GitHub"),
    "author": ("Gao Liang’s website", "Gao Liang 的主页"),
    "copyright": ("ViceSub is an unofficial companion released under GPL-3.0-only. Game content and third-party resources belong to their owners.",
                  "ViceSub 是采用 GPL-3.0-only 的非官方副屏工具。游戏内容和第三方资源归各自权利人所有。"),
}
PREFER_CHINESE = (locale.getlocale()[0] or "").lower().startswith(("zh", "chinese"))
DATA = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ViceSub"
os.environ["VICESUB_UI_LANGUAGE"] = "zh-Hans" if PREFER_CHINESE else "en"
os.environ.setdefault("NUMBA_CACHE_DIR", str(DATA / "IndexCache"))

BACKGROUND = "#171628"
PANEL = "#242038"
INK = "#FFF7FB"
MUTED = "#D6C4E4"
MINT = "#8AF5DE"
PINK = "#F3A7CE"
SIZES = ("standard", "large", "distant")
EXAMPLE = Path(__file__).with_name("Example")


def copy(key, *args):
    return COPY[key][int(PREFER_CHINESE)].format(*args)


def read_preferences():
    try:
        document = json.loads((DATA / "settings.json").read_text("utf-8"))
        return document if isinstance(document, dict) else {}
    except (OSError, ValueError):
        return {}


class ViceSub:
    def __init__(self, root):
        self.root = root
        self.events = Queue()
        self.cancel = Event()
        self.busy = None
        self.phase = "idle"
        self.source = "none"
        self.preferences = read_preferences()
        self.releases = releases()
        self.devices = {copy("default"): None}
        self.last_state = {}
        self.fullscreen = False
        self.web = None
        self.dpi = 0
        self.scaled_packing = []
        self.fonts = {
            name: font.Font(root=root, family="Segoe UI", weight=weight)
            for name, weight in (("brand", "bold"), ("status", "normal"),
                                 ("title", "bold"), ("artist", "normal"),
                                 ("caption", "bold"), ("translation", "normal"))
        }

        root.title(copy("app"))
        root.configure(bg=BACKGROUND)
        icon = Path(__file__).with_name("ViceSub.ico")
        if sys.platform == "win32" and icon.is_file():
            root.iconbitmap(str(icon))
        root.bind("<Escape>", lambda event: self.set_fullscreen(False))
        root.bind("<F11>", lambda event: self.set_fullscreen(not self.fullscreen))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.build()
        self.adjust_dpi()
        root.geometry(f"{self.px(1000)}x{self.px(645)}")
        self.button_states()
        root.after(80, self.poll)

    def px(self, number):
        return round(number * (self.dpi or 96) / 96)

    def pack(self, widget, *, padx=0, pady=0, **options):
        self.scaled_packing.append((widget, padx, pady))
        widget.pack(**options)
        return widget

    def adjust_dpi(self):
        dpi = window_dpi(self.root)
        if dpi == self.dpi:
            return
        self.dpi = dpi
        self.root.tk.call("tk", "scaling", dpi / 72)
        self.root.minsize(self.px(560), self.px(390))
        self.root.configure(padx=self.px(20), pady=self.px(16))
        for widget, padx, pady in self.scaled_packing:
            if widget.winfo_manager() == "pack":
                padding = tuple(self.px(value) for value in pady) if isinstance(pady, tuple) else self.px(pady)
                widget.pack_configure(padx=self.px(padx), pady=padding)
        self.adjust_fonts()
        self.resize_captions(self.stage.winfo_width())

    def adjust_fonts(self):
        scale = (1, 1.25, 1.55)[max(0, self.size.current())]
        for name, size in {"brand": 29, "status": 15, "title": 25, "artist": 17,
                           "caption": 35 * scale, "translation": 22 * scale}.items():
            self.fonts[name].configure(size=-self.px(size))

    def label(self, parent, text="", *, role="status", color=INK, bg=BACKGROUND, **options):
        return tk.Label(parent, text=text, fg=color, bg=bg, font=self.fonts[role], **options)

    def build(self):
        style = ttk.Style(self.root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        header = self.pack(tk.Frame(self.root, bg=BACKGROUND), fill="x", pady=(0, 10))
        self.label(header, copy("app"), role="brand").pack(side="left")
        self.full_button = ttk.Button(header, text=copy("fullscreen"), command=self.toggle_fullscreen)
        self.full_button.pack(side="right")
        self.pack(ttk.Button(header, text=copy("about"), command=self.show_about), side="right", padx=6)
        self.web_button = ttk.Button(header, text=copy("web"), command=self.show_web)
        self.pack(self.web_button, side="right", padx=6)

        self.status = tk.StringVar(value=copy("ready" if self.selected() else "need"))
        status = self.label(self.root, textvariable=self.status, color=MUTED, justify="left")
        self.status_label = self.pack(status, anchor="w", pady=(0, 6))
        self.radio_label = self.pack(self.label(self.root, "", color=MINT), anchor="w", pady=(1, 2))

        self.song_panel = tk.Frame(self.root, bg=PANEL)
        self.label(self.song_panel, "♫", role="title", color=PINK, bg=PANEL).pack(side="left", padx=14)
        track = tk.Frame(self.song_panel, bg=PANEL)
        track.pack(fill="x", expand=True, padx=10, pady=8)
        self.song_status = self.label(track, copy("now_playing"), bg=PANEL, color=PINK)
        self.song_status.pack(anchor="w")
        self.song_title = self.label(track, role="title", bg=PANEL)
        self.song_title.pack(anchor="w")
        self.artist = self.label(track, role="artist", bg=PANEL, color=MUTED)
        self.artist.pack(anchor="w")

        self.stage = self.pack(tk.Frame(self.root, bg=PANEL), fill="both", expand=True, pady=8)
        center = tk.Frame(self.stage, bg=PANEL)
        center.place(relx=.5, rely=.5, anchor="center", relwidth=.92)
        self.primary = self.pack(self.label(center, role="caption", bg=PANEL, justify="center"), fill="x")
        self.secondary = self.pack(self.label(center, role="translation", color=MUTED,
                                               bg=PANEL, justify="center"), fill="x", pady=(7, 0))
        self.stage.bind("<Configure>", lambda event: self.resize_captions(event.width))

        self.footer = self.pack(tk.Frame(self.root, bg=BACKGROUND), fill="x", pady=(3, 0))
        inputs = self.pack(tk.Frame(self.footer, bg=BACKGROUND), fill="x", pady=(0, 8))
        self.input = ttk.Combobox(inputs, values=tuple(self.devices), state="readonly")
        self.input.current(0)
        self.input.pack(side="left", fill="x", expand=True)
        self.refresh_button = ttk.Button(inputs, text=copy("refresh"), command=self.refresh_devices)
        self.pack(self.refresh_button, side="left", padx=6)

        actions = tk.Frame(self.footer, bg=BACKGROUND)
        actions.pack(fill="x")
        self.listen_button = ttk.Button(actions, command=self.toggle_listening)
        self.listen_button.pack(side="left")
        self.test_button = ttk.Button(actions, text=copy("test"), command=self.replay)
        self.pack(self.test_button, side="left", padx=6)
        self.demo_button = ttk.Button(actions, text=copy("demo"), command=self.demo)
        self.pack(self.demo_button, side="left")
        self.resource_button = ttk.Button(actions, text=copy("resources"), command=self.show_resources)
        self.resource_button.pack(side="right")

        display = self.pack(tk.Frame(self.footer, bg=BACKGROUND), fill="x", pady=(7, 0))
        self.label(display, copy("caption_lang"), color=MUTED).pack(side="left")
        self.language = ttk.Combobox(display, values=("中文", "中文 + English", "English"),
                                     width=15, state="readonly")
        self.language.current(self.choice("language", 1 if PREFER_CHINESE else 2))
        self.language.bind("<<ComboboxSelected>>", self.display_changed)
        self.pack(self.language, side="left", padx=8)
        self.label(display, copy("caption_size"), color=MUTED).pack(side="left")
        self.size = ttk.Combobox(display, values=tuple(map(copy, SIZES)), width=12, state="readonly")
        self.size.current(self.choice("size", 0))
        self.size.bind("<<ComboboxSelected>>", self.display_changed)
        self.pack(self.size, side="left", padx=8)

    def choice(self, key, default):
        value = self.preferences.get(key, default)
        return value if type(value) is int and 0 <= value <= 2 else default

    def save_preferences(self):
        DATA.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("w", dir=DATA, encoding="utf-8", delete=False) as stream:
            pending = Path(stream.name)
            json.dump(self.preferences, stream)
        try:
            pending.replace(DATA / "settings.json")
        finally:
            pending.unlink(missing_ok=True)

    def display_changed(self, _event):
        self.preferences.update(language=self.language.current(), size=self.size.current())
        self.save_preferences()
        self.adjust_fonts()
        self.show(self.last_state)

    def selected(self):
        enabled = self.preferences.get("enabled")
        return {item["id"] for item in self.releases if installed(DATA, item)
                and (not isinstance(enabled, list) or item["id"] in enabled)}

    def resize_captions(self, width):
        for label in (self.primary, self.secondary):
            label.configure(wraplength=max(self.px(100), round(width * .88)))
        self.status_label.configure(wraplength=max(self.px(200), width))
        self.song_title.configure(wraplength=max(self.px(100), width - self.px(80)))

    def toggle_fullscreen(self):
        self.set_fullscreen(not self.fullscreen)

    def set_fullscreen(self, enabled):
        self.fullscreen = enabled
        self.root.attributes("-fullscreen", enabled)
        self.full_button.configure(text=copy("exit" if enabled else "fullscreen"))
        if enabled:
            self.footer.pack_forget()
        elif not self.footer.winfo_manager():
            self.footer.pack(fill="x", pady=(self.px(3), 0))

    def button_states(self):
        available = bool(self.selected())
        capturing = self.busy == "capture"
        idle = self.busy is None
        self.listen_button.configure(text=copy("stop" if capturing else "start"),
                                     state="normal" if capturing or (available and idle) else "disabled")
        self.test_button.configure(state="normal" if (available and idle) or self.busy == "replay" else "disabled",
                                   text=copy("stop" if self.busy == "replay" else "test"))
        self.demo_button.configure(state="normal" if idle and (EXAMPLE / "preview.wav").is_file() else "disabled")
        self.resource_button.configure(state="normal" if idle else "disabled")
        self.refresh_button.configure(state="normal" if idle else "disabled")
        self.input.configure(state="readonly" if idle else "disabled")

    def run(self, kind, target):
        if self.busy:
            return
        self.busy = kind
        self.cancel.clear()
        self.button_states()
        self.publish()

        def work():
            try:
                target()
            except Exception as error:
                self.events.put(("error", f"{copy('error')} {error}"))
            finally:
                self.events.put(("done", kind))

        Thread(target=work, daemon=True).start()

    def refresh_devices(self):
        def refresh():
            from gamesub.audio import devices
            self.events.put(("devices", devices()))
        self.run("devices", refresh)

    def dialog(self, title):
        dialog = tk.Toplevel(self.root)
        dialog.title(copy(title))
        dialog.transient(self.root)
        dialog.configure(bg=BACKGROUND, padx=self.px(22), pady=self.px(18))
        dialog.bind("<Escape>", lambda event: dialog.destroy())
        return dialog

    def show_resources(self):
        dialog = self.dialog("resources")
        enabled = self.selected()
        for index, release in enumerate(self.releases):
            key = release["id"]
            name = copy(key)
            self.label(dialog, name).grid(row=index, column=0, sticky="w", padx=(0, self.px(18)), pady=self.px(7))
            if installed(DATA, release):
                active = tk.BooleanVar(dialog, key in enabled)

                def toggle(key=key, active=active):
                    if active.get():
                        enabled.add(key)
                    else:
                        enabled.discard(key)
                    self.preferences["enabled"] = sorted(enabled)
                    self.save_preferences()
                    self.on_ready()

                ttk.Checkbutton(dialog, variable=active, command=toggle).grid(row=index, column=1, sticky="e")
            else:
                size = release["pack"]["bytes"]
                size_label = f"{size / 10**9:.2f} GB" if size >= 10**9 else f"{size / 10**6:.0f} MB"
                ttk.Button(dialog, text=f"{copy('download')} · {size_label}",
                           command=lambda item=release: self.download(dialog, item)).grid(row=index, column=1, sticky="e")
        ttk.Button(dialog, text=copy("close"), command=dialog.destroy).grid(row=len(self.releases), column=1, pady=(self.px(10), 0))

    def download(self, dialog, release):
        dialog.destroy()
        enabled = self.selected() | {release["id"]}
        self.status.set(copy("download_busy", copy(release["id"])))

        def work():
            install_release(DATA, release)
            self.events.put(("enabled", enabled))
        self.run("download", work)

    def open_session(self, selected, rate, demo=False):
        if demo:
            from gamesub.resources import load_resources
            issues = []
            resources = load_resources(EXAMPLE / "resources.json", issues=issues)
        else:
            resources, issues = load_selected(DATA, selected)
            resources = [accelerate_radio(resource) if resource.id == "radio" else resource for resource in resources]
        return PortableSession(resources, issues, rate, priority_verify=True, load_timeout=180)

    def toggle_listening(self):
        if self.busy == "capture":
            self.cancel.set()
        elif not self.busy and self.selected():
            selected = self.selected()
            device = self.devices[self.input.get()]
            self.begin("capture", "windows", lambda: self.capture(device, selected))

    def begin(self, kind, source, work):
        self.phase, self.source = "loading", source
        self.status.set(copy("wait"))
        self.publish()
        self.run(kind, work)

    def capture(self, device, selected):
        from gamesub.audio import AudioInput

        with AudioInput(device) as source:
            session = self.open_session(selected, source.rate)
            blocks = Queue(maxsize=24)
            discontinuity = Event()

            def receive(samples, frames, clock, status):
                try:
                    blocks.put_nowait(samples.mean(axis=1))
                except Full:
                    discontinuity.set()

            try:
                if self.cancel.is_set():
                    return
                source.start(receive)
                self.events.put(("live", session.missing))
                while not self.cancel.is_set() and source.active:
                    if discontinuity.is_set():
                        discontinuity.clear()
                        while True:
                            try:
                                blocks.get_nowait()
                            except Empty:
                                break
                        session.reset()
                    try:
                        packet = blocks.get(timeout=.2)
                    except Empty:
                        continue
                    if (snapshot := session.feed(packet)) is not None:
                        self.events.put(("state", snapshot))
                if not self.cancel.is_set():
                    raise RuntimeError("Audio input stopped")
            finally:
                session.close()

    def replay(self):
        if self.busy == "replay":
            self.cancel.set()
            return
        if filename := filedialog.askopenfilename(filetypes=[("WAV", "*.wav")]):
            selection = self.selected()
            self.begin("replay", "recording", lambda: self.read_wav(filename, selection))

    def demo(self):
        self.begin("replay", "recording", lambda: self.read_wav(EXAMPLE / "preview.wav", set(), demo=True))

    def read_wav(self, filename, selected, demo=False):
        import numpy as np

        with wave.open(str(filename), "rb") as recording:
            if recording.getsampwidth() != 2:
                raise ValueError("16-bit PCM WAV")
            rate = recording.getframerate()
            channels = recording.getnchannels()
            session = self.open_session(selected, rate, demo)
            try:
                self.events.put(("live", session.missing))
                while not self.cancel.is_set() and (data := recording.readframes(rate // 12)):
                    samples = np.frombuffer(data, "<i2").reshape(-1, channels).astype(np.float32)
                    packet = samples.mean(axis=1) / 32768
                    if (snapshot := session.feed(packet)) is not None:
                        self.events.put(("state", snapshot))
                    self.cancel.wait(len(packet) / rate)
            finally:
                session.close()

    def show(self, value):
        self.last_state = value
        mode = self.language.current()
        original, translated = value.get("source_text", ""), value.get("translated_text", "")
        self.primary.configure(text=original if mode == 2 else translated if mode == 0 else translated or original)
        self.secondary.configure(text=original if mode == 1 and translated and original != translated else "")
        active_radio = value.get("radio_match")
        self.radio_label.configure(text=copy("radio_match") if active_radio else "")
        song = value.get("now_playing")
        if song and song.get("title"):
            if not self.song_panel.winfo_manager():
                self.song_panel.pack(fill="x", before=self.stage, pady=self.px(5))
            self.song_status.configure(text=copy("reacquiring" if song.get("reacquiring") else "now_playing"))
            self.song_title.configure(text=song["title"])
            self.artist.configure(text=song.get("artist", ""))
        else:
            self.song_panel.pack_forget()

    def show_about(self):
        dialog = self.dialog("about")
        self.label(dialog, copy("app"), role="brand").pack(anchor="w")
        self.label(dialog, copy("copyright"), color=MUTED, wraplength=self.px(370),
                   justify="left").pack(anchor="w", pady=self.px(12))
        ttk.Button(dialog, text=copy("project"), command=lambda: webbrowser.open("https://github.com/gaoliang/vice-sub")).pack(fill="x")
        ttk.Button(dialog, text=copy("author"), command=lambda: webbrowser.open("https://gaoliang.me")).pack(fill="x", pady=self.px(6))

    def show_web(self):
        dialog = self.dialog("web")
        self.draw_web(dialog)

    def draw_web(self, dialog):
        for child in dialog.winfo_children():
            child.destroy()
        if self.web:
            import segno

            qr = io.BytesIO()
            segno.make(self.web.link, micro=False).save(qr, kind="png", scale=max(3, self.px(4)))
            dialog.qr_image = tk.PhotoImage(master=dialog, data=base64.b64encode(qr.getvalue()))
            tk.Label(dialog, image=dialog.qr_image, bg=BACKGROUND).pack(pady=(0, self.px(8)))
            self.label(dialog, copy("web_connect")).pack()
            self.label(dialog, self.web.link.split("/#")[0], color=MINT).pack(pady=self.px(8))
            button = ttk.Button(dialog, text=copy("web_copy"),
                                command=lambda: self.copy_link(dialog, button))
            button.pack(fill="x")
            ttk.Button(dialog, text=copy("web_stop"), command=lambda: self.stop_web(dialog)).pack(fill="x", pady=self.px(6))
            return
        choices = addresses()
        if not choices:
            self.label(dialog, copy("web_no_network"), color=MUTED).pack()
            return
        self.label(dialog, copy("web_address")).pack(anchor="w")
        selected = ttk.Combobox(dialog, values=choices, state="readonly")
        selected.current(0)
        selected.pack(fill="x")
        self.label(dialog, copy("web_port")).pack(anchor="w", pady=(self.px(8), 0))
        port = ttk.Entry(dialog)
        port.insert(0, str(self.preferences.get("port", 8732)))
        port.pack(fill="x")
        error = self.label(dialog, "", color=PINK, wraplength=self.px(340), justify="left")
        error.pack(anchor="w")

        def start():
            try:
                number = int(port.get())
                self.web = Viewer(selected.get(), number, lambda **event: self.events.put(("web", event)))
            except (OSError, ValueError) as detail:
                error.configure(text=f"{copy('error')} {detail}")
                return
            self.preferences["port"] = number
            self.save_preferences()
            self.publish()
            self.draw_web(dialog)
        ttk.Button(dialog, text=copy("web_start"), command=start).pack(fill="x", pady=self.px(6))

    def copy_link(self, dialog, button):
        if self.web:
            dialog.clipboard_clear()
            dialog.clipboard_append(self.web.link)
            button.configure(text=copy("web_copied"))

    def stop_web(self, dialog=None):
        if self.web:
            self.web.close()
            self.web = None
        if dialog:
            self.draw_web(dialog)

    def publish(self):
        if self.web:
            state = self.last_state if self.phase == "listening" else {}
            self.web.update(self.phase, self.source, self.busy is None and bool(self.selected()), state)

    def on_ready(self):
        self.status.set(copy("ready" if self.selected() else "need"))
        self.button_states()
        self.publish()

    def poll(self):
        self.adjust_dpi()
        while True:
            try:
                kind, data = self.events.get_nowait()
            except Empty:
                break
            if kind == "state":
                self.show(data)
                self.publish()
            elif kind == "devices":
                previous = self.input.get()
                self.devices = {copy("default"): None}
                for index, name, backend, *_ in data:
                    self.devices[f"{name} · {backend} ({index})"] = index
                self.input.configure(values=tuple(self.devices))
                self.input.set(previous if previous in self.devices else copy("default"))
            elif kind == "enabled":
                self.preferences["enabled"] = sorted(data)
                self.save_preferences()
            elif kind == "live":
                self.phase = "listening"
                self.status.set(copy("unavailable", ", ".join(copy("police" if key == "police_unified" else key)
                                       if key in ("radio", "music", "npc", "police_unified") else key for key in data))
                                if data else copy("replaying" if self.source == "recording" else "listen"))
                self.publish()
            elif kind == "error":
                self.phase = "failed"
                self.status.set(data)
                self.publish()
            elif kind == "done":
                self.busy = None
                self.button_states()
                if data in ("capture", "replay"):
                    self.show({})
                    self.source = "none"
                if self.phase != "failed" or not self.status.get().startswith(copy("error")):
                    self.phase = "idle"
                    self.on_ready()
                else:
                    self.publish()
            elif kind == "web" and self.web:
                if data["action"] == "start" and not self.busy:
                    self.toggle_listening()
                elif data["action"] == "stop" and self.busy == "capture":
                    self.cancel.set()
                self.web.acknowledge(data["request"])
        self.root.after(80, self.poll)

    def close(self):
        self.cancel.set()
        self.stop_web()
        self.root.destroy()


if __name__ == "__main__":
    try:
        enable_per_monitor_dpi()
        root = tk.Tk()
        app = ViceSub(root)
        app.refresh_devices()
        root.mainloop()
    except Exception:
        DATA.mkdir(parents=True, exist_ok=True)
        (DATA / "startup-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise
