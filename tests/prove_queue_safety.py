"""Run the job on a queue instead of a folder, and try to make it lose or double-count rows.

Reads the topic a second time without Spark, and checks the database against the answer key.
Uses its own topic, checkpoint and databases, so the live data is not touched. About 6 minutes.

    docker compose --profile kafka up -d --wait redpanda
    .venv/bin/python tests/prove_queue_safety.py
"""

import os
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from kafka import KafkaConsumer, TopicPartition

# A topic name is never used twice: its offsets would start again at 0 and look like rows already stored.
TOPIC = f"test-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
SERVERS = f"localhost:{os.environ.get('REDPANDA_KAFKA_PORT', 19092)}"
DATABASE, SMALL_BATCHES = "kk_test_queue", "kk_test_queue_small"
CHECKPOINT = "checkpoints/test_queue"
FOLDER = Path("samples/queue")
HEADER = (
    "event_id,event_time,session_id,customer_id,product_id,category,event_type,quantity,unit_price,currency,device,city"
)
KILL = (
    "for p in /proc/[0-9]*; do grep -qa '[s]tream_events.py' $p/cmdline 2>/dev/null && kill -9 ${p#/proc/}; done; true"
)


def say(text):
    print(f"{datetime.now(timezone.utc):%H:%M:%S}Z {text}", flush=True)


def compose(*arguments, text=None):
    command = ["docker", "compose", "exec", "-T", *arguments]
    return subprocess.run(command, input=text, capture_output=True, text=True, check=True).stdout.strip()


def query(sql, database=DATABASE):
    return compose("db", "sh", "-c", f'psql -U "$POSTGRES_USER" -d {database} -At', text=sql)


def fingerprint():
    """One short text that changes if any event or any scoreboard count changes."""
    return query(
        "SELECT (SELECT md5(string_agg(event_key::text, '' ORDER BY event_key)) FROM events) || ' ' ||"
        " (SELECT md5(string_agg(concat_ws(',', minute, category, views, carts, purchases), ';'"
        " ORDER BY minute, category)) FROM scoreboard_minute)"
    )


def start_job(*options, database=DATABASE):
    job = f"exec spark-submit jobs/stream_events.py --topic {TOPIC} --checkpoint {CHECKPOINT} {' '.join(options)}"
    command = ["docker", "compose", "exec", "-T", "-e", f"PGDATABASE={database}", "spark", "sh", "-c", job]
    return subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_job(*options, database=DATABASE):
    if start_job("--catch-up", *options, database=database).wait() != 0:
        raise SystemExit("FAILED: the job stopped with an error")


def kill_job(job):
    compose("spark", "sh", "-c", KILL)
    job.wait()


def send(*options):
    command = [sys.executable, "event_generator.py", "--sink", "kafka", "--bootstrap", SERVERS, "--topic", TOPIC]
    return subprocess.Popen([*command, *options], stdout=subprocess.DEVNULL)


def rows_on_topic():
    consumer = KafkaConsumer(bootstrap_servers=SERVERS)
    partitions = [TopicPartition(TOPIC, number) for number in range(3)]
    total = sum(consumer.end_offsets(partitions).values())
    consumer.close()
    return total


def save_topic_as_files():
    """Read the topic without Spark and write each batch back as the file it would have been."""
    shutil.rmtree(FOLDER, ignore_errors=True)
    FOLDER.mkdir(parents=True)
    consumer = KafkaConsumer(bootstrap_servers=SERVERS, auto_offset_reset="earliest", consumer_timeout_ms=3000)
    consumer.assign([TopicPartition(TOPIC, number) for number in range(3)])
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
    while int(query("SELECT landed FROM check_rows")) < rows_on_topic():
        if time.time() > deadline:
            raise SystemExit("FAILED: the job did not store everything on the topic")
        time.sleep(1)


def check(label, database=DATABASE):
    result = subprocess.run(
        ["python3", "tests/compare_with_expected.py", str(FOLDER), database], capture_output=True, text=True
    )
    say(f"{label}: {query('SELECT * FROM check_rows', database)} (landed|events|duplicates|rejected|difference)")
    say(f"    {result.stdout.strip().splitlines()[-1] if result.returncode == 0 else result.stdout + result.stderr}")
    if result.returncode:
        raise SystemExit(1)


def prepare():
    for database in (DATABASE, SMALL_BATCHES):
        compose("db", "sh", "-c", f'dropdb -U "$POSTGRES_USER" --if-exists {database}')
        compose("db", "sh", "-c", f'createdb -U "$POSTGRES_USER" {database}')
        schema = Path("jobs/sql/schema.sql").read_text(encoding="utf-8")
        compose("db", "sh", "-c", f'psql -q -U "$POSTGRES_USER" -d {database}', text=schema)
    compose("spark", "rm", "-rf", CHECKPOINT)
    # The queue stamps each message itself, so "landed" means when it reached the queue.
    settings = ["-p", "3", "-c", "message.timestamp.type=LogAppendTime"]
    compose("redpanda", "rpk", "topic", "create", TOPIC, *settings)
    say(f"topic {TOPIC}, 3 partitions")


def main():
    prepare()
    job = start_job()
    time.sleep(25)
    feed = send("--cohort", "cohort_1", "--minutes", "2")
    time.sleep(60)
    kill_job(job)
    say(f"job killed with kill -9 while the feed runs; {query('SELECT landed FROM check_rows')} rows stored")
    job = start_job()
    if feed.wait() != 0:
        raise SystemExit("FAILED: the feed stopped with an error")
    wait_until_stored()
    save_topic_as_files()
    check("1. live feed, job killed and restarted")
    say(
        "    seconds from queue to queryable, median, worst, files over 30 s: "
        + query(
            "SELECT round(percentile_cont(0.5) WITHIN GROUP (ORDER BY seconds)::numeric, 1), round(max(seconds), 1),"
            " count(*) FILTER (WHERE seconds > 30) FROM file_latency"
        )
    )
    original = fingerprint()

    if send("--replay", str(FOLDER)).wait() != 0:
        raise SystemExit("FAILED: the re-upload stopped with an error")
    wait_until_stored()
    kill_job(job)
    save_topic_as_files()
    check("2. files sent again, onto the topic")
    say(f"    events and scoreboard unchanged: {fingerprint() == original}")

    compose("spark", "rm", "-rf", CHECKPOINT)
    run_job()
    check("3. checkpoint deleted, whole topic read again")
    unchanged = fingerprint() == original
    say(f"    events and scoreboard unchanged: {unchanged}")

    # Batches far smaller than a file, so that nearly every file is split between batches.
    compose("spark", "rm", "-rf", CHECKPOINT)
    run_job("--max-rows", "60", database=SMALL_BATCHES)
    check("4. same topic in batches of 60 rows", SMALL_BATCHES)
    if not unchanged:
        raise SystemExit("FAILED: a repeat changed the events or the scoreboard")
    say("PASSED: nothing lost, nothing counted twice")


if __name__ == "__main__":
    main()
