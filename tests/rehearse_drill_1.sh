#!/usr/bin/env bash
# Rehearse Drill 1 on the live pipeline: the job dies halfway through writing a batch.
# Run: bash tests/rehearse_drill_1.sh      (about 6 minutes)
#
# A batch is written in well under a second, too fast to hit by hand. So a second session holds the
# scoreboard table for a moment: the job stops after storing its events and before counting them, and is
# killed there. "docker compose kill" also prevents the automatic restart, so the alert and runbook are needed.
source "$(dirname "$0")/shared.sh"

BLOCKED="FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"
WRITER_LOCK=52026 # the same number as in jobs/lib/writer.py

batch_is_blocked() { [ "$(sql "SELECT count(*) $BLOCKED")" = 1 ]; }
stored() { sql "SELECT events || ' events, ' || (SELECT count(*) FROM landed_files) || ' files' FROM check_rows"; }

clean_up() {
    stop_feed
    docker compose up -d stream > /dev/null 2>&1
}
trap clean_up EXIT

begin
start_feed 5
sleep 35

sql "BEGIN; LOCK TABLE scoreboard_minute IN SHARE MODE; SELECT pg_sleep(60);" > /dev/null 2>&1 &
wait_for 50 "a half-written batch" batch_is_blocked
age=$(sql "SELECT round(extract(epoch FROM clock_timestamp() - xact_start), 1) $BLOCKED")
say "a batch is half written: transaction open for $age s, not committed"
before=$(stored)
docker compose kill stream > /dev/null 2>&1
say "JOB KILLED. Visible to queries at that moment: $before"
sql "SELECT pg_terminate_backend(pid) FROM pg_stat_activity
     WHERE query LIKE '%pg_sleep(60)%' AND pid <> pg_backend_pid()" > /dev/null
sleep 3
after=$(stored)
writers=$(sql "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND objid = $WRITER_LOCK")
say "after the database undid the batch:            $after, connections writing: $writers"
[ "$before" = "$after" ] || fail "rows of an unfinished batch became visible"

wait_for 120 "the alert email" has_email 'STALE: shopper numbers'
say "ALERT EMAIL received. From here on, only deliverables/runbook.md, 'Drill 1'"
say "step 1, docker compose ps stream: $(docker compose ps -a stream --format '{{.Status}}')"
restarted=$(date -u +%Y-%m-%dT%H:%M:%SZ)
docker compose up -d stream > /dev/null 2>&1
say "step 2, docker compose up -d stream"
wait_for 180 "a new batch" has_new_batch "$restarted"
say "step 3, first new batch line"
wait_for 180 "a healthy pipeline" is_healthy
say "step 4, status command says HEALTHY"
wait_for 180 "the all-clear email" has_email 'CLEARED: shopper numbers'
say "ALL-CLEAR EMAIL received"
wait_for_feed
say "step 5:"
recount
status
echo; echo "Job log:"
job_lines "$started" | grep -E 'Z (root|writer)' | cut -c12-160
echo; echo "Monitor log:"
docker compose logs monitor --no-log-prefix --since "$started" | cut -c12-
echo; echo "PASSED: recovered from a kill in the middle of a batch, and every row is accounted for"
