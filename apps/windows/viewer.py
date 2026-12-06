"""Windows host for the same LAN companion used by macOS."""

from ipaddress import IPv4Address
from pathlib import Path
import socket
from threading import Thread

from companion import ASSETS, Companion, Server


def addresses():
    options = set()
    try:
        for *_, address in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            options.add(address[0])
    except OSError:
        pass
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
        try:
            route.connect(("192.0.2.1", 80))
            options.add(route.getsockname()[0])
        except OSError:
            pass
    return sorted(address for address in options
                  if not IPv4Address(address).is_loopback and not IPv4Address(address).is_unspecified)


class Viewer:
    def __init__(self, address, port, control):
        address = IPv4Address(address)
        if address.is_unspecified or not 0 < port <= 65535:
            raise ValueError("Choose a specific IPv4 address and a port from 1 to 65535.")
        root = Path(__file__).with_name("Web")
        assets = {path: (mime, (root / filename).read_bytes())
                  for path, (filename, mime) in ASSETS.items()}
        self.companion = Companion(control)
        self.server = Server((str(address), port), self.companion, assets)
        self.link = f"http://{address}:{self.server.server_port}/#key={self.companion.token}"
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": .15}, daemon=True)
        self.thread.start()

    def update(self, phase, source, available, state):
        caption_fields = ("channel", "source_kind", "source_text", "translated_text", "title")
        song_fields = ("title", "artist", "reacquiring")
        captions = [{key: row[key] for key in caption_fields if key in row}
                    for row in state.get("captions", [])[:3]]
        song = state.get("now_playing")
        self.companion.read_host({"type": "state", "state": {
            "phase": phase,
            "source": source,
            "canListen": available,
            "captions": captions,
            "matched": state.get("state") == "LOCKED",
            "radio": bool(state.get("radio_match")),
            "song": {key: song[key] for key in song_fields if key in song} if song else None,
        }})

    def acknowledge(self, request):
        self.companion.read_host({"type": "ack", "request": request})

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
