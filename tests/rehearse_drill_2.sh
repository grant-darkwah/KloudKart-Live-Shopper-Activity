#!/usr/bin/env bash
# Rehearse Drill 2 on the live pipeline: count the scoreboard by city as well as by category.
# Run: bash tests/rehearse_drill_2.sh      (about 5 minutes)
#
# Follows deliverables/runbook.md, "Drill 2", under a live feed, then its "Undo", so that the pipeline ends as it
# began. The change itself is tests/scoreboard_by_city.patch. If a step fails, the old scoreboard is put back.
source "$(dirname "$0")/shared.sh"

CHANGE=tests/scoreboard_by_city.patch
NEW_CHECKPOINT=stream_events_by_city_$(date -u +%Y%m%d_%H%M%S) # new each run: a used one remembers old files
# Docker Compose prefers a value in the shell to the one in .env, so the switch below would silently not happen.
if [ -n "${CHECKPOINT_NAME:-}" ]; then fail "CHECKPOINT_NAME is set in this shell. Run: unset CHECKPOINT_NAME"; fi
original_checkpoint=$(docker compose exec -T stream printenv CHECKPOINT_NAME)
original_sql=$(mktemp -d)
cp jobs/sql/{schema,merge,rebuild_scoreboard}.sql "$original_sql"
is_changed=no

use_checkpoint() { # the name to write into .env
    sed -i -e '/^CHECKPOINT_NAME=/d' -e '$a\' .env # the second part ends the last line, if nothing did
    echo "CHECKPOINT_NAME=$1" >> .env
}

rebuild_scoreboard() { # prints the totals of the old scoreboard, the new one and the stored events
    docker compose exec -T -e PGOPTIONS='-c client_min_messages=warning' db sh -c \
        'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -qAt' < jobs/sql/rebuild_scoreboard.sql
}

change_sql() { patch --silent --fuzz=0 -p1 < "$CHANGE"; }
restore_sql() { cp "$original_sql"/*.sql jobs/sql/; }

switch_to() { # name of the checkpoint, command that puts the SQL files in place
    docker compose stop stream > /dev/null 2>&1
    say "job stopped. Last batch: $(job_lines "$started" | grep 'batch=' | tail -1 | cut -c12-110)"
    "$2"
    local totals restarted
    totals=$(rebuild_scoreboard)
    say "scoreboard rebuilt. Views, carts and purchases:"
    echo "$totals"
    [ "$(cut -d'|' -f2- <<< "$totals" | sort -u | wc -l)" = 1 ] || fail "the totals differ"
    say "files landed but not stored: $(status | grep 'files waiting')"
    use_checkpoint "$1"
    restarted=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    docker compose up -d stream > /dev/null 2>&1
    wait_for 180 "a new batch" has_new_batch "$restarted"
    say "job started on checkpoint $1:"
    job_lines "$restarted" | grep -E 'Z (root|writer)' | cut -c12-160
    job_lines "$restarted" | grep "checkpoint .*/$1\$" > /dev/null || fail "the job did not start on checkpoint $1"
    wait_for 180 "a healthy pipeline" is_healthy
    say "status:"
    status
}

clean_up() {
    set +e
    stop_feed
    if [ "$is_changed" = yes ]; then
        echo "Putting the old scoreboard back" >&2
        docker compose stop stream > /dev/null 2>&1
        restore_sql
        rebuild_scoreboard > /dev/null
        use_checkpoint "$original_checkpoint"
        docker compose up -d stream > /dev/null 2>&1
    fi
    rm -rf "$original_sql"
}
trap clean_up EXIT

begin
start_feed 4
sleep 30

say "=== Ship the change ==="
is_changed=yes
switch_to "$NEW_CHECKPOINT" change_sql
sleep 20
say "purchases by city, from the new scoreboard:"
sql "SELECT city, sum(views) AS views, sum(carts) AS carts, sum(purchases) AS purchases
     FROM scoreboard_minute GROUP BY city ORDER BY city" -P format=aligned -P tuples_only=off

say "=== Undo it, as the runbook describes ==="
switch_to "$original_checkpoint" restore_sql
is_changed=no
wait_for_feed
recount
say "checkpoints kept: $(docker compose exec -T stream ls checkpoints | tr '\n' ' ')"
echo "PASSED: the scoreboard was changed and changed back, and every row is accounted for"
