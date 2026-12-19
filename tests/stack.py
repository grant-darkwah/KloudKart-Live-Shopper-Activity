"""What the tests and the load test share: talking to the running containers."""

import subprocess
import sys
from datetime import datetime, timezone

# The brackets stop the pattern from matching the shell that runs it.
KILL_JOBS = (
    "for p in /proc/[0-9]*; do grep -qaE '[s]tream_events.py|[s]imple_poller.py' $p/cmdline 2>/dev/null"
    " && kill -9 ${p#/proc/}; done; true"
)


def say(text):
    print(f"{datetime.now(timezone.utc):%H:%M:%S}Z {text}", flush=True)


def say_what_runs():
    """First line of saved evidence: what was run, and on which day."""
    print(f"Run on {datetime.now(timezone.utc):%Y-%m-%d}, times in UTC: python3 {' '.join(sys.argv)}", flush=True)


def compose(*arguments, text=None, check=True):
    """Run a command in a container and return what it printed."""
    command = ["docker", "compose", "exec", "-T", *arguments]
    return subprocess.run(command, input=text, capture_output=True, text=True, check=check).stdout.strip()


def query(sql, database, separator="|"):
    return compose("db", "sh", "-c", f'psql -U "$POSTGRES_USER" -d {database} -AtF "{separator}"', text=sql)


def recreate_database(name):
    """Start a test database again from nothing."""
    compose("db", "sh", "-c", f'dropdb -U "$POSTGRES_USER" --if-exists --force {name}')
    compose("db", "sh", "-c", f'createdb -U "$POSTGRES_USER" {name}')


def fingerprint(database):
    """One short text that changes if any event or any scoreboard count changes."""
    return query(
        "SELECT (SELECT md5(string_agg(event_key::text, '' ORDER BY event_key)) FROM events) || ' ' ||"
        " (SELECT md5(string_agg(concat_ws(',', minute, category, views, carts, purchases), ';'"
        " ORDER BY minute, category)) FROM scoreboard_minute)",
        database,
    )


def kill_jobs():
    compose("spark", "sh", "-c", KILL_JOBS, check=False)


def check_against_answer_key(label, folder, database):
    """Compare a database with the recount of a folder, and stop the test if they differ."""
    command = [sys.executable, "tests/compare_with_expected.py", str(folder), database]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    counts = query("SELECT * FROM check_rows", database)
    say(f"{label}: {counts} (landed|events|duplicates|rejected|difference)")
    say(f"    {result.stdout.strip().splitlines()[-1] if result.returncode == 0 else result.stdout + result.stderr}")
    if result.returncode:
        raise SystemExit(1)
