"""Shared catalog, installation and channel selection for portable hosts."""

from dataclasses import replace
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from download_resources import download_archive
from install_resources import install
from radio_tuning import radio_config
from ui_language import text

WORKER = Path(__file__).parent


def releases():
    return json.loads((WORKER / "resources-release.json").read_text("utf-8"))["resources"]


def installed(root, release):
    folder = root / release["directory"]
    return (folder / "prepare-ready.txt").is_file() and (folder / release["database"]).is_file()


def install_release(root, release):
    if installed(root, release):
        return
    archive = release["pack"]
    root.mkdir(parents=True, exist_ok=True)
    required = archive["bytes"] + release["workingBytes"]
    if shutil.disk_usage(root).free < required:
        space = f"{required / 2**30:.1f} GiB"
        raise OSError(text(f"About {space} of free space is required.", f"需要约 {space} 可用空间。"))
    with TemporaryDirectory(prefix=f"{release['id']}-download-", dir=root) as temporary:
        download_archive(release, Path(temporary))
        install(Path(temporary), root, release["id"])


def load_selected(root, selected):
    from gamesub.resources import load_resources

    recipes = json.loads((WORKER / "resources-channels.json").read_text("utf-8"))
    templates = {row["id"]: row for row in recipes["resources"]}
    templates["radio"] = recipes["directRadio"]
    rows = []
    for release in releases():
        if release["id"] not in selected or not installed(root, release):
            continue
        row = templates[release["channel"]].copy()
        folder = root / release["directory"]
        for key in ("database", "index", "track_index", "templates", "spectral_templates",
                    "config", "conversations", "police_metadata", "references"):
            if key in row:
                row[key] = str(folder / row[key])
        if "subtitles" in row:
            row["subtitles"] = {language: str(folder / path) for language, path in row["subtitles"].items()}
        rows.append(row)
    if not rows:
        raise ValueError(text("Enable one downloaded library in Resources.", "请先在资源页启用一项已下载的字幕库。"))

    issues = []
    with TemporaryDirectory(prefix=".vicesub-listening-", dir=root) as work:
        manifest = Path(work) / "resources.json"
        manifest.write_text(json.dumps({"version": 1, "resources": rows}), "utf-8")
        resources = load_resources(manifest, issues=issues)
    return [replace(resource, config=radio_config(resource.config))
            if resource.id == "radio" else resource for resource in resources], issues
