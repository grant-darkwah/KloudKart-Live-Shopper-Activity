# ADR-001: Write each batch to PostgreSQL in one transaction, from one connection

- **Status:** Accepted
- **Date:** 2026-12-19
- **Decision owner:** Grant Sarfo Darkwah

## Context

Each batch changes six tables: events, scoreboard, duplicates, rejected rows, files and progress. Spark
repeats a batch after a crash. If only some of the tables had been written, the repeat would double some
counts and miss others. Nana fears double-counting more than slowness.

## Decision

Spark cleans the rows and hands each batch to one function (`foreachBatch`). It copies them into a
temporary table and moves them into the real tables with SQL, all in one transaction. The same connection
holds a database lock, so a second copy of the job cannot write.

## Alternatives considered

### Alternative A: Spark's built-in database writer

- **How it would work:** Spark appends rows to the tables directly.
- **Why it is attractive:** almost no code, and several connections can write at once.
- **Why rejected:** it can only insert or replace. It cannot skip rows that exist or add to a count, and
  each connection commits separately, so a crash leaves half a batch behind.

### Alternative B: a permanent staging table, merged afterwards

- **How it would work:** Spark writes to a shared staging table and SQL merges it.
- **Why it is attractive:** rows never pass through the single driver process, so it scales further.
- **Why rejected:** leftovers from a crashed batch, or a second copy of the job, could mix into the next
  batch. A temporary table belongs to one transaction and disappears with it.

## Consequences

- **What this buys:** all or nothing. Killing the job while it copied and while it merged left no trace
  (`evidence/duplicate_safety.txt`).
- **What this costs:** every batch passes through one process and one connection, which limits top speed.
  A batch must fit in memory, so it is limited to 1,000 files.
- **What it costs the client if I am wrong:** freshness at volumes above those in the load test, not
  correctness.
- **What would make me revisit this:** the write step taking more than half of the 10 seconds between
  batches.

## What this survives

- **Tripling:** yes. The target held at 4,000 rows per second on 2 CPUs and 4 GB, against 175 for a
  tripled flash sale.
- **A swap to a queue:** yes. The writer does not know where rows came from.
