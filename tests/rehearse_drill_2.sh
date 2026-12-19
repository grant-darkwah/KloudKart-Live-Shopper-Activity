#!/usr/bin/env bash
# Rehearse Drill 2 on the live pipeline: count the scoreboard by city as well as by category.
# Run: bash tests/rehearse_drill_2.sh      (about 5 minutes)
#
# Follows deliverables/runbook.md, "Drill 2", under a live feed, then its "Undo", so that the pipeline ends as it began.
# The changed SQL files are in tests/drill_2_change/.
set -euo pipefail
cd "$(dirname "$0")/.."
say() { echo "$(date -u +%T)Z $*"; }
sql() { docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" '"${2:--At}" <<< "$1"; }
status() { docker compose exec -T monitor python3 jobs/monitor.py --status; }

switch_to() { # folder with the SQL files, name of the checkpoint
    docker compose stop stream > /dev/null 2>&1
    say "job stopped. Last batch: $(docker compose logs stream --no-log-prefix | grep 'batch=' | tail -1 | cut -c12-110)"
    cp "$1"/schema.sql "$1"/merge.sql "$1"/rebuild_scoreboard.sql jobs/sql/
    docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < jobs/sql/rebuild_scoreboard.sql 2> /dev/null | tail -6
    say "scoreboard rebuilt. Files landed but not stored: $(status | grep 'files waiting')"
    sed -i '/^CHECKPOINT_NAME=/d' .env
    echo "CHECKPOINT_NAME=$2" >> .env
    local restarted
    restarted=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    docker compose up -d stream > /dev/null 2>&1
    until docker compose logs --since "$restarted" stream 2> /dev/null | grep -q 'batch='; do sleep 1; done
    say "job started on checkpoint $2:"
    docker compose logs stream --no-log-prefix --since "$restarted" | grep -E 'Z (root|writer)' | cut -c12-160
    until status | grep -q '^HEALTHY'; do sleep 2; done
    say "status:"
    status
}

original=$(mktemp -d)
cp jobs/sql/schema.sql jobs/sql/merge.sql jobs/sql/rebuild_scoreboard.sql "$original"
python3 event_generator.py --cohort cohort_1 --out landing --minutes 4 > /dev/null &
feed=$!
trap 'cp "$original"/*.sql jobs/sql/; kill $feed 2> /dev/null || true' EXIT
echo "Run on $(date -u +%F), times in UTC: bash tests/rehearse_drill_2.sh"
say "live feed started"
sleep 30

say "=== Ship the change ==="
switch_to tests/drill_2_change stream_events_by_city
sleep 20
say "purchases by city, from the new scoreboard:"
sql "SELECT city, sum(views) AS views, sum(carts) AS carts, sum(purchases) AS purchases FROM scoreboard_minute GROUP BY city ORDER BY city" " "

say "=== Undo it, as the runbook describes ==="
switch_to "$original" stream_events
wait $feed
say "live feed ended"
sleep 20
say "recount from the landing folder:"
python3 tests/compare_with_expected.py landing kloudkart
say "checkpoints kept: $(docker compose exec -T stream ls checkpoints | tr '\n' ' ')"
