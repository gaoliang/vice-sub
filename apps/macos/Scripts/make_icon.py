"""Convert the shared transparent PNG to the Mac's ICNS resource."""

from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

source, output = map(Path, sys.argv[1:])
sizes = {b"icp4": 16, b"icp5": 32, b"icp6": 64, b"ic07": 128,
         b"ic08": 256, b"ic09": 512, b"ic10": 1024}
chunks = bytearray()
with TemporaryDirectory(prefix="vicesub-icon-") as temporary:
    for kind, size in sizes.items():
        path = Path(temporary) / f"{size}.png"
        subprocess.run(["/usr/bin/sips", "-z", str(size), str(size), str(source),
                        "--out", str(path)], check=True, stdout=subprocess.DEVNULL)
        png = path.read_bytes()
        chunks.extend(struct.pack(">4sI", kind, len(png) + 8))
        chunks.extend(png)
output.write_bytes(struct.pack(">4sI", b"icns", len(chunks) + 8) + chunks)
