# Shared by the scripts that run on the live pipeline. Each one sources this file first.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

COHORT=${COHORT:-cohort_1} # seeds the feed, so the spelling matters
LANDING=${LANDING:-landing}
started=$(date -u +%Y-%m-%dT%H:%M:%SZ)
feed=""

say() { echo "$(date -u +%T)Z $*"; }
fail() { echo "FAILED: $*" >&2; exit 1; }

sql() { # SQL text, then any extra psql options
    docker compose exec -T db sh -c \
        'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At "$@"' psql "${@:2}" <<< "$1"
}

status() { docker compose exec -T monitor python3 jobs/monitor.py --status; }
# These read all the input (no grep -q), so that the command before the pipe is never cut off.
is_healthy() { status | grep '^HEALTHY' > /dev/null; }
job_lines() { docker compose logs stream --no-log-prefix --since "$1" 2> /dev/null; }
has_new_batch() { job_lines "$1" | grep 'batch=' > /dev/null; }

# How many emails with this in the subject the monitor has sent since the script started.
emails() { docker compose logs monitor --no-log-prefix --since "$started" | grep -c "email sent: .*$1" || true; }
has_email() { [ "$(emails "$1")" -ge 1 ]; }

wait_for() { # longest wait in seconds, what we wait for, then the command that must succeed
    local deadline=$((SECONDS + $1)) what=$2
    shift 2
    until "$@"; do
        if ((SECONDS >= deadline)); then fail "gave up waiting for $what"; fi
        sleep 0.5
    done
}

begin() {
    echo "Run on $(date -u +%F), times in UTC: bash tests/$(basename "$0")"
    local running service
    running=$(docker compose ps --status running --services)
    for service in db stream monitor mailpit; do
        grep -qx "$service" <<< "$running" || fail "$service is not running. Start everything: docker compose up -d"
    done
    wait_for 120 "a healthy pipeline" is_healthy
}

start_feed() { # minutes
    python3 event_generator.py --cohort "$COHORT" --out "$LANDING" --minutes "$1" > /dev/null &
    feed=$!
    say "live feed started"
}

wait_for_feed() {
    wait "$feed" || fail "the feed stopped with an error"
    feed=""
    say "live feed ended"
}

stop_feed() { if [ -n "$feed" ]; then kill "$feed" 2> /dev/null || true; fi; }

recount() { # compare the live database with a separate recount of the landing folder
    sleep 20 # time for the last files to be stored
    say "recount from the landing folder:"
    python3 tests/compare_with_expected.py "$LANDING" "$(docker compose exec -T db printenv POSTGRES_DB)"
}
