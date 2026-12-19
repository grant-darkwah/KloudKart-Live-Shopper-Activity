# ADR-002: Recognise an event by its ID and contents, and let the database refuse repeats

- **Status:** Accepted
- **Date:** 2026-12-19
- **Decision owner:** Grant Sarfo Darkwah

## Context

Whole afternoons of files are sent again under new names. Rows are also repeated inside files, sometimes
with a new ID. And 102 IDs in a 20-minute sample belong to two different events, so the ID alone cannot
be trusted (`data_findings.md`, F-03 and F-04). Both the events and the scoreboard must stay right.

## Decision

1. An event's key is a hash of its 12 original columns, ID included. It is the primary key of `events`.
2. A row that matches another in the same file in everything but its ID is also a duplicate.
3. Only rows that were really inserted are added to the scoreboard, in the same transaction.
4. The database remembers how far each file was read, so reading it again changes nothing.

## Alternatives considered

### Alternative A: refuse repeated event IDs

- **How it would work:** the event ID is the primary key.
- **Why it is attractive:** simple, and what most people would expect.
- **Why rejected:** it deletes real events without an error, including 1 sale in the normal sample and 3
  in the flash sale.

### Alternative B: let Spark remember what it has seen

- **How it would work:** Spark drops duplicates and keeps the scoreboard counts in its own memory, saved
  in the checkpoint.
- **Why it is attractive:** built in, and it is the textbook design.
- **Why rejected:** Spark must forget old events at some point, the watermark. After that a late sale is
  dropped without an error, while events here arrive up to 30 hours late. Losing the checkpoint would
  also lose the counts, and changing the scoreboard would make the checkpoint unusable.

### Alternative C: remember file names

- **How it would work:** skip a file whose name was seen before.
- **Why it is attractive:** cheap.
- **Why rejected:** re-sent files have new names. It would have stopped none of the 200 tested.

## Consequences

- **What this buys:** a plain yes. Scrambled order, two kills, a repeated batch, 200 re-sent files and a
  deleted checkpoint left every event and every scoreboard count unchanged
  (`evidence/duplicate_safety_after_queue_change.txt`).
- **What this costs:** the key index grows with the events and is checked for every row. A few real
  repeated views in the same file and second may be skipped.
- **What it costs the client if I am wrong:** if same-file twins are real, about 0.3% of events are
  missing, including 1 sale in 883 in the normal sample.
- **What would make me revisit this:** the web team guaranteeing unique IDs, or the index no longer
  fitting in the database's memory.

## What this survives

- **Tripling:** yes. The work per row grows slowly with the size of the table.
- **A swap to a queue:** yes for the key and the scoreboard. Progress becomes partition and offset, which
  the same table holds. The same-file rule had to be rewritten, because a queue can split one file's rows
  over two batches. It now also looks at rows already stored from the same file (ADR-005).
- **A change to the scoreboard:** it can be rebuilt from `events` at any time.
