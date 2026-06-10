"""Low-latency keyword spotting with Vosk.

Instead of free-form transcription, the recognizer is constrained to a grammar
of just the trigger phrases plus [unk]. Everything that isn't a trigger phrase
collapses into [unk], which makes matching faster, cheaper, and far less prone
to false positives than searching full transcripts.

Two extra defenses against the grammar's failure mode (acoustically similar
words snapping onto trigger phrases, e.g. "handsome" -> "hands"):

- Decoy words: confusable words are added to the grammar but never matched,
  so the decoder has a correct place to land instead of the nearest trigger.
- Partial stability: a phrase must survive consecutive partial updates before
  it counts. Long phrases (3+ words) are near-impossible to mis-decode and
  need only `stable_blocks` (~100 ms). Short phrases ("hands up") are exactly
  what "handsome" mis-decodes into, and the decoder only corrects itself once
  the *following* audio arrives — so they must hold for `short_phrase_blocks`
  (~300 ms), long enough for that revision to land.

Triggering on *partial* results shaves 300-700 ms off the reaction time
because Vosk emits partials as soon as the words are stable, without waiting
for the end-of-utterance silence.
"""

import json

from vosk import KaldiRecognizer, Model, SetLogLevel

SetLogLevel(-1)  # silence Kaldi's startup spam

SAMPLE_RATE = 16000

DEFAULT_DECOYS = [
    "handsome", "hand", "handle", "stand", "stand up", "understand",
    "thousand", "second hand", "on the other hand", "beforehand",
    "abandoned", "raisin", "razor", "rise", "praise", "phrase",
]


class KeywordDetector:
    def __init__(
        self,
        model_path: str,
        phrases: list[str],
        min_confidence: float = 0.7,
        trigger_on_partial: bool = True,
        decoy_words: list[str] | None = None,
        stable_blocks: int = 2,
        short_phrase_blocks: int = 6,
        short_phrase_max_words: int = 2,
    ):
        self.phrases = sorted({p.lower().strip() for p in phrases}, key=len, reverse=True)
        self.min_confidence = min_confidence
        self.trigger_on_partial = trigger_on_partial
        self.stable_blocks = max(1, stable_blocks)
        self.short_phrase_blocks = max(self.stable_blocks, short_phrase_blocks)
        self.short_phrase_max_words = short_phrase_max_words
        decoys = DEFAULT_DECOYS if decoy_words is None else decoy_words
        decoys = [d for d in decoys if d not in self.phrases]
        grammar = json.dumps(self.phrases + decoys + ["[unk]"])
        self._model = Model(str(model_path))
        self._rec = KaldiRecognizer(self._model, SAMPLE_RATE, grammar)
        self._rec.SetWords(True)
        self._pending: str | None = None
        self._pending_count = 0

    def feed(self, pcm: bytes) -> str | None:
        """Feed a chunk of 16 kHz mono int16 PCM. Returns the matched phrase or None."""
        if self._rec.AcceptWaveform(pcm):
            result = json.loads(self._rec.Result())
            self._pending, self._pending_count = None, 0
            return self._match_final(result)
        if self.trigger_on_partial:
            partial = json.loads(self._rec.PartialResult()).get("partial", "")
            return self._stable_partial_match(partial)
        return None

    def reset(self):
        """Flush recognizer state so the same utterance can't re-trigger."""
        self._rec.Reset()
        self._pending, self._pending_count = None, 0

    def _stable_partial_match(self, partial: str) -> str | None:
        phrase = self._match_text(partial)
        if phrase is None:
            self._pending, self._pending_count = None, 0
            return None
        if phrase == self._pending or (self._pending and self._pending in phrase):
            # Growing into a longer phrase ("hands" -> "hands up") keeps the
            # streak; a revision to an unrelated phrase restarts it.
            self._pending_count += 1
        else:
            self._pending_count = 1
        self._pending = phrase
        needed = (
            self.stable_blocks
            if len(phrase.split()) > self.short_phrase_max_words
            else self.short_phrase_blocks
        )
        if self._pending_count >= needed:
            return phrase
        return None

    def _match_text(self, text: str) -> str | None:
        text = f" {text.lower()} "
        for phrase in self.phrases:
            if f" {phrase} " in text or text.strip().endswith(phrase):
                return phrase
        return None

    def _match_final(self, result: dict) -> str | None:
        phrase = self._match_text(result.get("text", ""))
        if phrase is None:
            return None
        # Final results carry per-word confidence; gate on the average over
        # the words that belong to the matched phrase.
        words = [w for w in result.get("result", []) if w["word"] in phrase.split()]
        if words:
            avg_conf = sum(w["conf"] for w in words) / len(words)
            if avg_conf < self.min_confidence:
                return None
        return phrase
