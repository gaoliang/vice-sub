"""Replay known excerpts as station switches and print detection latency."""

import argparse
import json
from pathlib import Path
import sys
from time import perf_counter
import wave

import numpy as np
from scipy.signal import fftconvolve


def read_wav(path):
    with wave.open(str(path), "rb") as audio:
        if audio.getsampwidth() != 2 or audio.getnchannels() != 1:
            raise ValueError("Use a mono 16-bit PCM WAV")
        return np.frombuffer(audio.readframes(audio.getnframes()), "<i2").astype(np.float32) / 32768, audio.getframerate()


def run(engine, display, library, samples, cuts, ids):
    config = library.cfg
    states, timings = [], []
    for elapsed in np.arange(config.warmup, len(samples) / config.rate, config.interval):
        end = round(elapsed * config.rate)
        window = samples[max(0, end - round(config.window * config.rate)):end]
        start = perf_counter()
        engine.step(window, elapsed)
        timings.append((perf_counter() - start) * 1000)
        states.append((elapsed, display.snapshot(elapsed)["audio_id"]))
    limits = (*cuts[1:], len(samples) / config.rate)
    first = [next((round(elapsed - cut, 3) for elapsed, match in states
                   if cut <= elapsed < limit and match == expected), None)
             for cut, limit, expected in zip(cuts, limits, ids)]
    actual = {audio_id for _, audio_id in states if audio_id}
    return {"first_confirmation_s": first, "confirmed_ids": sorted(actual),
            "unexpected_ids": sorted(actual - set(ids)),
            "median_query_ms": round(float(np.median(timings)), 1)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("input", type=Path)
    parser.add_argument("--first", nargs=3, required=True, metavar=("AUDIO_ID", "START", "END"))
    parser.add_argument("--second", nargs=3, required=True, metavar=("AUDIO_ID", "START", "END"))
    parser.add_argument("--interference", nargs=2, required=True, type=float, metavar=("START", "END"))
    parser.add_argument("--legacy", action="store_true", help="Use a previous or unpatched GameSub worker")
    args = parser.parse_args()

    sys.path.insert(0, str(args.worker))
    from gamesub.config import Config
    from gamesub.fingerprint import Library, resample_audio
    from gamesub.live import Display, Engine

    config = Config()
    if not args.legacy:
        from radio_tuning import radio_config
        config = radio_config(config)
    recording, rate = read_wav(args.input)
    signal = resample_audio(recording, rate, config.rate)

    def excerpt(start, end):
        a, b = round(float(start) * config.rate), round(float(end) * config.rate)
        if not 0 <= a < b <= len(signal) or b - a < config.rate:
            parser.error("Each excerpt must be at least one second and inside the WAV")
        return signal[a:b]

    first_id, *first_span = args.first
    second_id, *second_span = args.second
    first, second = excerpt(*first_span), excerpt(*second_span)
    clean = np.concatenate((first, second, first))
    cuts = (0.0, len(first) / config.rate, (len(first) + len(second)) / config.rate)
    ids = (first_id, second_id, first_id)
    rng = np.random.default_rng(317)
    echo = np.zeros(round(config.rate * .15))
    echo[[0, round(config.rate * .035), len(echo) - 1]] = [1, .32, .17]
    speech = fftconvolve(clean, echo)[:len(clean)] + rng.normal(0, .006, len(clean))
    interfering = np.resize(excerpt(*args.interference), len(clean)) * .36
    mixed = speech + interfering
    crossfade = mixed.copy()
    duration = round(.38 * config.rate)
    for cut, previous in zip(cuts[1:], (first, second)):
        start = round(cut * config.rate)
        crossfade[start:start + duration] += previous[-duration:] * np.linspace(1, 0, duration)
    noise = interfering + rng.normal(0, .012, len(clean))

    cases = {"clean": clean, "room_echo": speech, "mixed": mixed, "crossfade": crossfade, "noise_only": noise}
    with_results = {}
    library = Library(args.database, config, readonly=True)
    try:
        for name, samples in cases.items():
            display = Display()
            engine = Engine(library, display, speech_channel=True)
            result = run(engine, display, library, samples.astype(np.float32), cuts, ids if name != "noise_only" else ())
            with_results[name] = result
    finally:
        library.close()
    print(json.dumps(with_results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
