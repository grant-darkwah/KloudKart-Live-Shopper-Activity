#!/usr/bin/env bash
# Rehearse Drill 1 on the live pipeline: the job dies halfway through writing a batch.
# Run: bash tests/rehearse_drill_1.sh      (about 6 minutes)
#
# A batch is written in well under a second, too fast to hit by hand. So a second session holds the
# scoreboard table for a moment: the job stops after storing its events and before counting them, and is
# killed there. "docker compose kill" also prevents the automatic restart, so the alert and runbook are needed.
set -euo pipefail
cd "$(dirname "$0")/.."
say() { echo "$(date -u +%T)Z $*"; }
sql() { docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At' <<< "$1"; }
emails() { docker compose logs monitor --no-log-prefix --since "$started" | grep -c "email sent: .*$1" || true; }
started=$(date -u +%Y-%m-%dT%H:%M:%SZ)

python3 event_generator.py --cohort cohort_1 --out landing --minutes 5 > /dev/null &
feed=$!
trap 'kill $feed 2> /dev/null || true; docker compose up -d stream > /dev/null 2>&1' EXIT
echo "Run on $(date -u +%F), times in UTC: bash tests/rehearse_drill_1.sh"
say "live feed started"
sleep 35

sql "BEGIN; LOCK TABLE scoreboard_minute IN SHARE MODE; SELECT pg_sleep(60);" > /dev/null 2>&1 &
blocked="FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"
until [ "$(sql "SELECT count(*) $blocked")" = 1 ]; do sleep 0.2; done
say "a batch is half written: $(sql "SELECT 'transaction open for ' || round(extract(epoch FROM clock_timestamp() - xact_start), 1) || ' s, not committed' $blocked")"
before=$(sql "SELECT events || ' events, ' || (SELECT count(*) FROM landed_files) || ' files' FROM check_rows")
docker compose kill stream > /dev/null 2>&1
say "JOB KILLED. Visible to queries at that moment: $before"
sql "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE query LIKE '%pg_sleep(60)%' AND pid <> pg_backend_pid()" > /dev/null
sleep 3
say "after the database undid the batch:            $(sql "SELECT events || ' events, ' || (SELECT count(*) FROM landed_files) || ' files' FROM check_rows"), connections writing: $(sql "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND objid = 52026")"

until [ "$(emails STALE)" -ge 1 ]; do sleep 1; done
say "ALERT EMAIL received. From here on, only deliverables/runbook.md, 'Drill 1'"
say "step 1, docker compose ps stream: $(docker compose ps -a stream --format '{{.Status}}')"
docker compose up -d stream > /dev/null 2>&1
say "step 2, docker compose up -d stream"
restarted=$(date -u +%Y-%m-%dT%H:%M:%SZ)
until docker compose logs --since "$restarted" stream 2> /dev/null | grep -q 'batch='; do sleep 1; done
say "step 3, first new batch line"
until docker compose exec -T monitor python3 jobs/monitor.py --status | grep -q '^HEALTHY'; do sleep 2; done
say "step 4, status command says HEALTHY"
until [ "$(emails CLEARED)" -ge 1 ]; do sleep 1; done
say "ALL-CLEAR EMAIL received"
wait $feed
say "live feed ended"
sleep 20
say "step 5, recount from the landing folder:"
python3 tests/compare_with_expected.py landing kloudkart
docker compose exec -T monitor python3 jobs/monitor.py --status
echo; echo "Job log:"
docker compose logs stream --no-log-prefix --since "$started" | grep -E 'Z (root|writer)' | cut -c12-160
echo; echo "Monitor log:"
docker compose logs monitor --no-log-prefix --since "$started" | cut -c12-
