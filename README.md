# Kloud Kart live shopper activity

Shopper events from the storefront, queryable within 30 seconds of landing, with a live scoreboard of
views, carts and purchases per category. Nothing is counted twice, even when files are sent again.

## Key results

Measured on 19 December 2026. The job had 2 CPUs and 4 GB of memory, on one laptop.

| Question | Answer |
|---|---|
| Are events queryable within 30 seconds? | Yes. The slowest of 800 files took 25.3 seconds. A crash breaks this until the job has caught up |
| Can a re-sent afternoon be counted twice? | No, neither in the events nor on the scoreboard |
| Does anyone hear when numbers go stale? | Yes, by email, 40 to 50 seconds after the job stops |
| Is Spark needed at this volume? | No. A simple script kept up to 8,000 rows per second, and a tripled flash sale is 175 |
| Do purchases match Finance? | Not proven: no Finance figures were supplied. They match the storefront's files exactly |

**The one improvement beyond the brief:** an email to Nana when a category's carts fill up but few people buy,
which is what went unseen last month. See `deliverables/improvement.md`.

## Deliverables

| Start here | For |
|---|---|
| `deliverables/client_memo.md` | The answer for Nana, on one page |
| `deliverables/data_findings.md` | What is wrong with the feed, and every row accounted for |
| `deliverables/latency_report.md` | Whether 30 seconds held, and the load test |
| `deliverables/decisions/` | Five decision records, including "Is Spark justified at this volume?" |
| `deliverables/runbook.md` | How to run, check and repair the system |
| `deliverables/postmortem.md` | What happened when the job was killed mid-batch |
| `deliverables/improvement.md` | The warning when carts fill but few people buy |
| `AI-USAGE.md` | How AI was used, and what was checked |
| `evidence/` | Saved output of the runs that the documents refer to |

## Start it

You need Docker with Compose 2.24.4 or later, Python 3.10 or later, and about 8 GB of free memory
for the containers. The scripts use only Python's standard library, except the queue test.

1. Create your settings: `cp .env.example .env && chmod 600 .env`
2. In `.env`, set `POSTGRES_PASSWORD` and `PGPASSWORD` to the same new password, letters and numbers only. If
   port 5432 is taken, change `POSTGRES_PORT`.
3. Start everything: `docker compose up -d --build`
4. Send events for 3 minutes: `python3 event_generator.py --cohort cohort_1 --out landing --minutes 3`
5. Look at the state: `docker compose exec monitor python3 jobs/monitor.py --status`

| Page | Address |
|---|---|
| Alert inbox | http://localhost:8025 |
| The streaming job | http://localhost:4041 |

Every port opens on this computer only. The inbox and the Spark page have no login, so do not open them to a
network. The database asks for the password in `.env`.

## Query it

```
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

```sql
-- The scoreboard for the last hour
SELECT category, sum(views) AS views, sum(carts) AS carts, sum(purchases) AS purchases
FROM scoreboard_minute
WHERE minute >= now() - interval '1 hour'
GROUP BY category;

-- Purchases per day, for Finance
SELECT * FROM daily_purchases;
```

## Check it

| Command | Shows |
|---|---|
| `python3 tests/compare_with_expected.py landing kloudkart` | The database matches a separate recount of the files |
| `python3 tests/check_odd_rows.py` | Rows the feed has not sent yet are handled |
| `python3 tests/check_alert_rules.py` | When alerts fire, repeat and clear |
| `tests/check_cart_watch.py`, started as its first lines show | When the cart warning fires, and when it stays silent |
| `bash tests/demonstrate_alert.sh` | The alert firing and clearing on a live feed |
| `bash tests/rehearse_drill_1.sh` | Recovery after a kill in the middle of a batch |
| `bash tests/rehearse_drill_2.sh` | Changing the scoreboard, and undoing it |

To try the job on a queue instead of the folder (decision record 5):

```
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
docker compose --profile kafka up -d --wait redpanda
.venv/bin/python tests/prove_queue_safety.py
```

`python3 tests/prove_duplicate_safety.py` needs sample files first:
`python3 event_generator.py --cohort cohort_1 --out samples/flash --flash-sale --no-wait --max-batches 400`.

Run one test at a time. The tests share the `spark` container, so a second one refuses to start. The three `bash`
scripts run on the live pipeline and add a few minutes of events to it. Every test ends with `PASSED`, or with
`FAILED` and the reason. `COHORT=<name>` in front of a command uses another feed.

## What the evidence shows

Our own runs, on 19 and 20 December 2026. None of them is the instructor's drill.

| File in `evidence/` | Shows |
|---|---|
| `data_findings/` | The output behind every count in the findings, with customer numbers hidden |
| `duplicate_safety.txt` | Kills, a repeated batch, re-sent files and a lost checkpoint change no count |
| `duplicate_safety_after_queue_change.txt` | The same, after the queue was added |
| `queue_safety.txt` | The same on a queue, and the old rule failing there |
| `live_crash_recovery.txt`, `live_kill_and_replay.txt` | The live job killed, recovering by itself |
| `database_outage.txt` | The database stopped for 45 seconds |
| `freshness_alert.txt` | The alert firing and clearing |
| `cart_warning.txt` | The cart warning, and its silence in ordinary traffic |
| `latency_20_minute_runs.txt` | The 30-second target, in normal and flash-sale traffic |
| `drill_1_rehearsal.txt` | Killed mid-batch, recovered from the runbook |
| `drill_2_rehearsal.txt`, `drill_2_after_fix.txt` | The scoreboard changed and changed back. The first exposed an error in the status command; the second is after the repair |
| `tidy_landing_folder.txt` | Old files moved out while the job keeps its place |
| `clean_rebuild.txt` | The whole project built and tested from an empty folder |
| `clean_rebuild_after_tidying.txt`, `queue_safety_after_tidying.txt` | Both proofs repeated after a tidy-up |
| `final_code/` | Every test repeated on 20 December, on the code as submitted |

## Known limits, and what guards each one

| Limit | Guard |
|---|---|
| A crash delays files landing at that moment by up to 39 seconds, over the 30-second target | Docker restarts the job, and the freshness email goes out if it is not back within 40 to 50 seconds (`evidence/live_crash_recovery.txt`) |
| A stopped database delays everything until it returns (77.8 seconds in a 45-second outage) | The email says "the database cannot be read"; the job restarts and catches up by itself (`evidence/database_outage.txt`) |
| Purchases cannot be matched with Finance: no Finance figures were supplied | `daily_purchases` gives Finance one total per day to check; it matches the storefront's files exactly |
| Events arrive up to 30 hours late, so a recent day's totals still change | `daily_purchases` marks a day final 36 hours after it ends, and counts anything added later (ADR-003) |
| `checkout` counts as a purchase until Nana confirms it | Every event keeps its original type, so the totals can be recounted either way |
| A landing folder holding months of files was not tested | The runbook moves files older than two days out each week ("Tidy the landing folder") |
| The cart warning's limits were set on simulated traffic | It stays silent below 30 expected sales; review the limits after the first real promotion |

## Security and personal data

- **Passwords** live only in `.env`, which git ignores. Nothing else holds one; a scan of the files, the history and
  the evidence found none.
- **Every port** opens on this computer only (`docker-compose.override.yml`). The inbox and the Spark pages have no
  login, so they must not be opened to a network.
- **Customer and session numbers** stay in the database. The documents and evidence show counts only, and the
  investigation output has customer numbers hidden.
- **Alerts** go to Mailpit, the test inbox supplied with the lab. A real installation would send them through the
  company's mail server, with a login and encryption.

## Where errors go

- **A bad row** is checked in `jobs/lib/validate.py` and stored in `rejected_rows` with its text and a reason. It
  never stops the job.
- **A failed batch** is undone by the database. The job stops with the full error in its log, Docker restarts
  it, and it repeats the batch.
- **The monitor** logs the reason when it cannot read the database or send an email, and tries again.

To read the logs: `docker compose logs stream monitor`.

## How it works

```
storefront -> landing/ -> read -> clean -> one database transaction per batch -> PostgreSQL
                                                                                     ^
                                                       monitor (separate) -----------+--> email
```

The code is in `jobs/`: `stream_events.py` is the job, `lib/` its parts, `sql/` every table and view, and
`simple_poller.py` the simpler design it was compared with.
