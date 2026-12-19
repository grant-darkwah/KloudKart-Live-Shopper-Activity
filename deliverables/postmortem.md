# Post-mortem: the streaming job was killed halfway through a batch

- **Date of incident:** 19 December 2026, 17:39 to 17:42 (Ghana time, UTC)
- **Type:** our own rehearsal of Drill 1 on the live pipeline, not the instructor's drill
- **Written by:** Grant Sarfo Darkwah, 19 December 2026
- **Measured on:** a streaming job limited to 2 CPUs and 4 GB, on one laptop
- **Evidence:** `evidence/drill_1_rehearsal.txt`

This describes what the system allowed to happen, not who did what.

## Summary

The streaming job was killed while a batch was half written, and did not restart by itself. Nana's
scoreboard stood still for 94 seconds and was up to date again after 97. The system sent an alert 47 seconds
after the failure. The job was started again from the runbook and caught up. A recount of every landed file
found nothing lost and nothing counted twice.

## Timeline

| Time (UTC) | What happened | Source |
|---|---|---|
| 17:38:53 | Live feed starts | Rehearsal log |
| 17:39:21 | Batch 166 is saved: the last one before the failure | Job log |
| 17:39:32 | Batch 167 is half written: events stored, scoreboard not yet updated, nothing committed | Database |
| **17:39:33** | **The job is killed.** Queries see 47,386 events from 632 files | Rehearsal log |
| 17:39:38 | The database has undone the batch. Queries still see 47,386 events from 632 files | Database |
| 17:39:59 | First check over 30 seconds | Monitor log |
| **17:40:20** | **Detected:** third bad check, and the alert email is sent | Monitor log |
| 17:40:21 | Runbook, step 1: the job shows `Exited (137)` | Rehearsal log |
| 17:40:22 | Runbook, step 2: the job is started | Rehearsal log |
| 17:40:56 | Batch 167 is saved, complete this time: 3 files, 188 rows | Job log |
| **17:40:59** | **Caught up:** batch 168 stores the 29 waiting files | Job log |
| 17:42:10 | All-clear email, after one healthy minute | Monitor log |
| 17:44:14 | Recount from the landing folder: difference 0 | Answer key |

- **Time to detect:** 47 seconds.
- **Time to recover:** 86 seconds from the failure, 37 of them after the job was started.

## Effect on Nana's numbers

- **Right throughout.** Nobody saw half a batch. What the scoreboard showed was correct, but old.
- **Frozen for 94 seconds,** from 17:39:21 to 17:40:56, and up to date again at 17:40:59.
- **23 files broke the 30-second target.** The slowest took 94.7 seconds.
- **After recovery:** 57,198 rows landed = 54,414 events + 2,495 duplicates + 289 rejected. The scoreboard
  matched the events in every line.

## What was in flight, and what happened to it

Batch 167: three files with 188 rows. Its events had been written inside a transaction that was never
committed, so the database removed them when the connection closed. Spark had not marked the batch as done,
so after the restart it read the same three files again and saved them once.

## Contributing factors

- Docker restarts a job that crashes, but not one stopped with `docker kill`. Someone had to act.
- Spark took 34 seconds from the start command to its first saved batch.
- The alert waits for three bad checks, so that short problems do not wake anyone. Here that took 20 of the
  47 seconds.

## What went well

- One transaction per batch: no repair was needed.
- The alert came from the system, not from a person noticing.
- The runbook was enough, and the job's own log gave the whole timeline.

## What was lucky

- The person on call acted one second after the email, because the rehearsal was scripted. With a person
  reading and acting, minutes are more likely, and the scoreboard would stay frozen for that time.

## Follow-up actions

| Action | Why | Owner | Due |
|---|---|---|---|
| Have someone who has not seen the code follow the runbook | It has only been followed by its authors | Grant Sarfo Darkwah | Before the trial starts |
| Decide who is on call during the fashion sale, and send alerts to their phone | An inbox nobody is looking at does not help | Nana Adjei | One week before the sale |
| Watch the monitor and the machine from a second machine | If the whole machine stops, no alert is sent | Grant Sarfo Darkwah | Before the trial starts |
| Put the simple script through these same drills | It starts in under a second, which would remove most of the recovery time (ADR-004) | Grant Sarfo Darkwah | After the trial |
