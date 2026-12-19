# Improvement beyond the brief: "carts are filling, but few are buying"

## The problem it solves

Last month shoppers filled their carts during the flash sale on phone accessories and did not check out.
The scoreboard now shows this, but only to someone who is looking at the right category at the right
moment and knows what is normal.

## What I built

An email to Nana when a category's carts keep filling and its sales do not follow. Every minute, for
each category, it compares the last 15 minutes with the 2 hours before:

- **Expected sales** = recent carts x the share of carts that usually became sales.
- **It warns** when sales stay under half of that for 3 checks in a row.
- **It stays silent** when fewer than 30 sales would be expected, because chance alone could halve a
  small number, and while our own numbers are stale, because missing rows would look like missing sales.
- **It sends** one email, a reminder every 30 minutes, and one when sales are back to normal.

The email says what to check: does checkout work, does the promotion price show in the cart, and if so,
is the discount enough?

| Where | What |
|---|---|
| `jobs/sql/cart_watch.sql` | The comparison |
| `jobs/lib/cart_watch.py` | The rule and the email |
| `jobs/monitor.py` | Runs it every minute |
| `tests/check_cart_watch.py` | The test, with its own sample data. Result in `evidence/cart_warning.txt` |

Tested on three hours of traffic, made by repeating a real 20-minute sample:

| Scenario | Result |
|---|---|
| Ordinary traffic, 46 checks one minute apart | No warning |
| Fashion sales cut to a fifth, carts unchanged | Seen after 11 minutes. No other category warned |

## What it is worth to Nana

A flash sale lasts two hours. Hearing after about 13 minutes, instead of the next morning, leaves most of
the sale to repair checkout or change the discount. Nobody has to watch a screen.

## What it cost

One small database query a minute, and no new service. Its limits:

- It compares with the hours just before. After about two hours of weak sales, weak becomes the new
  normal and the warning ends.
- It says that sales are missing, not why.
- The limits (half, 15 minutes, 30 sales) were chosen on simulated traffic. Review them after the first
  real promotion.
- It has not been tried on a real failed sale, because no data from one was supplied.
