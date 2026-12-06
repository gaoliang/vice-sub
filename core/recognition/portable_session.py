"""Feed real-time PCM to the shared multi-library recognizer."""

from dataclasses import replace
import hashlib
import json
from math import gcd
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import warnings

from bridge import RecognitionPresentation, normalize_snapshot, resource_status
from ui_language import text


RADIO_INDEX_WORK_BYTES = 140 * 1024 * 1024


def accelerate_radio(resource, index_name="portable-postings-v1"):
    from gamesub.compact_postings import CompactPostings, build

    folder = resource.database.parent
    index = folder / index_name
    try:
        if not index.exists():
            if shutil.disk_usage(folder).free < RADIO_INDEX_WORK_BYTES:
                return resource
            # Keep the downloaded database intact. Publish the derivative only
            # after the upstream builder has checked its rows against SQLite.
            with TemporaryDirectory(prefix=".radio-index-", dir=folder) as work:
                staging = Path(work) / "postings"
                source_checksum = hashlib.sha256()
                with resource.database.open("rb") as stream:
                    while block := stream.read(1024 * 1024):
                        source_checksum.update(block)
                metadata = build(resource.database, staging, resource.config, source_checksum.hexdigest())
                metadata["query_analyzer"] = "stock"
                (staging / "index.json").write_text(json.dumps(metadata), "utf-8")
                try:
                    staging.rename(index)
                except OSError:
                    if not index.is_dir():
                        raise
        CompactPostings(index, resource.database, resource.config)
        return replace(resource, backend="compact", index=index)
    except (OSError, ValueError, KeyError, EOFError, AssertionError) as error:
        warnings.warn(f"Using the original radio database: {error}", RuntimeWarning)
        return resource


class PortableSession:
    def __init__(self, resources, issues, rate, *, priority_verify=False, load_timeout=60):
        import numpy as np
        from gamesub.multi import MultiEngine

        if not resources:
            raise ValueError(text("Could not open the selected libraries.", "无法打开已选字幕库。"))
        self.engine = MultiEngine(resources, priority_verify=priority_verify)
        try:
            deadline = monotonic() + load_timeout
            status = resource_status(self.engine, issues)
            while status["loading_channels"]:
                if monotonic() >= deadline:
                    raise TimeoutError(text("Loading caption resources timed out.", "加载字幕资源超时。"))
                sleep(.05)
                status = resource_status(self.engine, issues)
            if not status["loaded_channels"]:
                raise ValueError(status["issues"][0]["message"])
        except BaseException:
            self.engine.close()
            raise
        self.missing = [item["channel"] for item in status["issues"]]
        active = [resource for resource in resources if resource.id in status["loaded_channels"]]
        self.rate = rate
        self.window = max(round(rate * resource.config.window) for resource in active)
        # A 0.375 s library and a 0.5 s library both keep their own cadence.
        self.interval = gcd(*(max(1, round(rate * resource.config.interval)) for resource in active))
        self.warmup = min(round(rate * resource.config.warmup) for resource in active)
        self.samples = np.empty(0, dtype=np.float32)
        self.reset()

    def reset(self):
        self.engine.reset()
        self.next_query = self.warmup
        self.next_update = 0
        self.samples = self.samples[:0]
        self.received = 0
        self.origin = monotonic()
        self.presentation = RecognitionPresentation()

    def feed(self, samples):
        import numpy as np

        start = self.received - len(self.samples)
        self.samples = np.concatenate((self.samples, samples))
        self.received += len(samples)
        if self.received >= self.next_query:
            end = self.received - (self.received - self.next_query) % self.interval
            window = self.samples[max(0, end - start - self.window):end - start]
            self.engine.submit(window, self.rate, self.origin + end / self.rate, sample_end=end)
            self.next_query = end + self.interval
        self.samples = self.samples[-self.window - self.interval:]
        if self.received < self.next_update:
            return None
        self.next_update = self.received + self.rate // 10
        elapsed = self.origin + self.received / self.rate
        return self.presentation.update(normalize_snapshot(self.engine, elapsed), elapsed)

    def close(self):
        self.engine.close()
