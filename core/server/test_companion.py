import http.client
import json
from pathlib import Path
from threading import Thread
import unittest

from companion import ASSETS, Companion, Server


class ViewerProtocolTest(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.companion = Companion(lambda **event: self.events.append(event))
        web = Path(__file__).resolve().parents[2] / "apps" / "web"
        assets = {url: (mime, (web / name).read_bytes()) for url, (name, mime) in ASSETS.items()}
        self.server = Server(("127.0.0.1", 0), self.companion, assets)
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, paired=True):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=2)
        headers = {"Authorization": f"Bearer {self.companion.token}"} if paired else {}
        try:
            connection.request(method, path, headers=headers)
            response = connection.getresponse()
            body = response.read()
            return response.status, body, response.headers
        finally:
            connection.close()

    def host_state(self, phase, source="none", **details):
        self.companion.read_host(dict(type="state", state=dict(phase=phase, source=source, canListen=True, **details)))

    def test_static_viewer_and_protected_api(self):
        status, body, headers = self.request("GET", "/", paired=False)
        self.assertEqual(status, 200)
        self.assertIn(b"ViceSub", body)
        self.assertIn("microphone=()", headers["Permissions-Policy"])
        self.assertEqual(self.request("GET", "/api/state", paired=False)[0], 401)
        self.assertEqual(self.request("POST", "/api/listen", paired=False)[0], 401)
        self.assertEqual(self.request("POST", "/api/audio")[0], 404)
        self.assertEqual(self.events, [])

    def test_start_mirror_and_stop(self):
        self.assertEqual(self.request("POST", "/api/listen")[0], 409)
        self.host_state("idle")
        self.assertEqual(self.request("POST", "/api/listen")[0], 202)
        self.assertEqual(self.events[0]["action"], "start")
        self.assertEqual(self.request("POST", "/api/listen")[0], 409)
        self.host_state("listening", "mac", captions=[{"source_text": "Welcome."}],
                        song={"title": "Players", "artist": "Coi Leray"})
        self.companion.read_host(dict(type="ack", request=self.events[0]["request"]))
        status, body, _ = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        snapshot = json.loads(body)
        self.assertEqual(snapshot["captions"][0]["source_text"], "Welcome.")
        self.assertEqual(snapshot["song"]["title"], "Players")
        self.assertFalse(snapshot["pending"])
        self.assertEqual(self.request("POST", "/api/stop")[0], 202)
        self.assertEqual(self.events[1]["action"], "stop")

    def test_web_controls_do_not_interrupt_file_replay(self):
        self.host_state("listening", "recording")
        self.assertEqual(self.request("POST", "/api/listen")[0], 409)
        self.assertEqual(self.request("POST", "/api/stop")[0], 409)
        self.assertEqual(self.events, [])

    def test_windows_capture_can_be_stopped_from_the_viewer(self):
        self.host_state("listening", "windows")
        self.assertEqual(self.request("POST", "/api/stop")[0], 202)
        self.assertEqual(self.events[0]["action"], "stop")


if __name__ == "__main__":
    unittest.main()
