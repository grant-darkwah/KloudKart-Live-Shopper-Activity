#!/usr/bin/env bash
# Freeze the streaming job under a live feed and show the alert firing, then clearing.
# Run: bash tests/demonstrate_alert.sh      (about 4 minutes)
set -euo pipefail
cd "$(dirname "$0")/.."
inbox="http://localhost:${MAILPIT_UI_PORT:-8025}/api/v1/messages"
say() { echo "$(date -u +%T)Z $*"; }
started=$(date -u +%Y-%m-%dT%H:%M:%SZ)

python3 event_generator.py --cohort cohort_1 --out landing --minutes 3.6 > /dev/null &
feed=$!
trap 'docker compose unpause stream > /dev/null 2>&1 || true; kill $feed 2> /dev/null || true' EXIT
echo "Run on $(date -u +%F), times in UTC: bash tests/demonstrate_alert.sh"
say "live feed started"
sleep 30
docker compose pause stream > /dev/null 2>&1
say "streaming job frozen"
sleep 80
docker compose unpause stream > /dev/null 2>&1
say "streaming job released"
wait $feed
say "live feed ended"

echo; echo "Monitor log:"
docker compose logs monitor --no-log-prefix --since "$started" | cut -c12-
echo; echo "Inbox, oldest first:"
curl -fsS "$inbox" | python3 -c '
import json, sys
for m in reversed(json.load(sys.stdin)["messages"]):
    if m["Created"] >= sys.argv[1]:
        print(m["Created"][11:19] + "Z", "to", m["To"][0]["Address"], "|", m["Subject"])
        print("   ", m["Snippet"])' "$started"
