#!/bin/zsh
cd "/Users/falaliwen/.gemini/antigravity/scratch/ai-daily-bark-pusher" || exit 1
if ! curl -sf http://127.0.0.1:8765/api/health >/dev/null 2>&1; then
  nohup /usr/bin/python3 server.py --host 127.0.0.1 --port 8765 >/tmp/ai-daily-bark-dashboard.log 2>&1 &
  sleep 1
fi
open "http://127.0.0.1:8765"
