# AI Usage Statement

**Name:** Grant Sarfo Darkwah
**Lab / deliverable:** Module 5B, Live Shopper Activity at Kloud Kart
**Date:** 19 December 2026

## 1. Tools

Claude Code, an AI assistant that works in the terminal. It could read and change the project's files, run commands
and start the containers on my computer. It stopped after each milestone for my review and committed only after I
agreed.

## 2. What I used it for

- **Planning:** I brought the brief in parts and we worked through it together. The assistant wrote the plan, and I
  approved it before any code was written.
- **Code and tests:** the assistant wrote them, in pieces, and explained each one to me. I was new to streaming.
- **Data investigation:** the assistant wrote and ran the scripts. I decided how each problem should be handled.
- **Documents:** the assistant drafted the findings, decision records, reports, runbook, post-mortem and memo. I
  reviewed them and edited the decision records.
- **Final review:** the assistant checked the project against eight quality areas I gave it, and against the rules of
  a checker written by a colleague.

**Decisions that were mine:**

- `checkout` counts as a purchase.
- A row with a new ID is a duplicate only if the same file already has the same contents.
- Rows with an unreadable time are set aside, and a product keeps its usual category.
- Spark is not justified at this volume.
- The folder stays, and a queue is looked at again on 1 March 2027.

## 3. What was verified, and how

The assistant ran these checks and showed me the results.

- **Counts:** a separate script recounts every file without using the pipeline. It matched the database after kills,
  re-sent files and a lost checkpoint (`evidence/duplicate_safety_after_queue_change.txt`).
- **Speed:** two 20-minute runs and a load test in steps (`evidence/latency_20_minute_runs.txt`,
  `loadtest/results/`).
- **Alert and recovery:** shown on a live feed (`evidence/freshness_alert.txt`, `evidence/drill_1_rehearsal.txt`).
- **Instructions:** followed from an empty folder (`evidence/clean_rebuild.txt`).

## 4. What was rejected or corrected

- **Refusing repeated event IDs.** The assistant's first plan treated the ID as unique. I objected that repeated IDs
  with different details might be two separate events. The data showed 102 such IDs in 20 minutes, so an event is now
  recognised by its ID and its contents.
- **A wrong speed limit.** The assistant reported that Spark broke at 4,000 rows per second. Its own tests had been
  running on the same machine. Repeated alone, Spark held 4,000 and broke at 6,000. Both runs are in the report.
- **A rule that failed on a queue.** The same-file rule counted 3 events twice when a file was split between batches.
  Only the separate recount showed it. The rule was rewritten.
- **A proof that could not be repeated.** The cart warning's test needed a database that existed only on my computer.
  It now brings its own data.

## 5. Ownership

I directed this project, made the decisions listed above and reviewed each milestone. Claude wrote the code and
first drafts. I can explain the main design and the decisions, I am still learning the details of the code, and I
take responsibility for what I submit.
