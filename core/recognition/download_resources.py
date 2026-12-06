"""Fetch and verify a pinned resource archive from its ordered GitHub sources."""

import hashlib
from http.client import HTTPException
from urllib.parse import urljoin
from urllib.request import urlopen

from ui_language import text


def download_archive(release, directory):
    pack = release["pack"]
    archive = directory / pack["filename"]
    partial = archive.with_suffix(".zip.part")
    failures = []
    for base_url in (release["baseURL"], *release.get("mirrorBaseURLs", ())):
        checksum = hashlib.sha256()
        size = 0
        try:
            with urlopen(urljoin(base_url, pack["filename"]), timeout=30) as response, partial.open("wb") as output:
                while block := response.read(1024 * 1024):
                    size += len(block)
                    if size > pack["bytes"]:
                        break
                    checksum.update(block)
                    output.write(block)
            if size != pack["bytes"] or checksum.hexdigest() != pack["sha256"]:
                raise ValueError(text("Resource archive size or checksum did not match.",
                                      "资源包大小或 SHA-256 校验不一致。"))
            partial.replace(archive)
            return
        except (OSError, HTTPException, ValueError) as error:
            failures.append(str(error))
        finally:
            partial.unlink(missing_ok=True)
    heading = text("Unable to download a verified resource archive.", "无法下载通过校验的资源包。")
    raise OSError("\n".join((heading, *failures)))
