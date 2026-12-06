"""ViceSub for Windows. Audio capture and recognition stay on this computer."""

import locale
import os
from pathlib import Path
from queue import Empty, Full, Queue
import sys
from threading import Event, Thread
import tkinter as tk
from tkinter import ttk
import traceback
import wave

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).with_name("Worker")))
from portable_radio import RadioSession, install_radio, radio_path


COPY = {
    "app": ("ViceSub", "罪城同声"),
    "download": ("Download radio & podcasts", "下载电台与播客"),
    "download_busy": ("Downloading and checking the radio library…", "正在下载并校验电台库…"),
    "ready": ("Choose an audio input, then start listening.", "选择音频输入后，开始监听。"),
    "need": ("Download the radio library to get started.", "请先下载电台与播客资源。"),
    "start": ("Start listening", "开始监听"),
    "stop": ("Stop", "停止"),
    "wait": ("Preparing recognition…", "正在准备识别…"),
    "listen": ("Listening", "正在监听"),
    "fullscreen": ("Full screen", "全屏字幕"),
    "exit": ("Exit full screen", "退出全屏"),
    "test": ("Replay WAV", "回放 WAV"),
    "default": ("Default microphone", "默认麦克风"),
    "refresh": ("Refresh inputs", "刷新音频输入"),
    "error": ("ViceSub could not complete the operation.", "罪城同声未能完成此操作。"),
    "caption_lang": ("Caption language", "字幕语言"),
}
PREFER_CHINESE = (locale.getlocale()[0] or "").lower().startswith(("zh", "chinese"))


def copy(key):
    return COPY[key][int(PREFER_CHINESE)]


class ViceSub:
    def __init__(self, root):
        self.root = root
        self.events = Queue()
        self.cancel = Event()
        self.busy = None
        self.database = radio_path(Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ViceSub")
        self.devices = {copy("default"): None}
        self.last_state = {}
        self.fullscreen = False

        root.title(copy("app"))
        root.geometry("900x560")
        root.minsize(490, 360)
        root.configure(bg="#171628")
        icon = Path(__file__).with_name("ViceSub.ico")
        if icon.is_file():
            root.iconbitmap(str(icon))
        root.bind("<Escape>", lambda event: self.set_fullscreen(False))
        root.bind("<F11>", lambda event: self.set_fullscreen(not self.fullscreen))
        root.protocol("WM_DELETE_WINDOW", self.close)

        controls = tk.Frame(root, bg="#171628")
        controls.pack(fill="x", padx=24, pady=(20, 9))
        tk.Label(controls, text=copy("app"), fg="#f8f2fb", bg="#171628",
                 font=("Segoe UI", 21, "bold")).pack(side="left")
        self.full_button = ttk.Button(controls, command=lambda: self.set_fullscreen(not self.fullscreen))
        self.full_button.pack(side="right")
        self.set_fullscreen(False)
        self.status = tk.StringVar(value=copy("ready" if self.database.is_file() else "need"))
        tk.Label(root, textvariable=self.status, fg="#d1bfde", bg="#171628",
                 wraplength=760, justify="left").pack(anchor="w", padx=26)
        self.title = tk.Label(root, text="", bg="#171628", fg="#8af5de", font=("Segoe UI", 15, "bold"))
        self.title.pack(anchor="w", padx=26, pady=(15, 0))
        stage = tk.Frame(root, bg="#242038")
        stage.pack(fill="both", expand=True, padx=24, pady=(12, 14))
        centre = tk.Frame(stage, bg="#242038")
        centre.place(relx=0.5, rely=0.5, anchor="center", relwidth=.92)
        self.primary = tk.Label(centre, bg="#242038", fg="#fff6fb", justify="center",
                                font=("Segoe UI", 28, "bold"))
        self.primary.pack(fill="x")
        self.secondary = tk.Label(centre, bg="#242038", fg="#d6c4e4", justify="center",
                                  font=("Segoe UI", 16))
        self.secondary.pack(fill="x", pady=(8, 0))
        stage.bind("<Configure>", lambda event: self.resize_captions(event.width))
        self.footer = tk.Frame(root, bg="#171628")
        self.footer.pack(fill="x", padx=24, pady=(0, 20))
        row = tk.Frame(self.footer, bg="#171628")
        row.pack(fill="x", pady=(0, 8))
        self.input = ttk.Combobox(row, values=list(self.devices), state="readonly")
        self.input.current(0)
        self.input.pack(side="left", fill="x", expand=True)
        self.refresh_button = ttk.Button(row, text=copy("refresh"), command=self.refresh_devices)
        self.refresh_button.pack(side="left", padx=6)
        self.language = ttk.Combobox(row, values=("中文", "中文 + English", "English"), width=16, state="readonly")
        self.language.set("中文 + English" if PREFER_CHINESE else "English")
        self.language.bind("<<ComboboxSelected>>", lambda event: self.show(self.last_state))
        self.language.pack(side="right")
        actions = tk.Frame(self.footer, bg="#171628")
        actions.pack(fill="x")
        self.listen_button = ttk.Button(actions, command=self.toggle_listening)
        self.listen_button.pack(side="left")
        self.test_button = ttk.Button(actions, text=copy("test"), command=self.replay)
        self.test_button.pack(side="left", padx=6)
        self.download_button = ttk.Button(actions, text=copy("download"), command=self.download)
        self.download_button.pack(side="right")
        self.button_states()
        root.after(80, self.poll)

    def resize_captions(self, width):
        for label in (self.primary, self.secondary):
            label.configure(wraplength=max(100, int(width * .9)))

    def set_fullscreen(self, enabled):
        self.fullscreen = enabled
        self.root.attributes("-fullscreen", enabled)
        self.full_button.configure(text=copy("exit" if enabled else "fullscreen"))

    def button_states(self):
        available = self.database.is_file()
        listening = self.busy == "listen"
        idle = self.busy is None
        self.listen_button.configure(text=copy("stop" if listening else "start"),
                                     state="normal" if listening or (available and idle) else "disabled")
        self.test_button.configure(state="normal" if available and idle else "disabled")
        self.download_button.configure(state="normal" if idle and not available else "disabled")
        self.refresh_button.configure(state="normal" if idle else "disabled")
        self.input.configure(state="readonly" if idle else "disabled")

    def run(self, kind, target):
        if self.busy:
            return
        self.busy = kind
        self.cancel.clear()
        self.button_states()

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

    def download(self):
        self.status.set(copy("download_busy"))
        self.run("download", lambda: install_radio(self.database.parent.parent))

    def toggle_listening(self):
        if self.busy == "listen":
            self.cancel.set()
            return
        self.status.set(copy("wait"))
        selected = self.devices[self.input.get()]
        self.run("listen", lambda: self.capture(selected))

    def capture(self, selected):
        from gamesub.audio import AudioInput

        blocks = Queue(maxsize=24)
        with AudioInput(selected) as source:
            recognizer = RadioSession(str(self.database), source.rate)
            try:
                def receive(samples, frames, clock, status):
                    try:
                        blocks.put_nowait(samples.mean(axis=1))
                    except Full:
                        # Preserve the newest audio and restart the tracker at a discontinuity.
                        try:
                            blocks.get_nowait()
                        except Empty:
                            pass
                        try:
                            blocks.put_nowait(None)
                        except Full:
                            pass

                source.start(receive)
                self.events.put(("status", copy("listen")))
                while not self.cancel.is_set() and source.active:
                    try:
                        packet = blocks.get(timeout=0.2)
                    except Empty:
                        continue
                    if packet is None:
                        recognizer.reset()
                        continue
                    self.events.put(("state", recognizer.feed(packet)))
                if not self.cancel.is_set():
                    raise RuntimeError("Audio input stopped")
            finally:
                recognizer.close()

    def replay(self):
        from tkinter import filedialog
        filename = filedialog.askopenfilename(filetypes=[("WAV", "*.wav")])
        if filename:
            self.run("listen", lambda: self.read_wav(filename))

    def read_wav(self, filename):
        import numpy as np

        with wave.open(filename, "rb") as recording:
            if recording.getsampwidth() != 2:
                raise ValueError("16-bit PCM WAV")
            rate = recording.getframerate()
            channels = recording.getnchannels()
            recognizer = RadioSession(str(self.database), rate)
            try:
                while not self.cancel.is_set() and (data := recording.readframes(rate // 12)):
                    samples = np.frombuffer(data, "<i2").reshape(-1, channels).astype(np.float32)
                    packet = samples.mean(axis=1) / 32768
                    self.events.put(("state", recognizer.feed(packet)))
                    self.cancel.wait(len(packet) / rate)
            finally:
                recognizer.close()

    def show(self, value):
        self.last_state = value
        mode = self.language.current()
        original, translated = value.get("source_text", ""), value.get("translated_text", "")
        self.title.configure(text=value.get("title", ""))
        self.primary.configure(text=original if mode == 2 else translated if mode == 0 else translated or original)
        self.secondary.configure(text=original if mode == 1 and translated and original != translated else "")

    def poll(self):
        while True:
            try:
                kind, data = self.events.get_nowait()
            except Empty:
                break
            if kind == "state":
                self.show(data)
            elif kind == "devices":
                previous = self.input.get()
                self.devices = {copy("default"): None}
                for index, name, backend, *_ in data:
                    self.devices[f"{name} · {backend} ({index})"] = index
                self.input.configure(values=list(self.devices))
                self.input.set(previous if previous in self.devices else copy("default"))
            elif kind in ("error", "status"):
                self.status.set(data)
            elif kind == "done":
                self.busy = None
                self.button_states()
                if data == "listen":
                    self.show({})
                if not self.status.get().startswith(copy("error")):
                    self.status.set(copy("ready" if self.database.is_file() else "need"))
        self.root.after(80, self.poll)

    def close(self):
        self.cancel.set()
        self.root.destroy()


if __name__ == "__main__":
    try:
        root = tk.Tk()
        app = ViceSub(root)
        app.refresh_devices()
        root.mainloop()
    except Exception:
        folder = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ViceSub"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "startup-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise
