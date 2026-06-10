# ✋ gmeet-handsup

A lightweight macOS background service that listens to the audio of your
Google Meet call and **automatically raises your hand** when another
participant says a trigger phrase like *"hands"* or *"raise your hand"*.

100% local/offline. No cloud APIs, no audio leaves your machine.

```
Meet audio ──► BlackHole loopback ──► 16 kHz PCM ──► Vosk keyword spotter
                (system output copy)                        │ match (~150 ms)
                                                            ▼
Chrome ◄── AppleScript: focus Meet tab + ⌃⌘H  ◄── cooldown / Meet-tab guard
```

## How it works

| Stage | Choice | Why |
|---|---|---|
| Audio capture | [BlackHole](https://existential.audio/blackhole/) loopback driver + Multi-Output Device | Captures what you *hear* (other participants), not your mic. Works with headphones because the Multi-Output Device feeds your headphones **and** BlackHole simultaneously. |
| Recognition | [Vosk](https://alphacephei.com/vosk/) small English model, **grammar-constrained keyword spotting** | The recognizer's vocabulary is restricted to the trigger phrases + `[unk]`. This is dramatically faster, cheaper, and less false-positive-prone than full speech-to-text. Triggers on *partial* results, before the speaker even finishes the sentence. |
| Meet detection | AppleScript tab enumeration (cached, polled every 3 s) | Only fires when a real meeting URL (`meet.google.com/xxx-xxxx-xxx`) is open in your browser. |
| Raise hand | AppleScript: focus the Meet tab, send **⌃⌘H** (Meet's native shortcut) | Most reliable path. An alternative no-focus-steal JavaScript click method is included (see [Trigger methods](#trigger-methods)). |
| UI | [rumps](https://github.com/jaredks/rumps) menu bar icon | Pause/resume, last-10 detection history, open log. Runs headless with `--no-ui`. |

### Keyword spotting vs. full speech-to-text

Full STT (e.g. Whisper) transcribes everything, which costs CPU, adds 1–3 s of
buffering latency, and gives the matcher endless opportunities to mis-hear.
Grammar-constrained KWS only has to answer *"was that one of my 3 phrases?"* —
Vosk emits a stable partial result within ~100–200 ms of the word being
spoken, and everything else collapses into `[unk]`. For a fixed trigger
vocabulary, KWS wins on every axis that matters here.

### Latency budget

| Stage | Typical |
|---|---|
| Audio block (configurable `block_seconds`) | 50 ms |
| Vosk partial-result match + stability window | 150–500 ms |
| AppleScript keystroke (fast path, Meet tab frontmost) | ~100 ms |
| **Total: phrase spoken → hand up** | **~300–650 ms** |

Multi-word phrases ("raise your hand") ride the fast partial path; 1–2 word
phrases ("hands up") carry an extra ~500 ms confirmation window because they
are acoustically confusable (see false-positive defenses below). Heavy accents
may fall back to end-of-utterance recognition, adding ~0.5 s.

## Setup

### 1. Install

```bash
git clone <this repo> && cd gmeet_handsup
./scripts/setup.sh
```

The script installs BlackHole (via Homebrew), creates a virtualenv, installs
Python deps, and downloads the ~40 MB Vosk model.

### 2. Route Meet audio into BlackHole (one-time)

1. Open **Audio MIDI Setup** (`/Applications/Utilities`).
2. Click **+** → **Create Multi-Output Device**.
3. Check **both** your headphones/speakers **and** *BlackHole 2ch*.
   Tip: set your real output as the "primary" (drift-correction master).
4. Set this Multi-Output Device as the system **output** (Sound settings, or
   Option-click the menu bar volume icon).

You still hear everything normally — BlackHole just gets a copy, which this
service reads as an *input* device. Caveat: macOS volume keys don't adjust
multi-output devices; control volume on the headphones/primary device.

### 3. Grant permissions (first run prompts for each)

| Permission | Why | Where |
|---|---|---|
| Microphone | Reading the BlackHole input stream | Privacy & Security → Microphone → your terminal |
| Accessibility | Sending the ⌃⌘H keystroke via System Events | Privacy & Security → Accessibility |
| Automation | Enumerating tabs / controlling Chrome | Privacy & Security → Automation |

### 4. Run

```bash
./.venv/bin/python -m handsup.main                 # menu bar app (✋ icon)
./.venv/bin/python -m handsup.main --no-ui         # headless
./.venv/bin/python -m handsup.main --list-devices  # verify BlackHole is visible
./.venv/bin/python -m handsup.main --test-trigger  # raise hand once (permission check)
```

Join a Meet, have someone say **"hands"** — your hand goes up.

To run at login, see [scripts/com.user.gmeet-handsup.plist](scripts/com.user.gmeet-handsup.plist).

## Configuration ([config.json](config.json))

```jsonc
{
  "trigger_phrases": ["hands up", "raise your hand", "..."],
  "input_device": "BlackHole 2ch",   // substring match on device name
  "browser": "Google Chrome",        // or "Brave Browser", "Microsoft Edge", "Arc"
  "trigger_method": "keystroke",     // or "javascript" (see below)
  "trigger_on_partial": true,        // fastest; set false to wait for finals + confidence
  "stable_blocks": 2,                // partial must persist N x 50 ms blocks (3+ word phrases)
  "short_phrase_blocks": 4,          // same, for 1-2 word phrases; raise to 10 for caution
  "decoy_words": null,               // null = built-in list (handsome, stand up, ...)
  "min_confidence": 0.7,             // word confidence gate (final results only)
  "cooldown_seconds": 8.0,           // ⌃⌘H toggles! cooldown prevents lowering the hand
  "require_meet_tab": true,          // never fire unless a real meeting is open
  "block_seconds": 0.05,             // audio chunk size; smaller = lower latency
  "log_file": "~/Library/Logs/gmeet-handsup.log"
}
```

### Trigger methods

- **`keystroke`** (default): focuses the Meet tab and sends ⌃⌘H. Reliable and
  immune to Meet DOM changes, but briefly steals focus from whatever you were
  doing.
- **`javascript`**: clicks the *Raise hand* button via AppleScript JS
  injection — no focus change. Requires enabling
  **View → Developer → Allow JavaScript from Apple Events** in Chrome, and can
  break if Google renames the button's `aria-label`.

## False-positive defenses

1. **Grammar constraint** — the recognizer literally cannot output words other
   than your phrases; near-misses become `[unk]`.
2. **Decoy words** — confusable words ("handsome", "stand up", "understand",
   "thousand"…) are added to the grammar but never trigger, so the decoder has
   a correct place to land instead of snapping to the nearest trigger phrase.
   Extend via `decoy_words` in config.
3. **Stability windows** — a phrase must persist across consecutive partial
   results before firing: ~100 ms (`stable_blocks`) for 3+ word phrases,
   ~500 ms (`short_phrase_blocks`) for 1–2 word phrases like "hands up",
   which is exactly what "handsome" briefly mis-decodes into. The extra time
   lets the decoder hear the following audio and revise.
4. **Meet-tab guard** — no real meeting open → detections are logged but never fired.
5. **Cooldown** — one trigger per `cooldown_seconds`; also prevents the toggle
   shortcut from immediately *lowering* your hand.
6. **Recognizer reset** after each match, so one utterance can't double-fire.
7. **Confidence gate** on final results (`min_confidence`).
8. Prefer **multi-word phrases** ("raise your hand") over single short words
   ("hands") if you experience false triggers — longer phrases are far more
   discriminative *and* fire faster (shorter stability window).

## Tuning for speed and accents

Measured with a 17-case suite of synthesized speech (fast 300–360 wpm,
Indian/British/Australian/Irish voices, and confusable negatives): 9/9
trigger phrases detected, 7/8 negatives correctly ignored.

- **Fast talkers**: covered by the phrase variants ("hands up", "hand up", …)
  — the decoder locks onto an exact phrase more easily than a fragment. Add
  the exact wording your colleagues actually use to `trigger_phrases`.
- **Accents**: the bundled `vosk-model-small-en-us-0.15` handles most accents
  via end-of-utterance results (~0.5 s slower than the instant partial path).
  Two upgrades, both drop-in via `model_path`:
  - [`vosk-model-en-us-0.22-lgraph`](https://alphacephei.com/vosk/models)
    (128 MB) — stronger acoustic model, better accent recall.
  - [`vosk-model-small-en-in-0.4`](https://alphacephei.com/vosk/models)
    (36 MB) — purpose-built for Indian English.
- **Latency knobs**: `block_seconds` (0.05 = 50 ms audio chunks),
  `stable_blocks` / `short_phrase_blocks` (stability vs. speed), and the
  trigger fast path — when the Meet tab is already frontmost, the keystroke
  is posted directly as a CGEvent (~5 ms) instead of via AppleScript.
- **Racing humans** (yes, really): add the *prefix* of the announcement as its
  own trigger — e.g. `"put your hands"` fires before "...up" is even spoken,
  which no human reflex can beat. The shipped config is race-tuned
  (`short_phrase_blocks: 4`, ~200 ms hold on "hands up"); the known cost is
  that "handsome and..." can occasionally raise your hand, and prefix triggers
  also fire on e.g. "put your hands together". Set `short_phrase_blocks: 10`
  and remove the prefix triggers for conservative behavior.

## Detection history & logs

- Menu bar → **Recent detections** shows the last 10 events, including ones
  that were suppressed (cooldown / no Meet tab) and why.
- Everything is appended to `~/Library/Logs/gmeet-handsup.log`.

## Limitations & edge cases

- **The shortcut toggles.** If your hand is already up, a trigger lowers it.
  The service can't read Meet's current hand state (would require a Chrome
  extension); the cooldown is the mitigation.
- **All system audio is monitored**, not just Meet — BlackHole sees a copy of
  everything you play. A YouTube video saying "raise your hand" while a Meet
  tab is open *will* trigger. Mitigations: pause via the menu bar, or keep
  `require_meet_tab` on so it at least never fires outside meetings.
- **Multi-Output Device quirks**: volume keys stop working for the combined
  device; some apps misbehave if the sample rates of the sub-devices differ
  (set both to 48 kHz in Audio MIDI Setup).
- **Focus steal** with the default keystroke method (~200 ms). Use the
  `javascript` method to avoid it.
- **English-only** with the bundled model; Vosk has models for ~20 other
  languages — drop one in `models/` and update `model_path`.
- **One meeting at a time** — the first matching tab wins.
- **Accents / crosstalk**: heavy accents or several people talking at once can
  miss; partial-result triggering trades a little accuracy for speed.
- **Meet UI changes** can break the `javascript` method (the keystroke method
  only depends on the documented ⌃⌘H shortcut).
- Browsers without Chrome's AppleScript dictionary (Safari, Firefox) are not
  supported.

## Project layout

```
handsup/
  main.py      CLI entry + menu bar app
  service.py   wiring: audio → detector → trigger, threads, cooldown
  audio.py     BlackHole capture, mono mixdown, 16 kHz resample
  detector.py  Vosk grammar-constrained keyword spotting
  meet.py      AppleScript: find Meet tab, raise hand (keystroke / JS)
  history.py   ring-buffer history + file logging
  config.py    config.json loading
scripts/
  setup.sh     BlackHole + venv + Vosk model download
  com.user.gmeet-handsup.plist   run-at-login LaunchAgent template
```

## License

[MIT](LICENSE)
