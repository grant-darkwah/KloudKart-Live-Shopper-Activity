-- Move one staged batch into the real tables. Runs inside a single transaction: all or nothing.

-- 1. Forget rows that were already handled, as happens when a batch is repeated after a crash.
DELETE FROM staged_rows AS staged
USING source_progress AS progress
WHERE staged.source = progress.source AND staged.position <= progress.last_position;

-- 2. Set bad rows aside.
INSERT INTO rejected_rows (source, position, batch_file, reason, raw_line, landed_at)
SELECT source, position, batch_file, reject_reason, raw_line, landed_at
FROM staged_rows
WHERE is_data AND reject_reason IS NOT NULL;

-- 3. Find rows resent in the same file under a new event ID: the first ID seen is the real one.
-- A queue can split a file over several batches, so look at what is already stored from the same file too.
-- It can also deliver a re-upload in another order, so a row once found to be a resend stays one.
CREATE TEMP TABLE valid_rows ON COMMIT DROP AS
WITH continued AS (
    SELECT batch_file FROM staged_rows
    INTERSECT
    SELECT batch_file FROM landed_files
), stored AS (
    SELECT DISTINCT ON (batch_file, contents_key) batch_file, contents_key, event_key
    FROM (
        SELECT batch_file, contents_key, event_key, 1 AS preference
        FROM events JOIN continued USING (batch_file)
        UNION ALL
        SELECT batch_file, contents_key, event_key, 2
        FROM duplicate_rows JOIN continued USING (batch_file)
        WHERE reason = 'exact copy'
    ) AS earlier
    ORDER BY batch_file, contents_key, preference
)
SELECT staged.*,
       staged.event_key <> coalesce(
           stored.event_key,
           first_value(staged.event_key) OVER (
               PARTITION BY staged.batch_file, staged.contents_key ORDER BY staged.position
           )
       ) OR EXISTS (
           SELECT 1 FROM duplicate_rows AS earlier_duplicate
           WHERE earlier_duplicate.event_key = staged.event_key
             AND earlier_duplicate.reason = 'same contents, new ID, same file'
       ) AS is_resent
FROM staged_rows AS staged
LEFT JOIN stored USING (batch_file, contents_key)
WHERE staged.is_data AND staged.reject_reason IS NULL;

-- 4. Store new events. The primary key skips exact copies, in this batch or any earlier one.
CREATE TEMP TABLE new_events (source text, position bigint, minute timestamptz, category text, kind text)
ON COMMIT DROP;

WITH inserted AS (
    INSERT INTO events (
        event_key, event_id, event_time, kind, category, product_id, session_id, customer_id, quantity,
        unit_price_ghs, device, city, ab_variant, raw_event_type, raw_category, raw_quantity,
        raw_unit_price, raw_currency, source, position, batch_file, landed_at, contents_key
    )
    SELECT valid.event_key, valid.event_id, valid.event_time, valid.kind,
           coalesce(product.category, valid.category), valid.product_id, valid.session_id, valid.customer_id,
           valid.quantity, valid.unit_price_ghs, valid.device, valid.city, valid.ab_variant,
           valid.raw_event_type, valid.raw_category, valid.raw_quantity, valid.raw_unit_price,
           valid.raw_currency, valid.source, valid.position, valid.batch_file, valid.landed_at,
           valid.contents_key
    FROM valid_rows AS valid
    LEFT JOIN products AS product USING (product_id)
    WHERE NOT valid.is_resent
    ORDER BY valid.batch_file, valid.position
    ON CONFLICT (event_key) DO NOTHING
    RETURNING source, position, date_trunc('minute', event_time), category, kind
)
INSERT INTO new_events SELECT * FROM inserted;

-- 5. Add only those new events to the scoreboard, so a duplicate can never reach it.
INSERT INTO scoreboard_minute AS board (minute, category, views, carts, purchases)
SELECT minute, category,
       count(*) FILTER (WHERE kind = 'view'),
       count(*) FILTER (WHERE kind = 'cart'),
       count(*) FILTER (WHERE kind = 'purchase')
FROM new_events
GROUP BY minute, category
ON CONFLICT (minute, category) DO UPDATE
SET views      = board.views + excluded.views,
    carts      = board.carts + excluded.carts,
    purchases  = board.purchases + excluded.purchases,
    updated_at = now();

-- 6. Every valid row that was not stored is a duplicate.
INSERT INTO duplicate_rows (source, position, batch_file, event_id, event_key, contents_key, reason, landed_at)
SELECT valid.source, valid.position, valid.batch_file, valid.event_id, valid.event_key, valid.contents_key,
       CASE WHEN valid.is_resent THEN 'same contents, new ID, same file' ELSE 'exact copy' END,
       valid.landed_at
FROM valid_rows AS valid
LEFT JOIN new_events AS new_event USING (source, position)
WHERE new_event.source IS NULL;

-- 7. Record the files and how far each source has been read.
INSERT INTO landed_files AS landed (batch_file, landed_at, data_rows)
SELECT batch_file, max(landed_at), count(*) FILTER (WHERE is_data)
FROM staged_rows
GROUP BY batch_file
ON CONFLICT (batch_file) DO UPDATE
SET landed_at    = greatest(landed.landed_at, excluded.landed_at),
    data_rows    = landed.data_rows + excluded.data_rows,
    queryable_at = NULL;

INSERT INTO source_progress AS progress (source, last_position)
SELECT source, max(position)
FROM staged_rows
GROUP BY source
ON CONFLICT (source) DO UPDATE
SET last_position = greatest(progress.last_position, excluded.last_position);
