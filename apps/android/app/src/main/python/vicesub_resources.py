"""Manage Android-ready subtitle libraries and recognize local PCM."""

from dataclasses import replace
import hashlib
import json
from math import gcd
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.parse import urljoin
from urllib.request import urlopen
import warnings

from bridge import RecognitionPresentation, normalize_snapshot, resource_status
from install_resources import install
from radio_tuning import radio_config

WORKER = Path(__file__).parent
SUPPORTED = {"radio", "music", "npc"}
RADIO_INDEX_WORK_BYTES = 140 * 1024 * 1024


def releases():
    return json.loads((WORKER / "resources-release.json").read_text("utf-8"))["resources"]


def installed(root, release):
    folder = root / release["directory"]
    return (folder / "prepare-ready.txt").is_file() and (folder / release["database"]).is_file()


def catalog(directory):
    root = Path(directory)
    return json.dumps([dict(id=row["id"], bytes=row["pack"]["bytes"],
                            supported=row["id"] in SUPPORTED, installed=installed(root, row))
                       for row in releases()])


def select_language(language):
    os.environ["VICESUB_UI_LANGUAGE"] = "zh-Hans" if language in ("zh", "zh-Hans") else "en"


def download(directory, resource_id, language="en"):
    select_language(language)
    if resource_id not in SUPPORTED:
        raise ValueError("This library is not available on Android")
    root = Path(directory)
    release = next(row for row in releases() if row["id"] == resource_id)
    if installed(root, release):
        return
    archive = release["pack"]
    root.mkdir(parents=True, exist_ok=True)
    required = archive["bytes"] + release["workingBytes"]
    if shutil.disk_usage(root).free < required:
        from ui_language import text
        space = f"{required / 10**6:.0f} MB"
        raise OSError(text(f"About {space} of free space is required.", f"需要约 {space} 可用空间。"))
    with TemporaryDirectory(prefix=f"{resource_id}-download-", dir=root) as temporary:
        filename = archive["filename"]
        url = urljoin(release["baseURL"], filename)
        with urlopen(url, timeout=30) as response, (Path(temporary) / filename).open("wb") as output:
            shutil.copyfileobj(response, output, length=1024 * 1024)
        install(Path(temporary), root, resource_id)


def load_selected(directory, selected):
    from gamesub.resources import load_resources

    root = Path(directory)
    recipes = json.loads((WORKER / "resources-channels.json").read_text("utf-8"))
    templates = {row["id"]: row for row in recipes["resources"]}
    templates["radio"] = recipes["directRadio"]
    rows = []
    for release in releases():
        rid = release["id"]
        if rid not in selected or rid not in SUPPORTED or not installed(root, release):
            continue
        row = templates[rid].copy()
        folder = root / release["directory"]
        for key in ("database", "index", "config", "conversations"):
            if key in row:
                row[key] = str(folder / row[key])
        if "subtitles" in row:
            row["subtitles"] = {language: str(folder / path) for language, path in row["subtitles"].items()}
        rows.append(row)
    if not rows:
        from ui_language import text
        raise ValueError(text("Enable one downloaded library in Resources.", "请先在资源页启用一项已下载的字幕库。"))

    issues = []
    with TemporaryDirectory(prefix=".vicesub-listening-", dir=root) as work:
        manifest = Path(work) / "resources.json"
        manifest.write_text(json.dumps({"version": 1, "resources": rows}), "utf-8")
        resources = load_resources(manifest, issues=issues)
    resources = [replace(resource, config=radio_config(resource.config))
                 if resource.id == "radio" else resource for resource in resources]
    return resources, issues


def accelerate_radio(resource):
    from gamesub.compact_postings import CompactPostings, build

    folder = resource.database.parent
    index = folder / "android-postings-v1"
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


class ResourceSession:
    def __init__(self, directory, selected_json, rate, language="en"):
        import numpy as np
        from gamesub.multi import MultiEngine
        from ui_language import text

        select_language(language)
        resources, issues = load_selected(directory, set(json.loads(selected_json)))
        if not resources:
            raise ValueError(text("Could not open the selected libraries.", "无法打开已选字幕库。"))
        resources = [accelerate_radio(resource) if resource.id == "radio" else resource
                     for resource in resources]
        self.engine = MultiEngine(resources, priority_verify=False)
        try:
            deadline = monotonic() + 60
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
        self.next_query = min(round(rate * resource.config.warmup) for resource in active)
        self.next_update = 0
        self.samples = np.empty(0, dtype=np.float32)
        self.received = 0
        self.origin = monotonic()
        self.presentation = RecognitionPresentation()

    def unavailable(self):
        return json.dumps(self.missing)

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

    def pcm16(self, data):
        import numpy as np

        samples = np.asarray(data, dtype=np.int16).astype(np.float32) / 32768
        snapshot = self.feed(samples)
        return json.dumps(snapshot, ensure_ascii=False) if snapshot is not None else ""

    def close(self):
        self.engine.close()
