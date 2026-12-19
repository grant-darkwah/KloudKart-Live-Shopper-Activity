-- Move one staged batch into the real tables. Runs inside a single transaction: all or nothing.

-- 1. Forget rows that were already handled, as happens when a batch is repeated after a crash.
DELETE FROM staged_rows AS s
USING source_progress AS p
WHERE s.source = p.source AND s.position <= p.last_position;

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
SELECT s.*,
       s.event_key <> coalesce(
           stored.event_key,
           first_value(s.event_key) OVER (PARTITION BY s.batch_file, s.contents_key ORDER BY s.position)
       ) OR EXISTS (
           SELECT 1 FROM duplicate_rows AS d
           WHERE d.event_key = s.event_key AND d.reason = 'same contents, new ID, same file'
       ) AS is_resent
FROM staged_rows AS s
LEFT JOIN stored USING (batch_file, contents_key)
WHERE s.is_data AND s.reject_reason IS NULL;

-- 4. Store new events. The primary key skips exact copies, in this batch or any earlier one.
CREATE TEMP TABLE new_events (source text, position bigint, minute timestamptz, category text, city text, kind text)
ON COMMIT DROP;

WITH inserted AS (
    INSERT INTO events (
        event_key, event_id, event_time, kind, category, product_id, session_id, customer_id, quantity,
        unit_price_ghs, device, city, ab_variant, raw_event_type, raw_category, raw_quantity,
        raw_unit_price, raw_currency, source, position, batch_file, landed_at, contents_key
    )
    SELECT v.event_key, v.event_id, v.event_time, v.kind, coalesce(p.category, v.category), v.product_id,
           v.session_id, v.customer_id, v.quantity, v.unit_price_ghs, v.device, v.city, v.ab_variant,
           v.raw_event_type, v.raw_category, v.raw_quantity, v.raw_unit_price, v.raw_currency,
           v.source, v.position, v.batch_file, v.landed_at, v.contents_key
    FROM valid_rows AS v
    LEFT JOIN products AS p USING (product_id)
    WHERE NOT v.is_resent
    ORDER BY v.batch_file, v.position
    ON CONFLICT (event_key) DO NOTHING
    RETURNING source, position, date_trunc('minute', event_time), category, split_part(city, ',', 1), kind
)
INSERT INTO new_events SELECT * FROM inserted;

-- 5. Add only those new events to the scoreboard, so a duplicate can never reach it.
INSERT INTO scoreboard_minute AS board (minute, category, city, views, carts, purchases)
SELECT minute, category, city,
       count(*) FILTER (WHERE kind = 'view'),
       count(*) FILTER (WHERE kind = 'cart'),
       count(*) FILTER (WHERE kind = 'purchase')
FROM new_events
GROUP BY minute, category, city
ON CONFLICT (minute, category, city) DO UPDATE
SET views      = board.views + excluded.views,
    carts      = board.carts + excluded.carts,
    purchases  = board.purchases + excluded.purchases,
    updated_at = now();

-- 6. Every valid row that was not stored is a duplicate.
INSERT INTO duplicate_rows (source, position, batch_file, event_id, event_key, contents_key, reason, landed_at)
SELECT v.source, v.position, v.batch_file, v.event_id, v.event_key, v.contents_key,
       CASE WHEN v.is_resent THEN 'same contents, new ID, same file' ELSE 'exact copy' END,
       v.landed_at
FROM valid_rows AS v
LEFT JOIN new_events AS n USING (source, position)
WHERE n.source IS NULL;

-- 7. Record the files and how far each source has been read.
INSERT INTO landed_files AS f (batch_file, landed_at, data_rows)
SELECT batch_file, max(landed_at), count(*) FILTER (WHERE is_data)
FROM staged_rows
GROUP BY batch_file
ON CONFLICT (batch_file) DO UPDATE
SET landed_at    = greatest(f.landed_at, excluded.landed_at),
    data_rows    = f.data_rows + excluded.data_rows,
    queryable_at = NULL;

INSERT INTO source_progress AS p (source, last_position)
SELECT source, max(position)
FROM staged_rows
GROUP BY source
ON CONFLICT (source) DO UPDATE
SET last_position = greatest(p.last_position, excluded.last_position);
