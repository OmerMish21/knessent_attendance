#!/usr/bin/env bash
# Rebuild the dashboard from the latest collected data.
#   dashboard/refresh.sh              fetch the presence-data branch and build dashboard/dist/
#   dashboard/refresh.sh --published  after publishing that build: record it in the fetch log
set -euo pipefail
cd "$(dirname "$0")/.."
if [ "${1:-}" = "--published" ]; then
  until=$(python3 -c 'import json; print(json.load(open("dashboard/dist/data.json"))["last_poll"])')
  gh api -X POST repos/OmerMish21/knessent_attendance/actions/workflows/actions.yml/dispatches \
    -f ref=main -f "inputs[dashboard_until]=$until"
  echo "recorded: dashboard shows presence until $until"
  exit
fi
git fetch -q origin presence-data
if [ -e presence-data ]; then
  git -C presence-data checkout -q --detach origin/presence-data
else
  git worktree prune
  git worktree add -q --detach presence-data origin/presence-data
fi
python3 dashboard/build.py
python3 -c 'import json; d = json.load(open("dashboard/dist/data.json")); print("presence until", d["last_poll"], "| actions until", d["actions_until"])'
