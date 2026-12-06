"""Manage Android-ready libraries and adapt Java's PCM and JSON types."""

import json
import os
from pathlib import Path

from portable_session import PortableSession, accelerate_radio
from resource_store import install_release, installed, load_selected, releases


SUPPORTED = {"radio", "music", "npc"}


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
    release = next(row for row in releases() if row["id"] == resource_id)
    install_release(Path(directory), release)


class ResourceSession(PortableSession):
    def __init__(self, directory, selected_json, rate, language="en"):
        select_language(language)
        selected = set(json.loads(selected_json)) & SUPPORTED
        resources, issues = load_selected(Path(directory), selected)
        resources = [accelerate_radio(resource, "android-postings-v1") if resource.id == "radio" else resource
                     for resource in resources]
        super().__init__(resources, issues, rate)

    def unavailable(self):
        return json.dumps(self.missing)


    def pcm16(self, data):
        import numpy as np

        samples = np.asarray(data, dtype=np.int16).astype(np.float32) / 32768
        snapshot = self.feed(samples)
        return json.dumps(snapshot, ensure_ascii=False) if snapshot is not None else ""
