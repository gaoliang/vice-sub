"""In-process radio recognizer for native hosts using the pinned GameSub build."""

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from urllib.parse import urljoin
from urllib.request import urlopen

from install_resources import install


def radio_release():
    catalog = json.loads(Path(__file__).with_name("resources-release.json").read_text("utf-8"))
    return next(resource for resource in catalog["resources"] if resource["id"] == "radio")


def radio_path(directory):
    release = radio_release()
    return Path(directory) / release["directory"] / release["database"]


def install_radio(directory):
    directory = Path(directory)
    if radio_path(directory).is_file():
        return str(radio_path(directory))
    directory.mkdir(parents=True, exist_ok=True)
    release = radio_release()
    with TemporaryDirectory(prefix="radio-download-", dir=directory) as temporary:
        filename = release["pack"]["filename"]
        url = urljoin(release["baseURL"], filename)
        with urlopen(url, timeout=30) as response, (Path(temporary) / filename).open("wb") as archive:
            shutil.copyfileobj(response, archive, length=1024 * 1024)
        install(Path(temporary), directory, "radio")
    return str(radio_path(directory))


class RadioSession:
    def __init__(self, database, rate):
        import numpy as np
        from gamesub.config import Config
        from gamesub.fingerprint import Library, resample_audio
        from gamesub.live import Display, Engine
        from radio_tuning import radio_config

        self.config = radio_config(Config())
        self.rate = rate
        self.window = round(rate * self.config.window)
        self.interval = round(rate * self.config.interval)
        self.resample = resample_audio
        self.display = Display()
        self.library = Library(database, self.config, readonly=True)
        self.engine = Engine(self.library, self.display, speech_channel=True)
        self.samples = np.empty(0, dtype=np.float32)
        self.reset()

    def reset(self):
        self.engine.reset()
        self.samples = self.samples[:0]
        self.received = 0
        self.next_query = round(self.rate * self.config.warmup)

    def feed(self, samples):
        import numpy as np

        start = self.received - len(self.samples)
        self.samples = np.concatenate((self.samples, samples))
        self.received += len(samples)
        if self.received >= self.next_query:
            end = self.received - (self.received - self.next_query) % self.interval
            window = self.samples[max(0, end - start - self.window):end - start]
            self.engine.step(self.resample(window, self.rate, self.config.rate), end / self.rate)
            self.next_query = end + self.interval
        self.samples = self.samples[-self.window - self.interval:]
        return self.display.snapshot(self.received / self.rate)

    def pcm16(self, data):
        import numpy as np

        samples = np.asarray(data, dtype=np.int16).astype(np.float32) / 32768
        return json.dumps(self.feed(samples), ensure_ascii=False)

    def close(self):
        self.library.close()
