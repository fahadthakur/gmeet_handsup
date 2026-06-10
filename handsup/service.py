"""The core service: audio -> keyword detection -> raise hand.

Two background threads:
  - the detection loop pulls audio chunks and feeds the recognizer
  - the Meet poller caches "is a Meet tab open" every few seconds, so the
    hot path never blocks on AppleScript
"""

import threading
import time
from typing import Callable

from .audio import AudioCapture
from .config import Config
from .detector import KeywordDetector
from .history import Detection, History
from .meet import MeetTab, find_meet_tab, raise_hand


class HandsUpService:
    def __init__(self, config: Config, on_detection: Callable[[Detection], None] | None = None):
        self.config = config
        self.on_detection = on_detection
        self.history = History(config.resolved_log_file)
        self.paused = False
        self._stop = threading.Event()
        self._meet_tab: MeetTab | None = None
        self._last_trigger = 0.0

        self.history.logger.info(
            "loading Vosk model from %s ...", config.resolved_model_path
        )
        self.detector = KeywordDetector(
            model_path=config.resolved_model_path,
            phrases=config.trigger_phrases,
            min_confidence=config.min_confidence,
            trigger_on_partial=config.trigger_on_partial,
            decoy_words=config.decoy_words,
            stable_blocks=config.stable_blocks,
            short_phrase_blocks=config.short_phrase_blocks,
            short_phrase_max_words=config.short_phrase_max_words,
        )
        self.audio = AudioCapture(config.input_device, config.block_seconds)
        self.history.logger.info(
            "listening on %r (phrases: %s)",
            config.input_device,
            ", ".join(self.detector.phrases),
        )

    # -- lifecycle ----------------------------------------------------------

    def start(self):
        self.audio.start()
        threading.Thread(target=self._poll_meet_loop, daemon=True).start()
        threading.Thread(target=self._detect_loop, daemon=True).start()

    def stop(self):
        self._stop.set()
        self.audio.stop()

    def run_forever(self):
        self.start()
        try:
            while not self._stop.is_set():
                time.sleep(0.5)
        except KeyboardInterrupt:
            self.stop()

    # -- internals ----------------------------------------------------------

    def _poll_meet_loop(self):
        while not self._stop.is_set():
            try:
                self._meet_tab = find_meet_tab(self.config.browser)
            except Exception as e:
                self.history.logger.warning("meet tab poll failed: %s", e)
                self._meet_tab = None
            self._stop.wait(self.config.meet_poll_seconds)

    def _detect_loop(self):
        while not self._stop.is_set():
            pcm = self.audio.read(timeout=0.5)
            if pcm is None or self.paused:
                continue
            phrase = self.detector.feed(pcm)
            if phrase:
                self._handle_match(phrase)

    def _handle_match(self, phrase: str):
        # Reset immediately so trailing audio of this utterance can't re-match.
        self.detector.reset()

        now = time.monotonic()
        if now - self._last_trigger < self.config.cooldown_seconds:
            det = self.history.record(phrase, False, "cooldown")
        elif self.config.require_meet_tab and self._meet_tab is None:
            det = self.history.record(phrase, False, "no Meet tab")
        else:
            tab = self._meet_tab or find_meet_tab(self.config.browser)
            try:
                raise_hand(self.config.browser, tab, self.config.trigger_method)
                self._last_trigger = now
                det = self.history.record(phrase, True)
            except Exception as e:
                det = self.history.record(phrase, False, f"trigger failed: {e}")

        if self.on_detection:
            self.on_detection(det)
