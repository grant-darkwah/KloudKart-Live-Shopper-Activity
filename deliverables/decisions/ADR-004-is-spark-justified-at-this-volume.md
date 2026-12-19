# ADR-004: Is Spark justified at this volume? No

- **Status:** Accepted
- **Date:** 2026-12-19
- **Decision owner:** Grant Sarfo Darkwah

## Context

Nana has heard that Spark is for "big data" and asks whether Kloud Kart has any. The same work was done
twice: by the Spark pipeline, and by one Python script that looks for new files every 5 seconds. They share
the rules and the code that writes to the database, ran under the same limits (2 CPUs, 4 GB), and stored
identical values in every column for both samples.

| Volume | Rows per second | Spark, worst delay | Script, worst delay |
|---|---|---|---|
| Today, normal | 26 (measured) | 21.4 s | not run; see the next step |
| Today, flash sale | 57 (measured) | 25.3 s | not run; see the next step |
| Tripled, normal | 75 | 11.2 s | 5.3 s |
| Tripled, flash sale | 175 | 14.5 s | 5.1 s |
| Highest that held 30 s | | 4,000 | 8,000 |
| First that broke it | | 6,000 | 12,000 |
| Memory at 175 | | 1,127 MB | 23 MB |
| CPUs used at 175 | | 0.42 | 0.03 |

The first two rows include Spark warming up; the others do not.

## Decision

Spark is not justified at today's volume, nor at triple. The simple script meets every requirement we
measured with less delay and about 50 times less memory. Keep the delivered Spark pipeline for the trial,
because it is the one whose recovery has been tested, and move to the script once it has passed the same
crash and re-upload tests.

**The answer flips above about 8,000 rows per second,** where one script no longer keeps up. That is about
45 times a tripled flash sale. Even there, this Spark job on one machine does not help, because it breaks
sooner. Spark would earn its place when the work has to be shared by several machines.

## Alternatives considered

### Alternative A: the simple script

- **How it would work:** one process lists the folder every 5 seconds, cleans the new files and writes them
  in one transaction. The database is its only bookmark.
- **Why it is attractive:** it starts in under a second, where Spark needs about 20 and had new rows saved 37
  seconds after a crash. There is no checkpoint to manage, so a scoreboard change is simpler. Any Python
  developer can maintain it.
- **Why rejected:** not rejected, recommended next. It is not delivered today because the trial asks for a
  streaming pipeline, and because the script has not been through the crash tests.

### Alternative B: stay with Spark for good

- **How it would work:** keep what is built.
- **Why it is attractive:** it works, is tested, and holds 30 seconds at over 20 times a tripled flash sale. It
  reads from a queue with little change, has a monitoring page, and can spread over several machines.
- **Why rejected:** over 1 GB of memory and a tool few people know, for capacity Kloud Kart will not use.

### Alternative C: the developer's idea, checking every minute

- **How it would work:** the same script on a one-minute timer.
- **Why it is attractive:** the least work for the machine.
- **Why rejected:** a file can wait 60 seconds before anyone looks, which breaks the 30-second target. The
  idea is right and only the interval is wrong: 5 seconds cost 3% of one CPU.

## Consequences

- **What this buys:** a smaller system that recovers faster and is easier to hand over.
- **What this costs:** reading from a queue would have to be written for the script. Spark has it built in.
- **What it costs the client if I am wrong:** freshness during a peak far above any forecast, until we move
  back. Both designs recognise stored files from the same database, so either should be able to take over
  from the other. That hand-over has not been tested.
- **What would make me revisit this:** sustained traffic above 4,000 rows per second, half the script's limit;
  or a need to combine several live feeds.

One thing favours the script in this test. To keep counts exact, each batch is written through one
connection (ADR-001), so Spark could not spread out the writing. A different design could raise Spark's
limit, but not change the answer at 175 rows per second.

## What this survives

- **Tripling:** yes, both designs, with room to spare.
- **A swap to a queue:** Spark with a small change; the script with a new reading part. A queue is not needed
  for speed at this volume.
