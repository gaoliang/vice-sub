"""Generate a short, original bilingual demo and its matching database."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import wave

import numpy as np
from scipy.signal import fftconvolve

from gamesub.config import Config
from gamesub.fingerprint import Library, resample_audio


LINES = [
    ("You're listening to Harbor Radio, broadcasting live from pier three.",
     "这里是港湾电台，正在三号码头为你直播。"),
    ("The harbor is quiet tonight. The last ferry is still at the dock.",
     "今晚港口很安静。末班渡轮还停在码头。"),
    ("If you're crossing the bay, keep your lights on and watch for fog.",
     "要穿过海湾，记得打开车灯，留意雾气。"),
    ("We will be back after the weather, with music for the drive home.",
     "天气预报之后，给你送上回家路上的音乐。"),
    ("Wherever you're headed, take your time. This is Harbor Radio.",
     "无论去哪，路上慢一点。这里是港湾电台。"),
]


def write_wave(path, samples, rate):
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        output.writeframes(np.rint(np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


def build(output):
    synthesizer = os.environ.get("VICESUB_ESPEAK") or shutil.which("espeak-ng")
    if not synthesizer:
        raise SystemExit("Install espeak-ng or set VICESUB_ESPEAK to build the distributable demo.")
    rate = 22050
    pieces = []
    cursor = 0
    cues = []
    with tempfile.TemporaryDirectory() as work:
        for original, translation in LINES:
            converted = Path(work) / "voice.wav"
            subprocess.run([synthesizer, "-v", "en-us", "-s", "145", "-w", str(converted), original], check=True)
            with wave.open(str(converted), "rb") as audio:
                if (audio.getsampwidth(), audio.getnchannels(), audio.getframerate()) != (2, 1, rate):
                    raise RuntimeError("eSpeak NG rendered an unexpected voice format")
                pcm = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2").astype(np.float32) / 32768
            if not len(pcm) or np.max(np.abs(pcm)) < 0.02:
                raise RuntimeError("eSpeak NG did not render the demo voice")
            gap = np.zeros(round(rate * 0.7), dtype=np.float32)
            end = cursor + len(pcm) + len(gap)
            cues.append((cursor / rate, end / rate, original, translation, ""))
            pieces.extend((pcm, gap))
            cursor = end
            converted.unlink()

    samples = np.concatenate(pieces)
    config = Config()
    library = Library(output / "preview.sqlite", config)
    try:
        with library.db:
            library.db.execute("DELETE FROM tracks WHERE id = 'example'")
            library.db.execute("INSERT INTO tracks (n,id,title,duration,info) VALUES (1,?,?,?,?)",
                               ("example", "港湾电台", len(samples) / rate, '{"categories":["radio"]}'))
            fingerprint = library.hashes(resample_audio(samples, rate, config.rate))
            library.db.executemany("INSERT OR IGNORE INTO fp (h,n,t) VALUES (?,1,?)",
                                   ((int(key), int(frame)) for frame, key in fingerprint))
            library.db.executemany("INSERT INTO cue (n,a,b,src,zh,speaker) VALUES (1,?,?,?,?,?)", cues)
    finally:
        library.close()

    # An independent query includes a quiet room echo and background noise.
    response = np.zeros(2138, dtype=np.float32)
    response[[0, 631, 2137]] = [0.77, 0.11, 0.06]
    query = fftconvolve(samples, response)[:len(samples)]
    query += np.random.default_rng(982).normal(0, 0.0018, len(samples))
    write_wave(output / "preview.wav", query, rate)


if __name__ == "__main__":
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    (output / "preview.sqlite").unlink(missing_ok=True)
    build(output)
