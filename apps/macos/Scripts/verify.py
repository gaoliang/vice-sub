"""Exercise the packaged worker using the same input protocol as the Mac app."""

import argparse
import collections
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import wave

import numpy as np


def replay(runtime, bridge, database, recording, silence=False):
    with wave.open(str(recording), "rb") as audio:
        if (audio.getsampwidth(), audio.getnchannels()) != (2, 1):
            raise ValueError("Expected a mono 16-bit WAV")
        rate = audio.getframerate()
        env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
        with subprocess.Popen([runtime, "-E", "-B", "-s", bridge, "--db", database, "--rate", str(rate)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env) as worker:
            def feed():
                with worker.stdin as stream:
                    while data := audio.readframes(rate // 16):
                        count = len(data) // 2
                        pcm = np.zeros(count, dtype="<f4") if silence else np.frombuffer(data, "<i2").astype("<f4") / 32768
                        stream.write(struct.pack("<I", count) + pcm.tobytes())

            with ThreadPoolExecutor(max_workers=1) as queue:
                pending = queue.submit(feed)
                for line in worker.stdout:
                    yield json.loads(line)
                pending.result()
            if worker.wait():
                raise RuntimeError("Recognition worker exited with an error")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("app", type=Path)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--audio", type=Path)
    opts = parser.parse_args()
    if (opts.database is None) != (opts.audio is None):
        parser.error("--database and --audio must be passed together")
    resources = opts.app / "Contents" / "Resources"
    runtime = resources / "Runtime" / platform.machine() / "bin" / "python3.12"
    bridge = resources / "Worker" / "bridge.py"
    fixture = resources / "Example"
    database = opts.database or fixture / "preview.sqlite"
    recording = opts.audio or fixture / "preview.wav"
    events = list(replay(runtime, bridge, database, recording))
    assert events[0]["event"] == "ready" and events[-1]["event"] == "finished"
    states = [row for row in events if row["event"] == "state"]
    locked = [row for row in states if row["state"] == "LOCKED"]
    bilingual = [row for row in locked if row["source_text"] and row["translated_text"]]

    if not opts.database:
        assert bilingual and bilingual[0]["elapsed"] < 4, "The demo did not lock on the first line"
        assert len({row["translated_text"] for row in bilingual}) == 5, "The demo did not display all five lines"
        silent = list(replay(runtime, bridge, database, recording, silence=True))
        assert not any(row.get("state") == "LOCKED" for row in silent), "Silence incorrectly matched"

    print(json.dumps({"tracks": events[0]["tracks"], "duration_seconds": states[-1]["elapsed"],
                      "first_bilingual_seconds": bilingual[0]["elapsed"] if bilingual else None,
                      "bilingual_frames_by_program": dict(collections.Counter(row["title"] for row in bilingual).most_common()),
                      "distinct_bilingual_lines": len({row["translated_text"] for row in bilingual})},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
