# AGENTS.md: Live shopper activity at Kloud Kart (Module 5B, Spark Structured Streaming)

Read this first. It says what we are building, the rules, and where we are.
Update **Status** whenever a milestone finishes.

**Deadline: Sunday 20 December 2026, 11:59 pm.** Aim to submit early evening.

## Status

| # | Milestone | Planned | State |
|---|---|---|---|
| - | `AGENTS.md` | Sat | Approved by the user, 19 December 2026 |
| 0 | Setup | Sat | Done, signed off 2026-12-19 |
| 1 | Data investigation | Sat | Done, signed off 2026-12-19 |
| 2 | Pipeline | Sat | Done, signed off 2026-12-19 |
| 3 | Duplicate and crash proof | Sat | Done, signed off 2026-12-19 |
| 4 | Freshness alert and first runbook | Sat | Done, signed off 2026-12-19 |
| 5 | Latency and load test | Sat | Done, signed off 2026-12-19. Verdict: Spark is not justified at this volume |
| 6 | Incident drills | Sat | Both rehearsed and signed off 2026-12-19. Instructor's own drills not called yet |
| 7 | ADRs, memo, improvement | Sat | Done; memo checked by the user 2026-12-20 |
| 8 | Clean rebuild and final check | Sat | Done; rebuild passed 2026-12-19, final read by the user 2026-12-20 |
| 9 | Stretch: queue swap | Sat | Done, signed off 2026-12-19. Keep the folder; look again on 1 March 2027 |

## The goal

Nana Adjei, Head of Operations, learns what shoppers did from a report the next morning. During
last month's flash sale, shoppers filled carts without buying, and nobody saw it in time to act.
There is funding for one attempt, and the fashion sale is five weeks out.

Nana wants:

1. Shopper events (views, cart adds, purchases) queryable in under 30 seconds.
2. Numbers to trust: a day's purchases match Finance exactly and nothing is counted twice.
   Double-counting is feared more than slowness.
3. A system that survives late, out-of-order and re-sent files without anyone being called.
4. Proof from a real run, not an assurance.
5. A live scoreboard per category (views, carts, purchases), updated about every minute.
6. To hear from the system, not from a shopper, when numbers stop being fresh.
7. An honest answer on whether Spark is needed at this size.

When goals conflict: **correct counts first, then freshness, then extras.**

## How we work

- Claude writes the code in small pieces. The user evaluates it.
- The user is new to streaming. For each piece: say what and why, run it, show the real result,
  explain new terms, then say what to check.
- Judgement calls belong to the user. Claude brings evidence, options and a recommendation; an ADR
  records the decision.
- Stop for the user's evaluation after each milestone.
- Find data problems by querying the data, not by reading the generator's internals. Never use its
  hidden `--emit-truth` option.
- For each oddity: notice, count, investigate, decide, document, test. Not everything that looks
  wrong is wrong.
- Record measurements and findings as they happen, with the saved output behind them.

## Hard rules

- PostgreSQL is the analytics database. Everything runs on ordinary hardware, with no cloud.
- No password in code, commands, reports, logs, screenshots or committed files. Secrets live only in
  `.env`, which git ignores from before the first commit.
- Never raise the Spark container's limits: 2 CPUs, 4 GB, driver 2 GB.
- Every latency or throughput number states the CPU and memory it was measured on.
- Supplied files stay unmodified. Our additions go in `docker-compose.override.yml`.
- The delivered pipeline is a real streaming query, not a script on a timer.
- Bad rows are set aside with a reason. They are never dropped and never crash the job.
- Claims are proven by a run. Our own rehearsals are never presented as the instructor's drills.

## Targets

| Target | Measured from and to |
|---|---|
| Under 30 seconds | File landing in the folder to its rows being queryable |
| Scoreboard updated at least every minute | New events to changed counts |
| Nothing lost or counted twice | Landing files against the tables, difference 0 |

Event delay (shopper's click to file landing) is reported separately, because we do not control it.

## Design

```
generator -> landing/ -> [reader] -> [validate] -> [one DB transaction per batch] -> PostgreSQL
                            |                                                           ^
                       checkpoint                          monitor (separate) ----------+--> email
```

- **Reader:** the only part that knows where data comes from. It returns source, position, batch
  file, landed time and raw line. It reads whole files, so missing headers and extra columns can be
  handled instead of silently shifting values into the wrong fields.
- **Validate:** explicit types. Bad rows go to `rejected_rows` with the original text and a reason.
- **Write:** one transaction per batch. Insert events, skipping known ones; add only newly
  inserted events to the scoreboard; save duplicates, rejects and file records. All or nothing.
- **Row identity:** (source, position), meaning file and line, or partition and offset for a queue.
  Reading something again never inflates any count.
- **One writer at a time,** enforced by a database lock.
- **Timing:** start with a batch about every 10 seconds and a limit on files per batch, then tune.

| Table | Holds |
|---|---|
| `events` | One row per unique event |
| `scoreboard_minute` | Views, carts and purchases by event minute and category |
| `duplicate_rows` | Repeated deliveries that were skipped |
| `rejected_rows` | Bad rows, original text and reason |
| `landed_files` | When each file landed, when it became queryable, its number of rows |
| `source_progress` | How far each source has been read, so reading it again changes nothing |
| `products` | Category of each known product |

Views: `check_rows`, `check_scoreboard`, `file_latency`, `daily_purchases`.

Known behaviour: Spark passes over a completely empty (0-byte) file, so it never appears in
`landed_files`. The monitor must ignore such files.

Measured on 19 December (Spark 2 CPUs, 4 GB): after `kill -9` under a live feed the job was saving again
in 37 s with nobody involved. Files landing at that moment took up to 39 s, so a crash briefly breaks
the 30-second target.

### Two checks that must always hold

1. rows landed = events + duplicates + rejected
2. scoreboard = the same counts recalculated from `events`

### Decisions so far

| Topic | Decision | Final in |
|---|---|---|
| Where duplicates are remembered | PostgreSQL, permanently. Spark's memory forgets old events and can drop very late purchases | ADR-002 |
| What makes an event unique | Its ID **and** its contents: all 12 original columns together. The feed reuses IDs for different events | ADR-002 |
| Same contents, new ID | Duplicate if in the same file; otherwise a separate event | ADR-002 |
| `checkout` | Counts as a purchase; Nana to confirm | `deliverables/data_findings.md` |
| Unreadable time, cut-off row, unknown event type | Set aside with a reason | `deliverables/data_findings.md` |
| Category | The product's usual category; unknown products keep their corrected label | `deliverables/data_findings.md` |
| Unusable price or quantity | Event counts, value stays blank. Pesewas are converted to cedis | `deliverables/data_findings.md` |
| Late events | Always counted. A measured threshold marks when numbers stop being provisional | ADR-003 |
| Scoreboard | Updated only from newly inserted events, in the same transaction | ADR-002 |

## Environment

- Spark 4.1.3 in local mode and PostgreSQL 16, in Docker. The generator runs on this machine.
- Cohort: `cohort_1`. It seeds the feed, so the spelling must be exact.
- `COMPOSE_PROJECT_NAME=kk5b`.
- PostgreSQL uses port **5435** on this machine; 5432-5434 belong to other projects' databases. Do
  not touch those containers.
- Mailpit (test inbox): profile `alerts`. Redpanda (queue, stretch only): profile `kafka`.
- `docker compose down` keeps the data. `docker compose down -v` deletes it all.

## Commands

Run from this folder.

```
docker compose up -d --build                      # database and streaming job (service "stream")
docker compose logs -f stream                     # one line per batch
docker compose stop stream                        # stop the job; "start" resumes it
python3 event_generator.py --cohort cohort_1 --out landing --minutes 3
python3 tests/compare_with_expected.py landing kloudkart    # database against the answer key
python3 tests/check_odd_rows.py                   # rows and files the feed has not sent yet
docker compose exec monitor python3 jobs/monitor.py --status   # healthy or behind?
python3 tests/check_alert_rules.py                # hours of checks played in a moment
docker compose run --rm -T --no-deps -v "$PWD/tests:/opt/kloudkart/tests:ro" monitor python3 tests/check_cart_watch.py   # cart warning
bash tests/demonstrate_alert.sh                   # freeze the job, watch the alert (about 4 minutes)
bash tests/rehearse_drill_1.sh                    # kill mid-batch, recover from the runbook (about 6 minutes)
bash tests/rehearse_drill_2.sh                    # change the scoreboard, then undo it (about 5 minutes)
.venv/bin/python tests/prove_queue_safety.py      # the same on a queue; start it first with --profile kafka
python3 tests/prove_duplicate_safety.py           # kills, re-sent files, lost checkpoint (about 5 minutes)
```

Alert inbox: http://localhost:8025. Spark UI of the job: http://localhost:4041. Only one copy of the job can write to a database.

## Layout

```
README.md, AGENTS.md, AI-USAGE.md                               start here, this guide, how AI was used
docker-compose.yml, event_generator.py, spark/, .env.example    supplied, unchanged
docker-compose.override.yml                                     our extra services
.env                                                            secrets, ignored by git
jobs/         stream_events.py, simple_poller.py, monitor.py, lib/, sql/
investigation/  scripts behind deliverables/data_findings.md
tests/        answer key, odd rows, replay, kill, lost checkpoint. Shared helpers: stack.py (Python), shared.sh
              (shell), pipeline_code.py (the only way into jobs/). scoreboard_by_city.patch is Drill 2's change
evidence/     saved output of the proofs; final_code/ holds the last run of every test
loadtest/     runner and saved results
deliverables/ the written work: data_findings.md, latency_report.md, runbook.md, postmortem.md,
              client_memo.md, improvement.md, and decisions/ with the ADRs
resources/    templates.md, the headings the documents must use
```

## Milestones

**0. Setup.** Copy the resources, create `.gitignore`, `.env` (the user sets the password) and the
git repository, and start the containers.
Done when Spark can write to and read from PostgreSQL, and git ignores `.env`.

**1. Data investigation.** Run the normal feed, a flash sale and a replay into a sample folder.
Examine headers, columns, IDs, types, times, lateness, categories, prices, file names and half-written
files. Measure normal events per second.
Done when `deliverables/data_findings.md` is drafted with counts and the user has decided each rule.

**2. Pipeline.** Tables, reader, validation, writer and tests.
Done when both checks hold on a live run.

**3. Duplicate and crash proof.** Re-send an afternoon of files; send late and out-of-order files;
kill the job mid-write; lose the checkpoint.
Done when counts are right after each test and the output is saved.

**4. Freshness alert and first runbook.** A separate monitor that survives the job dying. Starting
values: check every 10 seconds, fire after 3 bad checks, clear after 1 healthy minute, remind every
30 minutes. "No files arriving" is a different message from "we are behind".
Done when a paused job causes one alert, then one all-clear. The runbook is written now because the
drills come without warning.

**5. Latency and load test.** A 20-minute normal run and a flash-sale run. Then raise the rate in
steps until freshness breaks or the generator falls short, for Spark and for a simple Python poller
with the same SQL and limits. Use a separate folder, checkpoint and database.
Done when each step records rate asked, rate achieved and latency.

**6. Incident drills.** See below. They interrupt any milestone if the instructor calls them.

**7. ADRs, memo, improvement.** Planned improvement: a "carts filling, nobody buying" warning per
category, the exact signal Nana missed last month.

**8. Clean rebuild and final check.** Rebuild in an empty environment from only the feed and `.env`,
scan for passwords, and the user's final read.

**9. Stretch.** See below.

If time runs short, cut in this order: stretch, size of the improvement, extra load-test repeats.
Never cut the duplicate proof, latency measurements, load test, runbook or drills.

## Incident drills

The instructor picks the moment. If neither is called before submission, we run our own and label
them as rehearsals.

**Drill 1, the job dies mid-batch.** Recover using only the runbook. Reconcile against the feed to
prove nothing was lost or counted twice. Explain what was in flight and what happened to it.

**Drill 2, a change the checkpoint can't absorb.** The instructor gives a change to how the scoreboard
is aggregated. Ship it as a planned switch:

1. Stop at a known batch.
2. Retire the old checkpoint; keep it, do not delete it.
3. Build the new scoreboard for the day so far from `events`.
4. Start on a new checkpoint.
5. Compare old and new totals to prove nothing was skipped or counted twice.

Our totals live in the database, so the old checkpoint might have survived the change. We make the
switch deliberately anyway, and say so.

## Deliverables

Use the exact headings in the shared `resources/templates.md`.

- [x] `deliverables/data_findings.md`: every problem, how it was found, its effect, ranked by danger to revenue,
      every row reconciled, "looked wrong, is not wrong"
- [x] Pipeline and the SQL for every table, reproducible from the feed and `.env`
- [x] `deliverables/decisions/ADR-001`: how we write to PostgreSQL
- [x] `deliverables/decisions/ADR-002`: how events and scoreboard stay duplicate-safe
- [x] `deliverables/decisions/ADR-003`: late data, with a number and the measurement behind it
- [x] `deliverables/decisions/ADR-004`: "Is Spark justified at this volume?", with the volume where the answer flips
- [x] `deliverables/latency_report.md`: landed-to-queryable time, and whether 30 seconds held
- [x] Load test: repeatable, with rate asked, rate achieved and latency per step
- [x] Freshness alert: shown firing and clearing, with who acts and what they do first
- [x] `deliverables/runbook.md`: start, stop, check, healthy or stuck, alert response, both drills, when a
      checkpoint is safe to delete. Followed step by step in the recorded drill rehearsals; not yet by a second
      person
- [x] `deliverables/postmortem.md`: one drill, blameless, with timeline, detection time, impact and owned actions
- [x] `deliverables/client_memo.md`: one page, no tool names, yes or no on re-upload risk, right size or not, what
      we could not verify
- [x] `deliverables/improvement.md`, plus the improvement itself
- [x] Stretch: `deliverables/decisions/ADR-005` on the queue swap

Every ADR also states the cost if we are wrong, and what survives tripling and a swap to a queue.

**Known gap:** no Finance file was supplied, so an exact match with Finance cannot be proven. We prove
purchases match the feed, provide a daily total Finance can check, and say this in the memo.

## Stretch: queue swap

Run the same job on a topic instead of the folder with as little change as possible, land the same
tables, and replay the re-upload onto the topic to prove it is still duplicate-safe. ADR-005 covers
what changed in the code, where the stream position is recorded and why it matters, partitions,
retention, and a dated recommendation. Messages carry no header line, so columns are taken in the
documented order and extra ones follow the twelfth. Never reuse a topic name: its offsets restart at 0.

## Grading rubric, in short

| Area | What good looks like |
|---|---|
| Data diagnosis | Every problem found, categorised, counted and reconciled; ranked by risk |
| Ingestion | A streaming query that keeps running; 30 seconds met and measured |
| Processing | Bad rows quarantined; late data has a defended threshold; duplicate safety proven for events and scoreboard |
| Reasoning | Every judgement call named and defended, with the cost if wrong and real alternatives |
| Load test and Spark ADR | Repeatable; breaking point or generator ceiling found; verdict follows the numbers; simple design treated fairly |
| Freshness alert | Fires and clears on a real run; threshold, check interval and repeats defended; first response stated |
| Incidents | Both drills recovered and reconciled; runbook can be followed cold; blameless post-mortem |
| Client work | A memo Nana can act on without a meeting; one improvement in Nana's terms |
| Queue swap (stretch) | Minimal change, same guarantees, dated recommendation |

## Quality checks

Go through this list before calling any milestone done.

| Check | What it means here |
|---|---|
| Readability, naming & formatting | Clear names, short functions, comments that explain why; Ruff clean |
| Structure & script organization | Reader, validation, writer and monitor kept apart; the pipeline's SQL in `jobs/sql/` (tests keep their short checking queries beside the check); no dead or copied code |
| Correctness, transforms & analytical rigor | Both "must always hold" checks pass; explicit types and time zone; claims backed by saved output |
| Pipeline reliability & orchestration | Restart, replay, late-file and lost-checkpoint tests pass; one writer; clear failures |
| Data quality & schema contracts | Explicit schema, database constraints, a reason on every rejected row, new columns noticed |
| Reproducibility & dependencies | Pinned versions; documented commands work from an empty environment; load test repeatable |
| Data governance & secrets | Password only in `.env`; files, git history and logs scanned; no customer details in reports |
| Documentation & completeness | Template headings filled; documents match the code; no placeholders; every deliverable ticked |
