# ADR-003: Count late events whenever they arrive; call a day final after 36 hours

- **Status:** Accepted
- **Date:** 2026-12-19
- **Decision owner:** Grant Darkwah Darkwah

## Context

A sale at 13:59 can reach us at 14:03, or the next day. Nana wants live numbers and a daily total that
matches Finance. Both cannot be final at the same moment.

Measured from event to file, on 31,489 events in the normal sample with a readable time:

| Arrived within | Share of events | Later than that |
|---|---|---|
| 1 minute | 96.1% | 1,213 |
| 30 minutes | 99.6% | 131 |
| 24 hours | 99.9% | 26 |
| 30 hours | 100% | 0 |

Almost nothing arrives between 30 minutes and 2 hours late (4 events).

## Decision

Every event counts, in the minute it happened, however late it arrives. Two thresholds say how far to
trust a number, and neither drops anything:

- **30 minutes:** a scoreboard minute is provisional until then.
- **36 hours after the day ends:** a day's purchases are final and can be compared with Finance. That is
  the longest delay seen, 30 hours, plus a margin of 6.

A sale arriving after that is still counted, and `daily_purchases` shows it in `added_after_final`.

## Alternatives considered

### Alternative A: drop events later than a limit

- **How it would work:** a 30-minute watermark in Spark.
- **Why it is attractive:** numbers stop changing, and Spark needs little memory.
- **Why rejected:** it would lose 131 events in 20 minutes of normal traffic, with no error. The daily
  total could then never match Finance.

### Alternative B: count late events when they arrive

- **How it would work:** use the landing time instead of the event time.
- **Why it is attractive:** past numbers never change.
- **Why rejected:** a sale would be credited to the wrong minute, the wrong promotion or the wrong day.

## Consequences

- **What this buys:** totals that end up right, and a clear moment to compare them.
- **What this costs:** a number Nana has seen can rise later. Finance waits a day and a half.
- **What it costs the client if I am wrong:** if events can be later than 36 hours, a final day changes.
  The change is visible, not hidden.
- **What would make me revisit this:** any value above 0 in `added_after_final`.

## What this survives

- **Tripling:** yes. It depends on delay, not on volume.
- **A swap to a queue:** yes. It uses the event's own time.
- **A re-upload days later:** yes. Known events are skipped and missing ones are added.
