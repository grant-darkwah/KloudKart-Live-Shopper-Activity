# Data findings — Kloud Kart live feed

**From milestone 1, 19 December 2026.** The pipeline has since stored the
normal and flash-sale samples with exactly the figures below (`tests/compare_with_expected.py`).

## Summary

The feed cannot be loaded as it arrives. Left alone, it would overstate sales value 2.7 times, miss
15% of sales, and count some sales twice. Event IDs are not unique, so the obvious protection against
duplicates (refuse a repeated ID) would delete real events.

| Sample | Command options | Files | Data rows | Rows per second |
|---|---|---|---|---|
| Normal | 20 minutes, real time | 400 | 31,657 | 26.4 |
| Flash sale | `--flash-sale`, 20 minutes, real time | 399 | 68,451 | 57.1 |
| Re-upload | `--replay` on a copy of 400 normal files | 600 | 47,675 | n/a |

All use cohort `cohort_1`. Figures below are for the normal run unless stated, with the flash sale in
brackets.

## Reconciliation

Worked out by `tests/expected_counts.py`, which shares no code with the pipeline.

| Stage | Rows | Delta | Reason |
|---|---|---|---|
| Data rows landed, 400 files | 31,657 | | 32,048 lines less 391 header lines |
| Cut-off rows | 31,578 | -79 | Rejected: fewer than 12 columns |
| Unreadable time | 31,489 | -89 | Rejected: cannot be placed in a minute or a day |
| Exact copies | 31,260 | -229 | Duplicate: same ID and same contents |
| Same contents, new ID, same file | 31,151 | -109 | Duplicate: resent under a new ID |
| **Events stored** | **31,151** | | 31,657 = 31,151 events + 338 duplicates + 168 rejected |

| Sample | Landed | Events | Duplicates | Rejected | Difference |
|---|---|---|---|---|---|
| Normal | 31,657 | 31,151 | 338 | 168 | 0 |
| Flash sale | 68,451 | 67,706 | 399 | 346 | 0 |
| Re-upload (answer key) | 47,675 | 31,151 | 16,276 | 248 | 0 |

The re-upload added 16,018 rows and changed no event or scoreboard count.

## Findings, ranked by risk

### F-01: Some prices are in pesewas, not cedis — Severity: Critical

- **What it is:** rows with currency `GHp` carry prices 100 times the product's usual price.
- **How I detected it:** divided every price by the product's most common price. The result is 1 for
  every `GHS` row with a usable price and 100 for every such `GHp` row.
- **Scale:** 365 rows (741), including 12 sales (20), before duplicates are removed.
- **Effect on the client's number:** sales value reads GHS 5.13 million instead of 1.90 million.
- **What I did about it:** divide by 100 and store cedis; keep the original price and currency.
- **Residual risk:** a third currency label would need a rule. Until then its value stays blank.

### F-02: Purchases arrive under four names, one of them `checkout` — Severity: Critical

- **What it is:** `purchase`, `Purchase`, `PURCHASE` and `checkout`. Views and cart adds also have
  several names each (`view`, `View`, `product_view`, `PAGE_VIEW`; `add_to_cart`, `cart_add`,
  `AddToCart`).
- **How I detected it:** counted event types, then looked for shoppers with both `checkout` and
  `purchase` for the same product. There are none, and 126 of 129 checkout pairs had a cart add first.
- **Scale:** 426 of 894 sale rows do not use the plain name `purchase`; 131 are `checkout`.
- **Effect on the client's number:** ignoring `checkout` loses 129 of 883 unique sales (15%).
  Matching only `purchase` loses about half.
- **What I did about it:** decision: map all names to view, cart or purchase. Unknown names are
  rejected with a reason, so a new one is noticed.
- **Residual risk:** that `checkout` means a completed sale is inferred, not documented.

### F-03: The same rows are delivered more than once — Severity: High

- **What it is:** three kinds. Exact copies inside a file; whole files sent again under new names; and
  rows resent in the same file with a new event ID but identical contents.
- **How I detected it:** grouped rows by ID and by contents, and compared re-uploaded files byte for
  byte. All 200 had new names and identical contents.
- **Scale:** 229 exact copies (249) and 109 resends with a new ID (150). A re-upload repeats everything.
- **Effect on the client's number:** 11 sales counted twice from exact copies, 1 more (3) from new-ID
  resends, and every sale again after a re-upload. Remembering file names would prevent none of it.
- **What I did about it:** decision: an event is its ID plus its contents. A row matching another in
  the same file in everything but its ID is also a duplicate.
- **Residual risk:** a few of the 109 may be real repeated views. Another 30 such pairs (123) sit in
  different files and are kept, because chance explains them; none is a sale.

### F-04: Event IDs are reused for different events — Severity: High

- **What it is:** one ID on two rows with different sessions, products and times.
- **How I detected it:** compared the contents of rows sharing an ID.
- **Scale:** 102 IDs (130). Four more IDs differ only in the extra column and are the same event.
- **Effect on the client's number:** refusing repeated IDs would delete real events, including 1 sale
  (3). That would break the match with Finance without any error.
- **What I did about it:** covered by the identity rule in F-03.
- **Residual risk:** anything else at Kloud Kart that treats the ID as unique has this problem.

### F-05: Misspelled categories often name the wrong category — Severity: Medium

- **What it is:** five odd spellings, such as `phones & accessories` and `Groceries ` with a space.
- **How I detected it:** compared each odd label with the category the product has everywhere else.
- **Scale:** 157 rows (358). For the normal run, 111 name the wrong category for the product.
- **Effect on the client's number:** split or wrong lines on the category scoreboard. Correcting only
  the spelling would hide the error.
- **What I did about it:** decision: use the product's category, from a list of the 26 known products.
  Correctly spelled labels never disagree for any of them.
- **Residual risk:** the list comes from the feed, because no catalogue was supplied.

### F-06: Events arrive late, by up to 30 hours — Severity: Medium

- **What it is:** most events land within a minute. One group arrives up to 25 minutes late and a
  smaller one between 1 and 30 hours late.
- **How I detected it:** compared event time with the time in the file name.
- **Scale:** 923 rows over 5 minutes late (2,023), 131 over 30 minutes (254), latest 30.0 hours. 25 of
  the rows over 5 minutes late are sales (61).
- **Effect on the client's number:** dropping late rows loses sales; counting them by arrival puts
  them in the wrong minute or day.
- **What I did about it:** always count them, under the time they happened. ADR-003 sets when a
  period's numbers stop being provisional.
- **Residual risk:** a day's total can still move for more than a day after it ends.

### F-07: Prices that are missing or meaningless — Severity: Medium

- **What it is:** blank, `null`, `N/A`, and the fixed texts `GHS 240.00` and `1,240.00`.
- **How I detected it:** counted prices that are not numbers. The two fixed texts look like formatting
  problems, but they appear on about 20 different products each and match the real price of none.
- **Scale:** 198 unique rows (424), including 7 sales (19).
- **Effect on the client's number:** reading the fixed texts as prices would invent revenue.
- **What I did about it:** count the event, leave its value blank, and mark it.
- **Residual risk:** sales value is understated by those sales, so their number is reported beside it.

### F-08: Quantities of zero or less — Severity: Medium

- **What it is:** quantities of 0, -1 and -2.
- **How I detected it:** counted quantities by event type. Most are on views, which cannot be returned,
  so these are not refunds.
- **Scale:** 172 unique rows (332), including 6 sales (14).
- **Effect on the client's number:** negative sales value if multiplied through.
- **What I did about it:** count the event, leave its value blank, and mark it.
- **Residual risk:** the true quantity is unknown.

### F-09: Times in four formats, some unreadable — Severity: Medium

- **What it is:** plain text, text with a time zone, milliseconds since 1970, and day/month/year
  without seconds. Some are blank, `not_a_date`, or impossible dates.
- **How I detected it:** reduced every time to its pattern and counted the patterns.
- **Scale:** 89 rows unreadable (184), including 2 sales (3).
- **Effect on the client's number:** a reader that knows only one format loses about 20% of events.
- **What I did about it:** read all four; set unreadable ones aside. Decision: no time is guessed.
- **Residual risk:** those sales are missing from the totals until resolved. Events without seconds are
  right to the minute only.

### F-10: Cut-off rows — Severity: Low

- **What it is:** rows with fewer than 12 columns.
- **How I detected it:** counted columns per row.
- **Scale:** 79 rows (162). None (3) is long enough to be recognised as a sale.
- **Effect on the client's number:** a crash, or values in the wrong columns.
- **What I did about it:** set aside with the original text.
- **Residual risk:** some cut before the event type could have been sales.

### F-11: Files without a header, or with an extra column — Severity: Low

- **What it is:** 9 files (8) have no header line. 6 files in the normal run add `ab_variant` at the end.
- **How I detected it:** compared the first line of every file.
- **Scale:** 817 rows in files without a header (1,580); 477 rows with the extra column (1,444).
- **Effect on the client's number:** a reader that always skips line 1 loses 9 events per run.
- **What I did about it:** recognise a header by its contents and read the first 12 columns by position.
- **Residual risk:** a column added in the middle would shift values. Headers are checked for this.

## Looked wrong, is not wrong

| Apparent problem | Why it looks wrong | Why it is actually fine |
|---|---|---|
| File number 1 is missing | Suggests a lost file | Every run starts at 2, and no other number is missing |
| Half-written files might be read | A file could be opened too early | The feed writes a hidden `.partial` file and renames it when complete |
| 42% of events have no customer | Suggests lost data | So do 43% of sales: shoppers who are not signed in |
| The same shopper views a product again within seconds | Suggests duplicates | Such views spread evenly over all gaps, as repeated viewing does |
| A city written as `"Accra, Greater Accra"` | The comma suggests an extra column | It is in quotes, and is one value |

## Could not verify

- That our purchases match Finance: no Finance figures were supplied.
- That `checkout` means a completed sale.
- Which products the 96 rows with unknown five-digit IDs belong to (208). Every usable price among them
  equals that of a known product in the same category, so the ID is probably wrong and the category
  right. They are counted under their own category label.
- Why about 10% of events come from Lagos, which is in Nigeria, with prices in cedis. City does not
  affect any count Nana asked for, so it is stored as received.
- 125 rows have no product (291) and 127 have no session. They are counted by their category label.

## How to reproduce

The outputs behind the figures above are saved in `evidence/data_findings/`, with customer and session
numbers hidden. A new run follows the same patterns but not the same counts, because the feed uses the clock.

```
python3 event_generator.py --cohort cohort_1 --out samples/normal
python3 event_generator.py --cohort cohort_1 --out samples/flash --flash-sale
cp -r samples/normal samples/replay
python3 event_generator.py --replay samples/replay --out samples/replay
python3 investigation/profile_feed.py samples/normal
python3 investigation/examine_oddities.py samples/normal
python3 investigation/test_explanations.py samples/normal
python3 investigation/decision_evidence.py samples/normal
python3 tests/expected_counts.py samples/normal
```
