# Memo to Nana

**From:** Grant Sarfo Darkwah
**Date:** 19 December 2026
**Subject:** The live shopper scoreboard works, and it can be simpler

## What I found

You can now see views, carts and purchases per category within seconds. The storefront's feed needed
cleaning first. Left alone, it would have shown 2.7 times the real sales value, because some prices arrive
in pesewas, and missed 15% of purchases, because some arrive under another name.

**Can a re-sent afternoon be counted twice? No,** neither in the events nor on the scoreboard. Each event is
stored once, and only newly stored events are added to the scoreboard. I re-sent 200 files, stopped the
system halfway through saving, and made it read everything again. No count changed.

## What I built

| What you asked for | Status | Evidence |
|---|---|---|
| Activity under 30 seconds old | Yes | Two 20-minute runs: usually 6 seconds, at worst 25 |
| Nothing counted twice | Yes | Recounted separately after every test, difference 0 |
| Copes with late and re-sent files | Yes | Files out of order, events up to 30 hours late |
| Live scoreboard per category | Yes | Updated about every 10 seconds, in your analyst's database |
| Tells us when numbers are old | Yes | Email about 50 seconds after a failure, and again when it clears |
| Matches Finance | Not proven | See below |

I added one thing: an email to you when a category's carts fill up but few people buy, as happened last
month. In a test it took about 13 minutes, in time to act during a two-hour sale.

## What I recommend

1. **Use it for the fashion sale.** It handled over 20 times the traffic of a flash sale after tripling.
2. **Then make it smaller.** It is bigger than you need. You do not have "big data": a much simpler program
   did the same work faster with a fiftieth of the memory. Both run on one ordinary computer, with no cloud
   bill. I suggest switching after the sale, once the simpler one has passed the same failure tests.
3. **Before the sale,** name who receives the alerts, and ask Finance for one day's purchases to compare.

## What I could not stand behind

- **Finance:** I had no figures from them. Our purchases match the feed exactly; whether the feed matches
  Finance is untested. A day's total is final 36 hours after the day ends, because some events arrive late.
- **"Checkout":** I count it as a purchase. If that is wrong, purchases are about 17% too high.
- **Sales without a value:** about 1 in 70 purchases arrives with no usable price or quantity. They are
  counted, but add nothing to sales value.
- **During a failure, numbers stand still.** In a rehearsal they were old for a minute and a half.
- **If the whole computer stops, no email is sent.** It needs a second one to watch it.
- **Real shoppers:** everything was tested on a simulated feed.
