"""Install the pinned GameSub release from downloaded ZIPs into a local data folder."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import stat
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from ui_language import text


def event(phase, **data):
    print(json.dumps({"phase": phase, **data}, ensure_ascii=False), flush=True)


def install(archives, destination, profile):
    catalog = json.loads(Path(__file__).with_name("resources-release.json").read_text("utf-8"))
    if profile == "four":
        release = catalog["legacy"]
        packs = [release["radioPack"], *(item["pack"] for item in catalog["resources"] if item["id"] != "radio")]
    else:
        release = next(item for item in catalog["resources"] if item["id"] == profile)
        packs = [release["pack"]]
    final = destination / release["directory"]
    database = release["database"]
    if (final / database).is_file() and (final / "prepare-ready.txt").is_file():
        event("finished", path=str(final / database))
        return
    if final.exists():
        raise FileExistsError(text(f"A resource folder already exists at {final}.", f"已有同名资源目录。请检查 {final}"))
    destination.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(prefix=".gamesub-install-", dir=destination) as temporary:
        staging = Path(temporary)
        for item in packs:
            archive = archives / item["filename"]
            event("verifying", title=item["title"])
            digest = hashlib.sha256()
            with archive.open("rb") as stream:
                while block := stream.read(1024 * 1024):
                    digest.update(block)
            if digest.hexdigest() != item["sha256"]:
                event("invalid_archive", filename=archive.name)
                raise ValueError(text("The checksum did not match. Download this resource again.",
                                      f"{item['title']}校验失败，请重新下载这一项。"))

            event("extracting", title=item["title"])
            with ZipFile(archive) as pack:
                entries = [pack.getinfo(f"GameSub/{database}")] if profile == "radio" else pack.infolist()
                for entry in entries:
                    path = PurePosixPath(entry.filename)
                    if path.parts[:1] != ("GameSub",) or ".." in path.parts or stat.S_ISLNK(entry.external_attr >> 16):
                        raise ValueError(text(f"Invalid resource path {entry.filename}.", f"无效的资源路径 {entry.filename}。"))
                    target = staging.joinpath(*path.parts)
                    if entry.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with pack.open(entry) as source, target.open("xb") as output:
                            shutil.copyfileobj(source, output, length=1024 * 1024)

        unpacked = staging / "GameSub"
        if profile in ("police", "four"):
            from gamesub.prepare_resources import prepare

            event("preparing")
            prepare(unpacked)
        else:
            if not (unpacked / database).is_file():
                raise ValueError(text(f"The archive is missing {database}.", f"资源包中缺少 {database}。"))
            (unpacked / "prepare-ready.txt").write_text(release["version"] + "\n", "utf-8")
        # Rename on the same disk, and make the prepared manifest visible only now.
        unpacked.rename(final)
    event("finished", path=str(final / database))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archives", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--profile", choices=("radio", "music", "npc", "police", "four"), default="four")
    args = parser.parse_args()
    try:
        install(args.archives, args.destination, args.profile)
    except Exception as error:
        event("error", message=str(error) or type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
