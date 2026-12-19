"""Try to make the pipeline lose or double-count rows, and compare with the answer key each time.

Uses its own folder, checkpoint and database, so the live data is not touched.
Run: python3 tests/prove_duplicate_safety.py
"""

import os
import random
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

DATABASE = "kk_test_safety"
SOURCE = Path("samples/flash")
FOLDER = Path("samples/safety")
CHECKPOINT = "checkpoints/test_safety"
JOB = f"exec spark-submit jobs/stream_events.py --catch-up --max-files 200 --landing {FOLDER} --checkpoint {CHECKPOINT}"
# The brackets stop the pattern from matching the shell that runs it.
KILL = (
    "for p in /proc/[0-9]*; do grep -qa '[s]tream_events.py' $p/cmdline 2>/dev/null && kill -9 ${p#/proc/}; done; true"
)


def say(text):
    print(f"{datetime.now(timezone.utc):%H:%M:%S}Z {text}", flush=True)


def compose(*arguments, text=None):
    command = ["docker", "compose", "exec", "-T", *arguments]
    return subprocess.run(command, input=text, capture_output=True, text=True, check=True).stdout.strip()


def query(sql):
    return compose("db", "sh", "-c", f'psql -U "$POSTGRES_USER" -d {DATABASE} -At', text=sql)


def fingerprint():
    """One short text that changes if any event or any scoreboard count changes."""
    return query(
        "SELECT (SELECT md5(string_agg(event_key::text, '' ORDER BY event_key)) FROM events) || ' ' ||"
        " (SELECT md5(string_agg(concat_ws(',', minute, category, views, carts, purchases), ';'"
        " ORDER BY minute, category)) FROM scoreboard_minute)"
    )


def start_job():
    command = ["docker", "compose", "exec", "-T", "-e", f"PGDATABASE={DATABASE}", "spark", "sh", "-c", JOB]
    return subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_job():
    if start_job().wait() != 0:
        raise SystemExit("FAILED: the job stopped with an error")


def check(label):
    result = subprocess.run(
        ["python3", "tests/compare_with_expected.py", str(FOLDER), DATABASE], capture_output=True, text=True
    )
    say(f"{label}: {query('SELECT * FROM check_rows')} (landed|events|duplicates|rejected|difference)")
    say(f"    {result.stdout.strip().splitlines()[-1] if result.returncode == 0 else result.stdout + result.stderr}")
    if result.returncode:
        raise SystemExit(1)


def kill_while_writing(stage):
    """Kill the job while its transaction is running a statement that starts with the given text."""
    before = query("SELECT count(*) FROM landed_files")
    job = start_job()
    in_flight = ""
    while not in_flight:
        if job.poll() is not None:
            raise SystemExit("FAILED: the job finished before it could be killed")
        in_flight = query(
            "SELECT pid || ': ' || left(regexp_replace(query, '\\s+', ' ', 'g'), 70) FROM pg_stat_activity"
            f" WHERE datname = '{DATABASE}' AND backend_type = 'client backend'"
            f" AND state = 'active' AND query LIKE '%{stage}%' AND pid <> pg_backend_pid()"
        )
    compose("spark", "sh", "-c", KILL)
    job.wait()
    pid = in_flight.split(":")[0]
    while query(f"SELECT 1 FROM pg_stat_activity WHERE pid = {pid}"):
        time.sleep(0.2)
    say(f"killed with kill -9 during: {in_flight}")
    say(f"    files recorded before {before}, after {query('SELECT count(*) FROM landed_files')}")


def prepare():
    shutil.rmtree(FOLDER, ignore_errors=True)
    FOLDER.mkdir(parents=True)
    files = sorted(SOURCE.glob("events_*.csv"))
    arrival = list(range(len(files)))
    random.Random(1).shuffle(arrival)
    for path, order in zip(files, arrival, strict=True):
        copy = Path(shutil.copy(path, FOLDER))
        os.utime(copy, (time.time() - 1000 + order, time.time() - 1000 + order))
    compose(
        "db", "sh", "-c", f'dropdb -U "$POSTGRES_USER" --if-exists {DATABASE}; createdb -U "$POSTGRES_USER" {DATABASE}'
    )
    compose("spark", "rm", "-rf", CHECKPOINT)
    # Create the tables first, so that the kill below cannot land in the schema step.
    compose(
        "db", "sh", "-c", f'psql -q -U "$POSTGRES_USER" -d {DATABASE}', text=Path("jobs/sql/schema.sql").read_text()
    )
    say(f"{len(files)} flash-sale files, arriving in scrambled order")


def main():
    prepare()
    kill_while_writing("COPY staged_rows")
    # PostgreSQL shows only the start of a long statement, so this is the first line of merge.sql.
    kill_while_writing("Move one staged batch")
    run_job()
    check("1. after two kills, scrambled order")
    original = fingerprint()

    # Saved in the database, but Spark was killed before it wrote that down: it repeats the batch.
    last = compose("spark", "sh", "-c", f"ls {CHECKPOINT}/commits | grep -E '^[0-9]+$' | sort -n | tail -1")
    compose("spark", "sh", "-c", f"rm {CHECKPOINT}/commits/{last} {CHECKPOINT}/commits/.{last}.crc")
    run_job()
    check(f"2. batch {last} repeated after it was already saved")
    say(f"    events and scoreboard unchanged: {fingerprint() == original}")

    for number, path in enumerate(sorted(FOLDER.glob("events_*.csv"))[:200], start=1001):
        shutil.copyfile(path, FOLDER / f"events_{number:06d}_20261219T180000.csv")
    run_job()
    check("3. 200 files sent again under new names")
    say(f"    events and scoreboard unchanged: {fingerprint() == original}")

    compose("spark", "rm", "-rf", CHECKPOINT)
    run_job()
    check("4. checkpoint deleted, all files read again")
    unchanged = fingerprint() == original
    say(f"    events and scoreboard unchanged: {unchanged}")
    if not unchanged:
        raise SystemExit("FAILED: a repeat changed the events or the scoreboard")
    say("PASSED: nothing lost, nothing counted twice")


if __name__ == "__main__":
    main()
