"""Stage the pinned GameSub Python worker for the portable builds."""

import argparse
import hashlib
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
URL = "https://codeload.github.com/liusihang/Veyra-LocalizationPlus/tar.gz/refs/tags/localizationplus-db-2026.12.06"
SHA256 = "aa96e6adc0b3eb9150f482863593af1d8fb2190d30d780e29e44368656dd5622"
SOURCE = ("scripts", "gamesub", "python", "gamesub")


def stage_worker(destination, archive=None):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    core = ROOT / "core" / "recognition"
    with TemporaryDirectory(prefix="vicesub-upstream-") as work:
        scratch = Path(work)
        if archive is None:
            archive = scratch / "upstream.tgz"
            with urlopen(URL, timeout=60) as response, archive.open("wb") as stream:
                shutil.copyfileobj(response, stream)
        digest = hashlib.sha256()
        with Path(archive).open("rb") as stream:
            while data := stream.read(1024 * 1024):
                digest.update(data)
        if digest.hexdigest() != SHA256:
            raise ValueError("GameSub source checksum did not match")

        with tarfile.open(archive) as upstream:
            for member in upstream:
                parts = PurePosixPath(member.name).parts[1:]
                if not member.isfile() or any(part in ("..", "/") or "\\" in part for part in parts):
                    continue
                if parts[:len(SOURCE)] == SOURCE:
                    target = scratch.joinpath(*parts[3:])
                elif parts == ("LICENSE",):
                    target = scratch / "GameSub-GPL-3.0.txt"
                else:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with upstream.extractfile(member) as source, target.open("wb") as stream:
                    shutil.copyfileobj(source, stream)

        for patch in sorted((core / "gamesub-patches").glob("*.patch")):
            subprocess.run(["git", "apply", "--no-index", str(patch)], check=True, cwd=scratch)
        shutil.copytree(scratch / "gamesub", destination / "gamesub", dirs_exist_ok=True)
        shutil.copyfile(scratch / "GameSub-GPL-3.0.txt", destination / "GameSub-GPL-3.0.txt")
    for source in (*core.glob("*.py"), *core.glob("*.json")):
        shutil.copyfile(source, destination / source.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    stage_worker(args.destination, args.archive)
