"""What the tests and the load test share: settings, and talking to the running containers."""

import os
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
# Finds our jobs in a container. The brackets stop the pattern from matching the shell that runs it.
FOR_EACH_JOB = (
    "for process in /proc/[0-9]*; do"
    " grep -qaE '[s]tream_events.py|[s]imple_poller.py' $process/cmdline 2>/dev/null"
    " && {action} ${{process#/proc/}}; done; true"
)


def setting(name, default):
    """A value from the environment, or else from .env, which Docker Compose reads too."""
    if name in os.environ:
        return os.environ[name]
    settings_file = PROJECT / ".env"
    lines = settings_file.read_text(encoding="utf-8").splitlines() if settings_file.exists() else []
    values = dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))
    return values.get(name) or default


COHORT = setting("COHORT", "cohort_1")  # seeds the feed, so the spelling matters


def say(text):
    print(f"{datetime.now(timezone.utc):%H:%M:%S}Z {text}", flush=True)


def start_run():
    """Work from the project folder, as the commands in the README do, and say what runs.

    Paths in the tests are relative to the project folder, because the spark container sees the same folders
    under the same names. The first line printed heads the saved evidence: what was run, and on which day.
    """
    os.chdir(PROJECT)
    script = Path(sys.argv[0]).resolve().relative_to(PROJECT)  # never this computer's own folder names
    command = " ".join(["python3", str(script), *sys.argv[1:]])
    print(f"Run on {datetime.now(timezone.utc):%Y-%m-%d}, times in UTC: {command}", flush=True)


def compose(*arguments, text=None, check=True):
    """Run a command in a container and return what it printed. Stops with the reason if it fails."""
    command = ["docker", "compose", "exec", "-T", *arguments]
    result = subprocess.run(command, input=text, capture_output=True, text=True, check=False, cwd=PROJECT)
    if check and result.returncode != 0:
        raise SystemExit(f"FAILED: a command in a container did not work: {result.stderr.strip()}")
    return result.stdout.strip()


def query(sql, database, separator="|", **values):
    """Run SQL and return the rows as text. A mistake in the SQL stops the test: it must not look like no rows.

    Values are passed to psql separately and used in the SQL as :'name', so they are never pasted into it.
    """
    options = [f"-v {shlex.quote(f'{name}={value}')}" for name, value in values.items()]
    command = (
        f'psql -v ON_ERROR_STOP=1 {" ".join(options)} -U "$POSTGRES_USER" -d {shlex.quote(database)}'
        f" -AtF {shlex.quote(separator)}"
    )
    return compose("db", "sh", "-c", command, text=sql)


def recreate_database(name):
    """Start a test database again from nothing, with the pipeline's tables in it."""
    compose("db", "sh", "-c", f'dropdb -U "$POSTGRES_USER" --if-exists --force {shlex.quote(name)}')
    compose("db", "sh", "-c", f'createdb -U "$POSTGRES_USER" {shlex.quote(name)}')
    query((PROJECT / "jobs/sql/schema.sql").read_text(encoding="utf-8"), name)


def fingerprint(database):
    """One short text that changes if any event or any scoreboard count changes."""
    return query(
        "SELECT (SELECT md5(string_agg(event_key::text, '' ORDER BY event_key)) FROM events) || ' ' ||"
        " (SELECT md5(string_agg(concat_ws(',', minute, category, views, carts, purchases), ';'"
        " ORDER BY minute, category)) FROM scoreboard_minute)",
        database,
    )


def check_unchanged(original, database):
    """Stop the test if the events or the scoreboard differ from an earlier fingerprint."""
    if not original or fingerprint(database) != original:
        raise SystemExit("FAILED: a repeat changed the events or the scoreboard")
    say("    events and scoreboard unchanged")


def require_idle_spark():
    """Stop before a test starts if the spark container is busy: tests kill jobs there, and compete for its CPUs."""
    if compose("spark", "sh", "-c", FOR_EACH_JOB.format(action="echo")):
        raise SystemExit(
            "FAILED: a job is already running in the spark container. Wait for that test to end,"
            " or stop what a broken-off test left behind: docker compose restart spark"
        )


def start_job(job, database, log):
    """Start the streaming job in the spark container on a test database. Its output goes to a log file."""
    command = ["docker", "compose", "exec", "-T", "-e", f"PGDATABASE={database}", "spark", "sh", "-c", f"exec {job}"]
    with log.open("a", encoding="utf-8") as output:
        return subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT, cwd=PROJECT)


def run_job(job, database, log):
    """Run the job until it has stored what is waiting. If it fails, stop the test and show why."""
    if start_job(job, database, log).wait() != 0:
        last_lines = "\n".join(log.read_text(encoding="utf-8").splitlines()[-15:])
        raise SystemExit(f"FAILED: the job stopped with an error. The end of {log}:\n{last_lines}")


def kill_jobs():
    compose("spark", "sh", "-c", FOR_EACH_JOB.format(action="kill -9"), check=False)


def check_against_answer_key(label, folder, database):
    """Compare a database with the recount of a folder, and stop the test if they differ."""
    command = [sys.executable, str(PROJECT / "tests/compare_with_expected.py"), str(folder), database]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    counts = query("SELECT landed, events, duplicates, rejected, difference FROM check_rows", database)
    say(f"{label}: {counts} (landed|events|duplicates|rejected|difference)")
    say(f"    {result.stdout.strip().splitlines()[-1] if result.returncode == 0 else result.stdout + result.stderr}")
    if result.returncode:
        raise SystemExit(1)
