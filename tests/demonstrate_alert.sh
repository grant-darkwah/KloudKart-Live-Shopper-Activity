#!/usr/bin/env bash
# Freeze the streaming job under a live feed and show the alert firing, then clearing.
# Run: bash tests/demonstrate_alert.sh      (about 4 minutes)
source "$(dirname "$0")/shared.sh"

clean_up() {
    docker compose unpause stream > /dev/null 2>&1 || true
    stop_feed
}
trap clean_up EXIT

begin
start_feed 3.6
sleep 30
docker compose pause stream > /dev/null 2>&1
say "streaming job frozen"
sleep 80
docker compose unpause stream > /dev/null 2>&1
say "streaming job released"
wait_for_feed

echo; echo "Monitor log:"
docker compose logs monitor --no-log-prefix --since "$started" | cut -c12-
echo; echo "Inbox, oldest first:"
curl -fsS "http://$(docker compose port mailpit 8025)/api/v1/messages" | python3 -c '
import json, sys
for message in reversed(json.load(sys.stdin)["messages"]):
    if message["Created"] >= sys.argv[1]:
        print(message["Created"][11:19] + "Z", "to", message["To"][0]["Address"], "|", message["Subject"])
        print("   ", message["Snippet"])' "$started"

alerts=$(emails 'STALE: shopper numbers')
all_clears=$(emails 'CLEARED: shopper numbers')
[ "$alerts $all_clears" = "1 1" ] || fail "expected 1 alert and 1 all-clear, got $alerts and $all_clears"
echo; echo "PASSED: one alert, then one all-clear"
