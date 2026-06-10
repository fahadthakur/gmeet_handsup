"""Configuration loading with sane defaults."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Config:
    trigger_phrases: list[str] = field(
        default_factory=lambda: ["hands", "hands up", "raise your hand", "raise hand"]
    )
    input_device: str = "BlackHole 2ch"
    model_path: str = "models/vosk-model-small-en-us-0.15"
    browser: str = "Google Chrome"
    # "keystroke" sends ⌃⌘H to the focused Meet tab (reliable, briefly steals
    # focus). "javascript" clicks the Raise-hand button without changing focus
    # but requires Chrome's "Allow JavaScript from Apple Events" to be enabled.
    trigger_method: str = "keystroke"
    trigger_on_partial: bool = True
    # Confusable words added to the recognizer grammar but never matched;
    # null/omitted means use the detector's built-in list.
    decoy_words: list[str] | None = None
    # Partial match must persist this many consecutive audio blocks (~50 ms
    # each) before triggering. Higher = fewer false positives, more latency.
    stable_blocks: int = 2
    # Phrases of <= short_phrase_max_words words must persist longer, giving
    # the decoder time to revise mis-decodes like "handsome" -> "hands up".
    short_phrase_blocks: int = 10
    short_phrase_max_words: int = 2
    min_confidence: float = 0.7
    cooldown_seconds: float = 8.0
    require_meet_tab: bool = True
    meet_poll_seconds: float = 3.0
    block_seconds: float = 0.05
    log_file: str = "~/Library/Logs/gmeet-handsup.log"

    @property
    def resolved_model_path(self) -> Path:
        p = Path(self.model_path).expanduser()
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def resolved_log_file(self) -> Path:
        return Path(os.path.expanduser(self.log_file))


def load_config(path: str | Path | None = None) -> Config:
    path = Path(path) if path else PROJECT_ROOT / "config.json"
    cfg = Config()
    if path.exists():
        data = json.loads(path.read_text())
        for key, value in data.items():
            if hasattr(cfg, key):
                setattr(cfg, key, value)
    return cfg
