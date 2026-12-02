#!/bin/zsh
# Play the same clip through the speakers once per model; the Shure mic picks it up.
cd ~/repos/sermon-live-translate
for m in claude-sonnet-5-5 claude-opus-5-5; do
  kill $(lsof -ti :8765) $(pgrep -f "repos/sermon-live-translate/live-stt$") 2>/dev/null; sleep 3
  .venv/bin/python -u live_translate.py --model $m > test/ab_$m.log 2>&1 &
  sleep 6
  ls -t sessions/*.jsonl | head -1 > test/ab_$m.session
  date +%s > test/ab_$m.start
  afplay test/play5.mp3
  sleep 10
done
kill $(lsof -ti :8765) $(pgrep -f "repos/sermon-live-translate/live-stt$") 2>/dev/null
echo ALLDONE
