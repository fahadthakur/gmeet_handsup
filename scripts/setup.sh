#!/usr/bin/env bash
# One-time setup: BlackHole audio driver, Python deps, and the Vosk model.
set -euo pipefail

cd "$(dirname "$0")/.."

MODEL="vosk-model-small-en-us-0.15"
MODEL_URL="https://alphacephei.com/vosk/models/${MODEL}.zip"

echo "==> Checking for BlackHole..."
if [ ! -d "/Library/Audio/Plug-Ins/HAL/BlackHole2ch.driver" ]; then
  if command -v brew >/dev/null; then
    echo "    Installing BlackHole 2ch via Homebrew (may prompt for password)..."
    brew install blackhole-2ch
  else
    echo "    Homebrew not found. Install BlackHole manually:"
    echo "    https://existential.audio/blackhole/"
  fi
else
  echo "    BlackHole driver already installed."
fi

# A freshly installed HAL driver isn't picked up until coreaudiod reloads.
if [ -d "/Library/Audio/Plug-Ins/HAL/BlackHole2ch.driver" ] &&
   ! system_profiler SPAudioDataType 2>/dev/null | grep -qi blackhole; then
  echo "    Restarting coreaudiod so macOS loads the driver (needs sudo)..."
  sudo killall coreaudiod || echo "    Could not restart; run 'sudo killall coreaudiod' manually."
fi

echo "==> Creating virtualenv and installing Python dependencies..."
if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
./.venv/bin/pip install --quiet --upgrade pip
./.venv/bin/pip install --quiet -r requirements.txt

echo "==> Downloading Vosk model (~40 MB)..."
mkdir -p models
if [ ! -d "models/${MODEL}" ]; then
  curl -L --progress-bar -o "models/${MODEL}.zip" "$MODEL_URL"
  unzip -q "models/${MODEL}.zip" -d models/
  rm "models/${MODEL}.zip"
else
  echo "    Model already present."
fi

cat <<'EOF'

Setup complete. Next steps (one-time, manual):

1. Audio MIDI Setup (/Applications/Utilities):
   - Click "+" -> "Create Multi-Output Device"
   - Check BOTH your headphones/speakers AND "BlackHole 2ch"
   - Set this Multi-Output Device as your system sound OUTPUT
     (you still hear everything; BlackHole gets a copy)

2. Grant permissions on first run (System Settings -> Privacy & Security):
   - Microphone        -> your terminal/Python (to read BlackHole)
   - Accessibility     -> your terminal/Python (to send the keystroke)
   - Automation        -> allow control of Google Chrome + System Events

Run it:
   ./.venv/bin/python -m handsup.main

EOF
