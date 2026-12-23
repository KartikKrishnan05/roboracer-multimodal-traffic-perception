#!/bin/bash
# Check Claude's labels frame by frame. Works without internet (local server, local files).
#   ./check_claude.sh        then the browser opens http://127.0.0.1:8765 ; stop with Ctrl+C
# Shows only the frames Claude labelled (claude_pass/<seq>/done.json), test sets drive1 + cartrip2 first.
# Enter = frame is fine (saved as "ok"), fix boxes first if not (saved as "edited"). Saves go to
# ~/thesis-local/review/reviewed/<seq>.json and override Claude's boxes in export_review.py.
PY=/opt/homebrew/Caskroom/miniforge/base/envs/perception/bin/python
ROOT=~/thesis-local/review
cd "$(dirname "$0")" || exit 1
old=$(lsof -ti tcp:8765 -sTCP:LISTEN); [ -n "$old" ] && { echo "stopping old review server ($old)"; kill $old; sleep 1; }
B=$ROOT/backup_proposals/reviewed_$(date +%Y%m%d_%H%M%S); cp -r "$ROOT/reviewed" "$B" && echo "backup of reviewed/: $B"
(sleep 2; open http://127.0.0.1:8765) &
exec "$PY" review_server.py --root "$ROOT" --claude "$@"
