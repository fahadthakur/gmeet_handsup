"""Detection history: in-memory ring buffer for the menu bar + file log."""

import logging
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class Detection:
    timestamp: datetime
    phrase: str
    triggered: bool
    note: str = ""

    def label(self) -> str:
        mark = "✋" if self.triggered else "·"
        suffix = f" ({self.note})" if self.note else ""
        return f"{mark} {self.timestamp:%H:%M:%S}  \"{self.phrase}\"{suffix}"


class History:
    def __init__(self, log_file: Path, maxlen: int = 50):
        self._items: deque[Detection] = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self.log_file = log_file
        log_file.parent.mkdir(parents=True, exist_ok=True)
        self.logger = logging.getLogger("handsup")
        if not self.logger.handlers:
            self.logger.setLevel(logging.INFO)
            fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
            fh = logging.FileHandler(log_file)
            fh.setFormatter(fmt)
            sh = logging.StreamHandler()
            sh.setFormatter(fmt)
            self.logger.addHandler(fh)
            self.logger.addHandler(sh)

    def record(self, phrase: str, triggered: bool, note: str = "") -> Detection:
        det = Detection(datetime.now(), phrase, triggered, note)
        with self._lock:
            self._items.appendleft(det)
        status = "TRIGGERED" if triggered else "ignored"
        self.logger.info("detected %r -> %s %s", phrase, status, note)
        return det

    def recent(self, n: int = 10) -> list[Detection]:
        with self._lock:
            return list(self._items)[:n]
