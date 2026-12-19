# ADR-005: Keep the landing folder; move to a queue only when a second consumer needs the events

- **Status:** Accepted
- **Date:** 2026-12-19
- **Decision owner:** Grant Sarfo Darkwah

## Context

Someone suggested a queue. Nana does not need one now, but does not want to pay for a rewrite later. So the
same Spark job was run on a Redpanda topic (Kafka API) with three partitions, and treated as badly as the
folder version: killed under a live feed, sent a re-upload, its checkpoint deleted, and everything read again
in batches of 60 rows. Every result matched an answer key made by reading the topic without Spark. Evidence:
`evidence/queue_safety.txt`.

Delay was no different: at the normal rate the slowest of 60 batches took 15.9 seconds (2 CPUs, 4 GB).

**What changed in the code**

| Part | Change |
|---|---|
| Reader | One new function that returns the same columns as the folder reader |
| Job | Two new options: which topic, and the most rows per batch |
| Cleaning rules, and the Python that writes to the database | None |
| Tables | One extra column on two tables, and three indexes |
| SQL that stores a batch | **The same-file rule had to be rewritten** |

The last line matters most. A row resent in the same file under a new ID was found by looking inside one
batch, which is safe while a whole file arrives at once. A queue splits a file between batches. With the old
rule, the same topic gave 3,180 events instead of 3,177. **Both of our built-in checks still passed.** Only
the separate answer key showed the error.

## Decision

Keep the landing folder. The job can read from a queue by changing its start options, so nothing needs
rebuilding later.

**Dated recommendation:** do not introduce a queue before the fashion sale. Look at it again on 1 March 2027,
or sooner if a second system needs the same events live, or the storefront can no longer write files.

If we do move:

- **Partitions: 3.** Messages are keyed by session, so one shopper's events stay in order. Order between
  partitions is lost, and nothing here depends on it. More partitions would not make this job faster, because
  it writes through one connection. Adding some later sends sessions to other partitions, which is harmless
  here.
- **Retention: 7 days,** the default on our test queue. It must be longer than the longest time the job could
  be down, including a holiday weekend. A message that expires unread is gone. Spark then stops with an
  error instead of skipping it, and we keep that setting.
- **Time stamp: set by the queue, not the sender,** so that "landed" means when it reached us.

## Where the position is recorded, and why it matters

| Place | What it holds | If it is lost |
|---|---|---|
| Spark's checkpoint | The next offset to read in each partition | Spark reads from the oldest message still kept |
| `source_progress` in PostgreSQL | The last offset stored for each partition, saved in the same transaction as the rows | Cannot be lost without the rows themselves |

Only the second makes a repeat harmless, because rows and position are saved together or not at all. The
queue itself is not told our position, so its own tools will not show how far behind we are.

**One new danger:** offsets start again at 0 if a topic is deleted and created under the same name. The
database would take the new messages for old ones and skip them. Never reuse a topic name.

## Alternatives considered

### Alternative A: move to a queue now

- **How it would work:** the storefront publishes each event, and the folder goes away.
- **Why it is attractive:** several systems can read the same events, there is no folder to list or tidy, and
  events need not wait to be put in a file.
- **Why rejected:** one more service to run, patch and watch, with a limit of 1.5 GB of memory in our test. It
  solves no problem Nana has today. The folder held 30 seconds at over 20 times a tripled flash sale.

### Alternative B: let the queue remove duplicates

- **How it would work:** use the queue's exactly-once features.
- **Why it is attractive:** it sounds like the guarantee Nana wants.
- **Why rejected:** it stops a sender's own retry from being stored twice. A re-uploaded afternoon is a new set
  of messages, and the queue would accept it.

## Consequences

- **What this buys:** nothing more to run before the sale, and a tested way to switch.
- **What this costs:** events wait to be written to a file, and old files must be moved out of the folder.
- **What it costs the client if I am wrong:** a few weeks with the folder while a second system waits for
  live events. No count would be wrong.
- **What would make me revisit this:** a second consumer, more than about 4,000 rows per second, or the web
  team changing how the storefront sends events.

Still to build before a real switch: the freshness monitor watches the folder, so it would need to ask the
queue how much is waiting. The runbook and the daily recount also start from files.

## What this survives

- **Tripling:** yes, with the folder or the queue.
- **A swap to a queue:** tested here. Counts stayed exact after the same-file rule was rewritten.
