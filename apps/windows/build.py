"""Cross-package the Windows x64 app using official runtime and binary wheels."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from urllib.request import urlopen

APP = Path(__file__).resolve().parent
ROOT = APP.parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from prepare_worker import stage_worker

PYTHON_URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/20261201/"
              "cpython-3.12.16%2B20261201-x86_64-pc-windows-msvc-install_only_stripped.tar.gz")
PYTHON_SHA256 = "952f83b16f7e8023bac5e1c48dba9e4c1b9a14d63341eb5433c05869093acb97"


def archive_file(path, directory):
    if path is None:
        path = directory / "runtime.tar.gz"
        with urlopen(PYTHON_URL, timeout=60) as response, path.open("wb") as output:
            shutil.copyfileobj(response, output)
    with path.open("rb") as archive:
        if hashlib.file_digest(archive, "sha256").hexdigest() != PYTHON_SHA256:
            raise ValueError("Windows Python runtime checksum did not match")
    return path


def build(args):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="windows-package-", dir=output) as temporary:
        work = Path(temporary)
        app = work / "ViceSub"
        app.mkdir()
        shutil.copyfile(ROOT / "LICENSE", app / "LICENSE.txt")
        with tarfile.open(archive_file(args.runtime, work)) as archive:
            archive.extractall(app, filter="data")
        runtime = app / "Runtime"
        (app / "python").rename(runtime)
        pythonw = runtime / "pythonw.exe"
        if not pythonw.is_file() or not (runtime / "DLLs" / "_tkinter.pyd").is_file():
            raise FileNotFoundError("Windows Python runtime is incomplete")
        wheels = ["--no-index", "--find-links", str(args.wheels.resolve())] if args.wheels else []
        subprocess.run([
            sys.executable, "-m", "pip", "--isolated", "--disable-pip-version-check", "install", *wheels,
            "--only-binary=:all:", "--platform", "win_amd64", "--python-version", "3.12",
            "--implementation", "cp", "--abi", "cp312", "--no-compile",
            "--target", str(runtime / "Lib" / "site-packages"), "-r", str(APP / "requirements.txt"),
        ], check=True)
        worker = app / "App" / "Worker"
        stage_worker(worker, args.upstream)
        for filename in ("main.py", "dpi.py", "viewer.py"):
            shutil.copyfile(APP / filename, app / "App" / filename)
        web = app / "App" / "Web"
        shutil.copytree(ROOT / "apps/web", web)
        shutil.copyfile(ROOT / "core/server/companion.py", worker / "companion.py")
        if args.example:
            example = app / "App" / "Example"
            example.mkdir()
            for filename in ("preview.sqlite", "preview.wav"):
                shutil.copyfile(args.example / filename, example / filename)
            manifest = {"version": 1, "resources": [{"id": "radio", "database": "preview.sqlite", "priority": 10}]}
            (example / "resources.json").write_text(json.dumps(manifest), encoding="utf-8")
        icon = ROOT / "assets" / "ViceSub.ico"
        shutil.copyfile(icon, app / "App" / "ViceSub.ico")
        launcher = work / "launcher"
        launcher.mkdir()
        shutil.copyfile(APP / "main_windows.go", launcher / "main_windows.go")
        subprocess.run(["go", "run", "github.com/akavel/rsrc@v0.10.2", "-arch", "amd64",
                        "-ico", str(icon), "-manifest", str(APP / "ViceSub.manifest"),
                        "-o", str(launcher / "rsrc_windows_amd64.syso")],
                       check=True, cwd=launcher)
        subprocess.run(["go", "build", "-trimpath", "-ldflags=-H=windowsgui",
                        "-o", str(app / "ViceSub.exe"), "."],
                       cwd=launcher, env={**os.environ, "GO111MODULE": "off", "GOOS": "windows",
                                          "GOARCH": "amd64", "CGO_ENABLED": "0"}, check=True)
        print(shutil.make_archive(str(output / "ViceSub-Windows-x64"), "zip", work, app.name))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--runtime", type=Path)
    parser.add_argument("--upstream", type=Path)
    parser.add_argument("--wheels", type=Path)
    parser.add_argument("--example", type=Path, help="Include the original bilingual demo built by the macOS packager")
    build(parser.parse_args())
