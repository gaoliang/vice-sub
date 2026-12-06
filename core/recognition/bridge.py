"""Stream mono Float32 PCM into GameSub's single- or multi-library recognizer."""

import argparse
from collections import deque
import json
import math
import os
from pathlib import Path
import sqlite3
import struct
import sys
import tempfile
import time

from ui_language import text
from radio_tuning import radio_config


def emit(event, **values):
    print(json.dumps({"event": event, **values}, ensure_ascii=False, allow_nan=False), flush=True)


class RecognitionPresentation:
    """Keep confirmed output briefly while evidence is being replenished."""

    caption_grace = 1.1
    song_grace = 3.2

    def __init__(self):
        self.captions = []
        self.song = None

    def update(self, state, elapsed):
        active_audio = state.pop("_active_audio", {})
        fresh_captions = state["captions"]
        fresh_channels = {cue["channel"] for cue in fresh_captions}
        self.captions = [
            (deadline, cue) for deadline, cue in self.captions
            if elapsed < deadline and cue["channel"] not in fresh_channels
            and active_audio.get(cue["channel"], cue["audio_id"]) == cue["audio_id"]
        ]
        for cue in fresh_captions:
            remaining = cue.pop("_remaining")
            self.captions.append((elapsed + min(remaining, self.caption_grace), cue))

        ordered = sorted((cue for _, cue in self.captions),
                         key=lambda cue: (cue["channel"] == "music", -cue["_priority"], cue["channel"]))
        state["captions"] = [{k: v for k, v in cue.items() if k != "_priority"} for cue in ordered]
        if ordered:
            state["source_text"] = ordered[0]["source_text"]
            state["translated_text"] = ordered[0]["translated_text"]

        song_remaining = state.pop("_song_remaining", self.song_grace)
        if song := state.get("now_playing"):
            self.song = elapsed + min(song_remaining, self.song_grace), song
        elif self.song:
            deadline, previous = self.song
            if elapsed < deadline and active_audio.get("music", previous["id"]) == previous["id"]:
                state["now_playing"] = dict(previous, reacquiring=True)
            else:
                self.song = None
        return state


def stream_audio(rate, config, step, snapshot):
    import numpy as np

    source = sys.stdin.buffer
    blocks = deque()
    retained = received = 0
    update_interval = max(1, round(rate * 0.1))
    query_interval = rate * config.interval
    warmup = round(rate * config.warmup)
    window = round(rate * config.window)
    next_tick = 0
    next_query = warmup
    next_update = update_interval
    presentation = RecognitionPresentation()

    while header := source.read(4):
        if len(header) != 4:
            raise ValueError(text("Incomplete audio frame header.", "音频帧头不完整。"))
        frames, = struct.unpack("<I", header)
        if not frames:
            break
        if frames > rate:
            raise ValueError(text("An audio frame is longer than one second.", "音频帧超过一秒。"))
        raw = source.read(frames * 4)
        if len(raw) != frames * 4:
            raise ValueError(text("Incomplete audio frame.", "音频帧不完整。"))
        samples = np.frombuffer(raw, dtype="<f4")
        if not np.isfinite(samples).all():
            raise ValueError(text("The audio input has invalid samples.", "音频输入包含无效采样。"))
        blocks.append(samples)
        retained += frames
        received += frames

        elapsed = received / rate
        if received >= next_query:
            # Use the newest due tick. Keep fractional frame intervals so
            # rounding at 44.1 kHz cannot delay a library's own query clock.
            tick = max(next_tick, math.floor((received - warmup) / query_interval))
            query_end = min(received, math.ceil(warmup + tick * query_interval))
            tail = received - query_end
            while retained - len(blocks[0]) >= window + tail:
                retained -= len(blocks.popleft())
            end = retained - tail
            signal = np.concatenate(blocks)[max(0, end - window):end]
            step(signal, warmup / rate + tick * config.interval, query_end)
            next_tick = tick + 1
            next_query = math.ceil(warmup + next_tick * query_interval)

        if received >= next_update:
            level = 20 * math.log10(max(1e-5, float(np.sqrt(np.mean(samples ** 2)))))
            status = presentation.update(snapshot(elapsed), elapsed)
            emit("state", elapsed=elapsed, **{**status, "level_db": round(level, 1)})
            next_update = received + update_interval
    emit("finished")


def listen(library, rate):
    from gamesub.fingerprint import resample_audio
    from gamesub.live import Display, Engine

    config = library.cfg
    display = Display()
    display.running = True
    engine = Engine(library, display, speech_channel=True)

    def step(signal, elapsed, sample_end):
        engine.step(resample_audio(signal, rate, config.rate), elapsed)

    def snapshot(elapsed):
        state = display.snapshot(elapsed)
        channel = state["source_kind"] or display.source_kind or "radio"
        audio_id = state["audio_id"]
        state["captions"] = []
        if audio_id and state["state"] == "LOCKED":
            state["_active_audio"] = {channel: audio_id}
            if channel in ("radio", "podcast"):
                state["radio_match"] = audio_id
            if state["source_text"] or state["translated_text"]:
                remaining = state["cue_end_seconds"] - state["offset_seconds"] - display.offset
                state["captions"].append(dict(channel=channel, source_kind=channel, audio_id=audio_id,
                    title=state["title"], offset_seconds=state["offset_seconds"],
                    source_text=state["source_text"], translated_text=state["translated_text"],
                    _priority=0, _remaining=remaining))
        return state

    emit("ready", tracks=len(library.tracks), sample_rate=rate)
    stream_audio(rate, config, step, snapshot)


def resource_status(engine, missing):
    result = {"loaded_channels": [], "loading_channels": [], "issues": missing.copy()}
    for channel in engine.channels:
        name = channel.resource.id
        if channel.error:
            result["issues"].append({"channel": name, "message": channel.error})
        elif channel.ready.is_set():
            result["loaded_channels"].append(name)
        else:
            result["loading_channels"].append(name)
    return result


def normalize_snapshot(engine, now):
    snapshot = engine.snapshot(now)
    song = snapshot["music"]
    live = {}
    active_audio = {}
    radio_match = None
    song_remaining = RecognitionPresentation.song_grace
    for channel in engine.channels:
        with channel.cv:
            view = channel.published
            line = view.line
            if line.state == "LOCKED" and line.match is not None and now < line.expires:
                live[channel.resource.id] = (view.title, line.match.matched_hash_count, view.work_ms)
                active_audio[channel.resource.id] = line.audio_id
                if radio_match is None and channel.resource.id in ("radio", "podcast"):
                    radio_match = line.audio_id
                if song and channel.resource.id == "music" and line.audio_id == song["audio_id"]:
                    song_remaining = max(0, line.stamp + view.duration - line.pos - now)

    captions = [dict(channel=cue["channel"], source_kind=cue.get("source_kind"),
                     source_text=cue["source_text"], translated_text=cue["translated_text"],
                     audio_id=cue["audio_id"], _priority=cue["priority"],
                     _remaining=cue["valid_until_us"] / 1e6 - now,
                     title=live.get(cue["channel"], ("", 0, 0))[0],
                     offset_seconds=cue.get("offset_seconds")) for cue in snapshot["captions"]]
    if song:
        # The music channel may emit a plain cue as well as a lyric timeline.
        captions = [cue for cue in captions if cue["channel"] != "music"]
        current = next((cue for cue in song["cues"] if cue["index"] == song["current_index"]), None)
        if current:
            captions.append(dict(channel="music", source_kind="music", title=song["title"],
                                 audio_id=song["audio_id"], _priority=0,
                                 _remaining=current["end_seconds"] - song["position_seconds"],
                                 source_text=current["original"], translated_text=current["translation"],
                                 offset_seconds=song["position_seconds"]))

    first = captions[0] if captions else {}
    _, hashes, work = live.get(first.get("channel"), ("", 0, 0))
    return dict(state="LOCKED" if captions or live or song else "SEARCHING", captions=captions,
                source_text=first.get("source_text", ""), translated_text=first.get("translated_text", ""),
                source_kind=first.get("source_kind", ""), title=first.get("title", ""),
                offset_seconds=first.get("offset_seconds"), matched_hash_count=hashes, match_ms=round(work, 1),
                radio_match=radio_match,
                _active_audio=active_audio, _song_remaining=song_remaining,
                now_playing={"id": song["audio_id"], "title": song["title"], "artist": song["artist"]} if song else None)


def listen_resources(path, rate, inspect):
    from dataclasses import replace

    os.environ.setdefault("NUMBA_CACHE_DIR", str(Path(tempfile.gettempdir()) / "local.sideband.gamesub"))
    from gamesub.multi import MultiEngine
    from gamesub.resources import capture_config, load_resources

    missing = []
    resources = load_resources(path, issues=missing)
    resources = [replace(resource, config=radio_config(resource.config))
                 if resource.id in ("radio", "podcast") else resource for resource in resources]
    if not resources:
        raise ValueError(text("No recognition library is available. Check the GameSub resource folder.",
                              "找不到可用的识别库。请检查 GameSub 资源目录是否完整。"))
    if Path(__file__).with_name("gamesub").joinpath("libgamesub_compat.dylib").is_file():
        os.environ.setdefault("GAMESUB_GROUPED_COMPAT", "1")
    engine = MultiEngine(resources)
    last_status = None

    def update_resources():
        nonlocal last_status
        status = resource_status(engine, missing)
        if status != last_status:
            emit("resources", **status)
            last_status = status
        return status

    try:
        config = capture_config(resources)
        if getattr(engine.provider, "fast_scan", False):
            config = replace(config, interval=min(config.interval, .125))

        deadline = time.monotonic() + 180
        status = update_resources()
        while status["loading_channels"]:
            if time.monotonic() >= deadline:
                raise RuntimeError(text("Loading timed out. Check the free disk space and try again.",
                                        "字幕库加载超时。请检查磁盘空间后重试。"))
            time.sleep(.1)
            status = update_resources()
        if not status["loaded_channels"]:
            fallback = text("Check the resource folder.", "请检查资源目录。")
            detail = status["issues"][0].get("message", fallback) if status["issues"] else fallback
            raise ValueError(text(f"Could not load the caption library. {detail}", f"字幕库加载失败。{detail}"))
        if inspect:
            emit("library", **status)
            return

        emit("ready", sample_rate=rate, **status)
        origin = time.monotonic()

        def step(signal, elapsed, sample_end):
            engine.submit(signal, rate, origin + elapsed, sample_end=sample_end)

        def snapshot(elapsed):
            update_resources()
            return normalize_snapshot(engine, origin + elapsed)

        stream_audio(rate, config, step, snapshot)
    finally:
        engine.close()


def main():
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--db")
    source.add_argument("--resources", type=Path)
    parser.add_argument("--rate", required=True, type=int, metavar="HZ")
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    if not 8000 <= args.rate <= 192000:
        parser.error("--rate must be between 8000 and 192000 Hz")

    try:
        if args.resources:
            listen_resources(args.resources, args.rate, args.inspect)
            return 0
        from gamesub.config import Config
        from gamesub.fingerprint import Library

        library = Library(args.db, radio_config(Config()), readonly=True)
        try:
            library.db.execute("SELECT n, a, b, src, zh, speaker FROM cue LIMIT 0")
            if not library.tracks:
                raise ValueError(text("The caption library is empty. Choose a GameSub radio library.",
                                      "字幕库为空。请选择 GameSub 电台单库。"))
            if args.inspect:
                row = library.db.execute("SELECT COUNT(*) FROM cue").fetchone()
                emit("library", tracks=len(library.tracks), cues=row[0])
            else:
                listen(library, args.rate)
        finally:
            library.close()
    except (sqlite3.Error, OSError) as error:
        emit("error", diagnostic=text(f"Could not read the caption library or runtime. {error}",
                                      f"无法读取字幕库或运行环境。{error}"))
        return 1
    except Exception as error:
        emit("error", diagnostic=str(error) or type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
