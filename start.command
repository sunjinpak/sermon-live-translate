#!/bin/zsh
# Double-click to start live sermon captions (microphone). Optional: drag a manuscript .txt onto Terminal after the command.
cd "$(dirname "$0")"
(sleep 2; open "http://localhost:8765") &
.venv/bin/python live_translate.py "$@"
