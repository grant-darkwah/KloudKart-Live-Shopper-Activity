"""Raise the rate in steps and measure how fresh the rows are, for the Spark job or the simple script.

Each step starts clean: new folder, checkpoint and database. The job is warmed up first. Both designs
run in the spark container, with its 2 CPUs and 4 GB. Stop the live job first, so that it does not compete:

    docker compose stop stream
    python3 loadtest/run_load_test.py spark 75 175 500 1000 2000 3000 4000 6000
    python3 loadtest/run_load_test.py poller 75 175 500 1000 2000 4000 8000 12000

Adds one line per step to loadtest/results/<design>.csv.
"""

import argparse
import csv
import os
import shutil
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tests"))
from stack import COHORT, compose, kill_jobs, query, recreate_database, require_idle_spark, start_run

STEP_MINUTES = float(os.environ.get("STEP_MINUTES", 3))
WARM_UP_SECONDS = 25
DRAIN_SECONDS = 60  # how long the job may take to finish what is waiting once the feed stops
TARGET_SECONDS = 30
DATABASE = "kk_load"
FOLDER = Path("landing_load/step")
CHECKPOINT = "checkpoints/load"
JOB_LOG = "/tmp/load.log"  # inside the spark container
JOBS = {
    "spark": f"spark-submit jobs/stream_events.py --checkpoint {CHECKPOINT}",
    "poller": "python3 jobs/simple_poller.py",
}


def cpu_seconds(service):
    """Processor time the whole container has used since it started."""
    text = compose(service, "cat", "/sys/fs/cgroup/cpu.stat")
    return int(dict(line.split() for line in text.splitlines())["usage_usec"]) / 1e6


def memory_mb():
    """Memory of the job's processes, without the file cache."""
    text = compose("spark", "cat", "/sys/fs/cgroup/memory.stat")
    return int(dict(line.split() for line in text.splitlines())["anon"]) / 2**20


def feed(rate, minutes):
    command = ["python3", "event_generator.py", "--cohort", COHORT, "--out", str(FOLDER)]
    return subprocess.Popen(
        [*command, "--rate", str(rate), "--minutes", str(minutes)], stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT
    )


def prepare(design):
    kill_jobs()
    shutil.rmtree(FOLDER, ignore_errors=True)
    FOLDER.mkdir(parents=True)
    recreate_database(DATABASE)
    compose("spark", "rm", "-rf", CHECKPOINT)
    job = f"exec {JOBS[design]} --landing {FOLDER} > {JOB_LOG} 2>&1"
    compose("-d", "-e", f"PGDATABASE={DATABASE}", "spark", "sh", "-c", job)
    feed(50, WARM_UP_SECONDS / 60).wait()
    deadline = time.time() + 90
    while True:
        landed = len(list(FOLDER.glob("events_*.csv")))
        stored = int(query("SELECT count(*) FROM landed_files WHERE queryable_at IS NOT NULL", DATABASE))
        if landed and stored == landed:
            return
        if time.time() > deadline:
            raise SystemExit(f"FAILED: the job did not warm up. See {JOB_LOG} in the spark container")
        time.sleep(1)


def run_step(design, rate):
    prepare(design)
    warm_up = {path.name for path in FOLDER.glob("events_*.csv")}
    job_cpu, database_cpu, started = cpu_seconds("spark"), cpu_seconds("db"), time.time()
    generator, peak_memory = feed(rate, STEP_MINUTES), 0.0
    while generator.poll() is None:
        peak_memory = max(peak_memory, memory_mb())
        time.sleep(3)
    elapsed = time.time() - started
    job_cpu = (cpu_seconds("spark") - job_cpu) / elapsed
    database_cpu = (cpu_seconds("db") - database_cpu) / elapsed

    files = [path for path in FOLDER.glob("events_*.csv") if path.name not in warm_up]
    landed_at = {path.name: path.stat().st_mtime for path in files}
    rows = sum(line[:9] != b"event_id," for path in files for line in path.read_bytes().splitlines())
    ended = time.time()
    while True:
        answer = query(
            "SELECT batch_file, extract(epoch FROM queryable_at) FROM landed_files WHERE queryable_at > '-infinity'",
            DATABASE,
            separator=",",
        )
        stored = dict(line.split(",") for line in answer.splitlines())
        waiting = [name for name in landed_at if name not in stored]
        if not waiting or time.time() - ended > DRAIN_SECONDS:
            break
        time.sleep(1)
    now = time.time()
    delays = sorted(float(stored.get(name, now)) - moment for name, moment in landed_at.items())
    span = max(landed_at.values()) - min(landed_at.values())
    checks = query("SELECT difference, (SELECT count(*) FROM check_scoreboard) FROM check_rows", DATABASE)
    difference, wrong = checks.split("|")
    worst = delays[-1]
    return {
        "time": f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}",
        "rate_asked": rate,
        "rate_achieved": round(rows / span, 1),
        "rows": rows,
        "files": len(files),
        "median_s": round(statistics.median(delays), 1),
        "p95_s": round(delays[int(0.95 * (len(delays) - 1))], 1),
        "worst_s": round(worst, 1),
        "within_30_s": "yes" if worst <= TARGET_SECONDS and not waiting else "no",
        "files_never_stored": len(waiting),
        "drain_s": round(now - ended, 1),
        "job_cpus_used": round(job_cpu, 2),
        "database_cpus_used": round(database_cpu, 2),
        "job_memory_mb": round(peak_memory),
        "rows_difference": difference,
        "scoreboard_lines_wrong": wrong,
    }


def require_quiet_machine():
    """The live job would compete for the processor and make every result look worse than it is."""
    command = ["docker", "compose", "ps", "--status", "running", "--services"]
    running = subprocess.run(command, capture_output=True, text=True, check=True).stdout.split()
    if "stream" in running:
        raise SystemExit("FAILED: the live job is running. Stop it first: docker compose stop stream")
    require_idle_spark()


def run_steps(design, rates, results):
    for rate in rates:
        step = run_step(design, rate)
        is_new = not results.exists()
        with results.open("a", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, step)
            if is_new:
                writer.writeheader()
            writer.writerow(step)
        print(step, flush=True)
        if (step["rows_difference"], step["scoreboard_lines_wrong"]) != ("0", "0"):
            raise SystemExit("FAILED: the counts are wrong at this step")
        if step["within_30_s"] == "no":
            print("Freshness broke at this step, so higher rates are not tried.")
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("design", choices=JOBS)
    parser.add_argument("rates", type=int, nargs="+", help="rows per second, one step each")
    arguments = parser.parse_args()
    start_run()
    require_quiet_machine()
    results = Path(f"loadtest/results/{arguments.design}.csv")
    results.parent.mkdir(parents=True, exist_ok=True)
    try:
        run_steps(arguments.design, arguments.rates, results)
    finally:
        kill_jobs()


if __name__ == "__main__":
    main()
