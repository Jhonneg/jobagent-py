#!/bin/sh
# The daily run: collect new postings (LLM extraction is capped by maxLlmCallsPerRun), then embed them for search.
# Cron runs it at 08:00 (see README, "Daily run"); you can also run it by hand: ./scripts/daily.sh
# It only reads public job feeds and writes to your local database. It never applies or sends anything.
set -e
cd "$(dirname "$0")/.."
echo "== $(date '+%Y-%m-%d %H:%M') daily run"
# -T: no terminal (cron has none). The db service starts on its own if it is not running.
docker compose run --rm -T api sh -c "jobagent run && jobagent embed"
