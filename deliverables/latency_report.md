# Landed-to-queryable report

## Target

Rows can be queried less than 30 seconds after their file lands.

**It held:** in two 20-minute runs, normal and flash sale, none of 800 files took longer than 25.3 seconds.
It does not hold for files that land while the job is down or restarting.

## Method

- **Hardware / container spec:** Spark container limited to 2 CPUs and 4 GB, driver memory 2 GB. The
  database container has no limit. Everything, the feed included, runs on one laptop: Intel i7-6820HQ, 8
  logical CPUs, 15 GB available to Linux (WSL2).
- **What was timed:** from the file's modification time, which is when the feed finished writing it, to a
  time stamp taken just after the database commit. The stamp comes after the rows are visible, so it can
  only overstate the delay.
- **Runs, warm or cold:** the 20-minute runs started within seconds of the job, so their slowest files
  include Spark warming up. Load-test steps were warmed up first and last 3 minutes each. "Worst" is the
  slowest file. A step fails if any file takes over 30 seconds.
- **Settings:** Spark starts a batch every 10 seconds with at most 1,000 files. The simple script looks
  every 5 seconds with the same limit.
- **How to reproduce:**
  ```
  python3 event_generator.py --cohort cohort_1 --out landing
  docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v since=2026-12-19T15:59:49Z' < loadtest/latency_summary.sql
  docker compose stop stream
  python3 loadtest/run_load_test.py spark 75 175 500 1000 2000 3000 4000 6000
  python3 loadtest/run_load_test.py poller 75 175 500 1000 2000 4000 8000 12000
  docker compose start stream
  ```

## Results

### The pipeline in normal use

| Scenario | Runs | Median | p95 | Worst | Target met? |
|---|---|---|---|---|---|
| Normal feed, 26.4 rows/s, 20 minutes, 400 files | 1 | 5.9 s | 10.4 s | 21.4 s | Yes |
| Flash sale, 57.2 rows/s, 20 minutes, 400 files | 1 | 6.0 s | 10.5 s | 25.3 s | Yes |
| Job killed under a live feed | 1 | n/a | n/a | 39.0 s | **No**, for files landing during the restart |
| Database stopped for 45 s | 1 | n/a | n/a | 77.8 s | **No**, until it caught up |

The two 20-minute runs ran side by side, each in its own container and database. Evidence:
`evidence/latency_20_minute_runs.txt`, `evidence/live_crash_recovery.txt`, `evidence/database_outage.txt`.

### Load test: the Spark pipeline

| Rate asked | Rate achieved | Median | p95 | Worst | Target met? | CPUs used | Memory |
|---|---|---|---|---|---|---|---|
| 75 | 75.3 | 5.9 s | 10.2 s | 11.2 s | Yes | 0.21 | 973 MB |
| 175 | 175.3 | 6.7 s | 11.5 s | 14.5 s | Yes | 0.42 | 1,127 MB |
| 500 | 500.4 | 6.7 s | 11.2 s | 13.1 s | Yes | 0.39 | 1,237 MB |
| 1,000 | 1,000.7 | 7.4 s | 11.8 s | 13.4 s | Yes | 0.51 | 1,406 MB |
| 2,000 | 2,000.5 | 9.2 s | 13.7 s | 16.6 s | Yes | 0.69 | 1,347 MB |
| 3,000 | 3,000.4 | 11.2 s | 18.3 s | 22.2 s | Yes | 0.96 | 1,530 MB |
| 4,000, disturbed | 3,999.8 | 16.2 s | 26.9 s | 33.1 s | No | 1.33 | 1,406 MB |
| 4,000, repeated | 4,000.6 | 11.9 s | 16.8 s | 19.8 s | Yes | 0.98 | 1,362 MB |
| 6,000 | 6,000.5 | 64.5 s | 75.7 s | 78.7 s | **No** | 1.49 | 1,593 MB |

### Load test: the simple script

| Rate asked | Rate achieved | Median | p95 | Worst | Target met? | CPUs used | Memory |
|---|---|---|---|---|---|---|---|
| 75 | 75.3 | 2.5 s | 4.7 s | 5.3 s | Yes | 0.03 | 23 MB |
| 175 | 175.3 | 2.6 s | 4.8 s | 5.1 s | Yes | 0.03 | 23 MB |
| 500 | 500.4 | 2.7 s | 4.9 s | 5.8 s | Yes | 0.04 | 23 MB |
| 1,000 | 1,000.7 | 3.0 s | 5.2 s | 6.6 s | Yes | 0.08 | 23 MB |
| 2,000 | 2,000.5 | 3.6 s | 5.8 s | 8.0 s | Yes | 0.14 | 23 MB |
| 4,000 | 3,996.1 | 4.4 s | 6.8 s | 11.9 s | Yes | 0.25 | 24 MB |
| 8,000 | 8,000.4 | 7.7 s | 12.0 s | 16.5 s | Yes | 0.56 | 24 MB |
| 12,000 | 12,000.6 | 58.1 s | 97.1 s | 102.1 s | **No** | 0.63 | 24 MB |

Rates are rows per second. The generator kept up at every step, so each limit is the design's own. After
every step, rows landed equalled events + duplicates + rejected, and the scoreboard matched the events.
At 12,000 that covers the rows stored by then: 4,539 files were still waiting a minute after the feed
stopped. Full figures: `loadtest/results/`.

**Why Spark breaks at 6,000:** that rate lands 1,000 files about every 13 seconds, and a batch of 1,000 took 11
to 20 seconds (`loadtest/results/spark_limit_batches.txt`). The job falls behind and cannot catch up.

### From a queue instead of the folder

The same job reading a topic with three partitions, under the same limits. Time runs from the queue's own
stamp to queryable.

| Scenario | Runs | Median | p95 | Worst | Target met? |
|---|---|---|---|---|---|
| Normal feed, 26.5 rows/s, 3 minutes, 60 batches | 1 | 6.4 s | 11.1 s | 15.9 s | Yes |
| Job killed under a live feed | 1 | 9.8 s | n/a | 46.8 s | **No**, for 6 batches around the restart |

### Checked again after the queue change

Supporting a queue added three indexes and a check to the SQL that stores a batch, so two folder steps were
repeated with the final code. The change is within normal variation.

| Rate asked | Rate achieved | Median | p95 | Worst | Target met? | CPUs used | Memory |
|---|---|---|---|---|---|---|---|
| 175 | 175.3 | 6.1 s | 10.7 s | 13.1 s | Yes | 0.30 | 1,283 MB |
| 4,000 | 4,000.5 | 12.4 s | 17.8 s | 20.4 s | Yes | 0.99 | 1,421 MB |

## Before / after

| Query / stage | Before | After | Change |
|---|---|---|---|
| Spark catching up on 100 files per batch, time between batches | 7-11 s for about 7,900 rows | 4-5 s for about 16,700 rows | Stopped Spark from starting one small task per file to check the list |
| Script, cleaning 31,657 rows | 4.5 s | 2.5 s | Faster date parsing |

## Caveats

- **The first 4,000 step was disturbed** by other tests on the same machine. It was repeated with nothing
  else running. Both are shown.
- Each step ran once, apart from 175 and 4,000. Limits are ranges: 4,000 to 6,000 for Spark, 8,000 to 12,000 for the
  script.
- The feed and the database share the machine with the job, so a separate server could do better or worse.
- The two designs check at different intervals. That explains up to 5 seconds of the difference in delay.
- The landing folder held at most 27,000 files. A normal day adds about 28,800, so old files should be moved
  out weekly (`runbook.md`, "Tidy the landing folder"). Months of files in one folder were not tested.
