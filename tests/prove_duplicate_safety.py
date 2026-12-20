"""Try to make the pipeline lose or double-count rows, and compare with the answer key each time.

Uses its own folder, checkpoint and database, so the live data is not touched.
Run: python3 tests/prove_duplicate_safety.py
"""

import os
import random
import shutil
import time
from pathlib import Path

from stack import (
    COHORT,
    check_against_answer_key,
    check_unchanged,
    compose,
    fingerprint,
    kill_jobs,
    query,
    recreate_database,
    require_idle_spark,
    run_job,
    say,
    start_job,
    start_run,
)

DATABASE = "kk_test_safety"
SOURCE = Path("samples/flash")
FOLDER = Path("samples/safety")
CHECKPOINT = "checkpoints/test_safety"
JOB = f"spark-submit jobs/stream_events.py --catch-up --max-files 200 --landing {FOLDER} --checkpoint {CHECKPOINT}"
JOB_LOG = Path("samples/test_safety_job.log")
STATEMENT_IN_FLIGHT = """
SELECT pid || ': ' || left(regexp_replace(query, '\\s+', ' ', 'g'), 70)
FROM pg_stat_activity
WHERE datname = current_database() AND backend_type = 'client backend' AND state = 'active'
  AND query LIKE '%' || :'statement_start' || '%' AND pid <> pg_backend_pid()
"""


def check(label):
    check_against_answer_key(label, FOLDER, DATABASE)


def count_files():
    return query("SELECT count(*) FROM landed_files", DATABASE)


def kill_while_writing(stage):
    """Kill the job while its transaction is running a statement that starts with the given text."""
    before = count_files()
    job = start_job(JOB, DATABASE, JOB_LOG)
    in_flight = ""
    while not in_flight:
        if job.poll() is not None:
            raise SystemExit("FAILED: the job finished before it could be killed")
        in_flight = query(STATEMENT_IN_FLIGHT, DATABASE, statement_start=stage)
    kill_jobs()
    job.wait()
    pid = in_flight.split(":")[0]
    deadline = time.time() + 60
    while query("SELECT 1 FROM pg_stat_activity WHERE pid = :'pid'::int", DATABASE, pid=pid):
        if time.time() > deadline:
            raise SystemExit("FAILED: the killed job's database session did not end")
        time.sleep(0.2)
    say(f"killed with kill -9 during: {in_flight}")
    say(f"    files recorded before {before}, after {count_files()}")


def prepare():
    files = sorted(SOURCE.glob("events_*.csv"))
    if not files:
        raise SystemExit(
            f"FAILED: no sample files in {SOURCE}. Make them first: python3 event_generator.py --cohort {COHORT}"
            f" --out {SOURCE} --flash-sale --no-wait --max-batches 400"
        )
    shutil.rmtree(FOLDER, ignore_errors=True)
    FOLDER.mkdir(parents=True)
    arrival = list(range(len(files)))
    random.Random(1).shuffle(arrival)
    for path, order in zip(files, arrival, strict=True):
        copy = Path(shutil.copy(path, FOLDER))
        os.utime(copy, (time.time() - 1000 + order, time.time() - 1000 + order))
    recreate_database(DATABASE)
    compose("spark", "rm", "-rf", CHECKPOINT)
    say(f"{len(files)} flash-sale files, arriving in scrambled order")


def main():
    start_run()
    require_idle_spark()
    JOB_LOG.unlink(missing_ok=True)
    prepare()
    kill_while_writing("COPY staged_rows")
    # PostgreSQL shows only the start of a long statement, so this is the first line of merge.sql.
    kill_while_writing("Move one staged batch")
    run_job(JOB, DATABASE, JOB_LOG)
    check("1. after two kills, scrambled order")
    original = fingerprint(DATABASE)

    # Saved in the database, but Spark was killed before it wrote that down: it repeats the batch.
    last = compose("spark", "sh", "-c", f"ls {CHECKPOINT}/commits | grep -E '^[0-9]+$' | sort -n | tail -1")
    compose("spark", "sh", "-c", f"rm {CHECKPOINT}/commits/{last} {CHECKPOINT}/commits/.{last}.crc")
    run_job(JOB, DATABASE, JOB_LOG)
    check(f"2. batch {last} repeated after it was already saved")
    check_unchanged(original, DATABASE)

    for number, path in enumerate(sorted(FOLDER.glob("events_*.csv"))[:200], start=1001):
        shutil.copyfile(path, FOLDER / f"events_{number:06d}_20261219T180000.csv")
    run_job(JOB, DATABASE, JOB_LOG)
    check("3. 200 files sent again under new names")
    check_unchanged(original, DATABASE)

    compose("spark", "rm", "-rf", CHECKPOINT)
    run_job(JOB, DATABASE, JOB_LOG)
    check("4. checkpoint deleted, all files read again")
    check_unchanged(original, DATABASE)
    say("PASSED: nothing lost, nothing counted twice")


if __name__ == "__main__":
    main()
