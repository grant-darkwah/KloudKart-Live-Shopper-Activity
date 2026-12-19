"""Try to make the pipeline lose or double-count rows, and compare with the answer key each time.

Uses its own folder, checkpoint and database, so the live data is not touched.
Run: python3 tests/prove_duplicate_safety.py
"""

import os
import random
import shutil
import subprocess
import time
from pathlib import Path

from stack import (
    check_against_answer_key,
    compose,
    fingerprint,
    kill_jobs,
    query,
    recreate_database,
    say,
    say_what_runs,
)

DATABASE = "kk_test_safety"
SOURCE = Path("samples/flash")
FOLDER = Path("samples/safety")
CHECKPOINT = "checkpoints/test_safety"
JOB = f"exec spark-submit jobs/stream_events.py --catch-up --max-files 200 --landing {FOLDER} --checkpoint {CHECKPOINT}"


def start_job():
    command = ["docker", "compose", "exec", "-T", "-e", f"PGDATABASE={DATABASE}", "spark", "sh", "-c", JOB]
    return subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_job():
    if start_job().wait() != 0:
        raise SystemExit("FAILED: the job stopped with an error")


def check(label):
    check_against_answer_key(label, FOLDER, DATABASE)


def count_files():
    return query("SELECT count(*) FROM landed_files", DATABASE)


def kill_while_writing(stage):
    """Kill the job while its transaction is running a statement that starts with the given text."""
    before = count_files()
    job = start_job()
    in_flight = ""
    while not in_flight:
        if job.poll() is not None:
            raise SystemExit("FAILED: the job finished before it could be killed")
        in_flight = query(
            "SELECT pid || ': ' || left(regexp_replace(query, '\\s+', ' ', 'g'), 70) FROM pg_stat_activity"
            f" WHERE datname = '{DATABASE}' AND backend_type = 'client backend'"
            f" AND state = 'active' AND query LIKE '%{stage}%' AND pid <> pg_backend_pid()",
            DATABASE,
        )
    kill_jobs()
    job.wait()
    pid = in_flight.split(":")[0]
    while query(f"SELECT 1 FROM pg_stat_activity WHERE pid = {pid}", DATABASE):
        time.sleep(0.2)
    say(f"killed with kill -9 during: {in_flight}")
    say(f"    files recorded before {before}, after {count_files()}")


def prepare():
    shutil.rmtree(FOLDER, ignore_errors=True)
    FOLDER.mkdir(parents=True)
    files = sorted(SOURCE.glob("events_*.csv"))
    arrival = list(range(len(files)))
    random.Random(1).shuffle(arrival)
    for path, order in zip(files, arrival, strict=True):
        copy = Path(shutil.copy(path, FOLDER))
        os.utime(copy, (time.time() - 1000 + order, time.time() - 1000 + order))
    recreate_database(DATABASE)
    compose("spark", "rm", "-rf", CHECKPOINT)
    # Create the tables first, so that the kill below cannot land in the schema step.
    query(Path("jobs/sql/schema.sql").read_text(encoding="utf-8"), DATABASE)
    say(f"{len(files)} flash-sale files, arriving in scrambled order")


def main():
    say_what_runs()
    prepare()
    kill_while_writing("COPY staged_rows")
    # PostgreSQL shows only the start of a long statement, so this is the first line of merge.sql.
    kill_while_writing("Move one staged batch")
    run_job()
    check("1. after two kills, scrambled order")
    original = fingerprint(DATABASE)

    # Saved in the database, but Spark was killed before it wrote that down: it repeats the batch.
    last = compose("spark", "sh", "-c", f"ls {CHECKPOINT}/commits | grep -E '^[0-9]+$' | sort -n | tail -1")
    compose("spark", "sh", "-c", f"rm {CHECKPOINT}/commits/{last} {CHECKPOINT}/commits/.{last}.crc")
    run_job()
    check(f"2. batch {last} repeated after it was already saved")
    say(f"    events and scoreboard unchanged: {fingerprint(DATABASE) == original}")

    for number, path in enumerate(sorted(FOLDER.glob("events_*.csv"))[:200], start=1001):
        shutil.copyfile(path, FOLDER / f"events_{number:06d}_20261219T180000.csv")
    run_job()
    check("3. 200 files sent again under new names")
    say(f"    events and scoreboard unchanged: {fingerprint(DATABASE) == original}")

    compose("spark", "rm", "-rf", CHECKPOINT)
    run_job()
    check("4. checkpoint deleted, all files read again")
    unchanged = fingerprint(DATABASE) == original
    say(f"    events and scoreboard unchanged: {unchanged}")
    if not unchanged:
        raise SystemExit("FAILED: a repeat changed the events or the scoreboard")
    say("PASSED: nothing lost, nothing counted twice")


if __name__ == "__main__":
    main()
