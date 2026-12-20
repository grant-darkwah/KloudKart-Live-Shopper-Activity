"""Run the job on a queue instead of a folder, and try to make it lose or double-count rows.

Reads the topic a second time without Spark, and checks the database against the answer key.
Uses its own topic, checkpoint and databases, so the live data is not touched. About 6 minutes.

    docker compose --profile kafka up -d --wait redpanda
    .venv/bin/python tests/prove_queue_safety.py
"""

import shutil
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from expected_counts import HEADER
from kafka import KafkaConsumer, TopicPartition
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
    setting,
    start_job,
    start_run,
)

# A topic name is never used twice: its offsets would start again at 0 and look like rows already stored.
TOPIC = f"test-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
SERVERS = f"localhost:{setting('REDPANDA_KAFKA_PORT', '19092')}"
DATABASE, SMALL_BATCHES = "kk_test_queue", "kk_test_queue_small"
CHECKPOINT = "checkpoints/test_queue"
FOLDER = Path("samples/queue")
PARTITIONS = 3
JOB = f"spark-submit jobs/stream_events.py --topic {TOPIC} --checkpoint {CHECKPOINT}"
JOB_LOG = Path("samples/test_queue_job.log")


def run_to_end(*options, database=DATABASE):
    run_job(" ".join([JOB, "--catch-up", *options]), database, JOB_LOG)


def kill_job(job):
    kill_jobs()
    job.wait()


def send(*options):
    command = [sys.executable, "event_generator.py", "--sink", "kafka", "--bootstrap", SERVERS, "--topic", TOPIC]
    return subprocess.Popen([*command, *options], stdout=subprocess.DEVNULL)


def rows_on_topic():
    consumer = KafkaConsumer(bootstrap_servers=SERVERS)
    partitions = [TopicPartition(TOPIC, number) for number in range(PARTITIONS)]
    total = sum(consumer.end_offsets(partitions).values())
    consumer.close()
    return total


def save_topic_as_files():
    """Read the topic without Spark and write each batch back as the file it would have been."""
    shutil.rmtree(FOLDER, ignore_errors=True)
    FOLDER.mkdir(parents=True)
    consumer = KafkaConsumer(bootstrap_servers=SERVERS, auto_offset_reset="earliest", consumer_timeout_ms=3000)
    consumer.assign([TopicPartition(TOPIC, number) for number in range(PARTITIONS)])
    files = defaultdict(list)
    for message in consumer:
        files[dict(message.headers)["batch_file"].decode()].append((message.timestamp, message.value.decode()))
    consumer.close()
    for name, rows in files.items():
        lines = [line for _, line in sorted(rows, key=lambda row: row[0])]
        (FOLDER / name).write_text("\n".join([HEADER, *lines]) + "\n", encoding="utf-8")
    if sum(map(len, files.values())) != rows_on_topic():
        raise SystemExit("FAILED: the test did not read the whole topic")


def wait_until_stored(seconds=90):
    deadline = time.time() + seconds
    while int(query("SELECT landed FROM check_rows", DATABASE)) < rows_on_topic():
        if time.time() > deadline:
            raise SystemExit(f"FAILED: the job did not store everything on the topic. See {JOB_LOG}")
        time.sleep(1)


def check(label, database=DATABASE):
    check_against_answer_key(label, FOLDER, database)


def prepare():
    for database in (DATABASE, SMALL_BATCHES):
        recreate_database(database)
    compose("spark", "rm", "-rf", CHECKPOINT)
    # The queue stamps each message itself, so "landed" means when it reached the queue.
    settings = ["-p", str(PARTITIONS), "-c", "message.timestamp.type=LogAppendTime"]
    compose("redpanda", "rpk", "topic", "create", TOPIC, *settings)
    say(f"topic {TOPIC}, {PARTITIONS} partitions")


def prove():
    job = start_job(JOB, DATABASE, JOB_LOG)
    time.sleep(25)
    feed = send("--cohort", COHORT, "--minutes", "2")
    time.sleep(60)
    kill_job(job)
    say(f"job killed with kill -9 while the feed runs; {query('SELECT landed FROM check_rows', DATABASE)} rows stored")
    job = start_job(JOB, DATABASE, JOB_LOG)
    if feed.wait() != 0:
        raise SystemExit("FAILED: the feed stopped with an error")
    wait_until_stored()
    save_topic_as_files()
    check("1. live feed, job killed and restarted")
    say(
        "    seconds from queue to queryable, median, worst, files over 30 s: "
        + query(
            "SELECT round(percentile_cont(0.5) WITHIN GROUP (ORDER BY seconds)::numeric, 1), round(max(seconds), 1),"
            " count(*) FILTER (WHERE seconds > 30) FROM file_latency",
            DATABASE,
        )
    )
    original = fingerprint(DATABASE)

    if send("--replay", str(FOLDER)).wait() != 0:
        raise SystemExit("FAILED: the re-upload stopped with an error")
    wait_until_stored()
    kill_job(job)
    save_topic_as_files()
    check("2. files sent again, onto the topic")
    check_unchanged(original, DATABASE)

    compose("spark", "rm", "-rf", CHECKPOINT)
    run_to_end()
    check("3. checkpoint deleted, whole topic read again")
    check_unchanged(original, DATABASE)

    # Batches far smaller than a file, so that nearly every file is split between batches.
    compose("spark", "rm", "-rf", CHECKPOINT)
    run_to_end("--max-rows", "60", database=SMALL_BATCHES)
    check("4. same topic in batches of 60 rows", SMALL_BATCHES)
    say("PASSED: nothing lost, nothing counted twice")


def main():
    start_run()
    require_idle_spark()
    JOB_LOG.unlink(missing_ok=True)
    prepare()
    try:
        prove()
    finally:
        kill_jobs()  # a test that fails halfway must not leave its job running


if __name__ == "__main__":
    main()
