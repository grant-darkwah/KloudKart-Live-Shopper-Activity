-- Every table and view the pipeline writes. Safe to run again: nothing is dropped.

-- Category of each known product. No catalogue was supplied, so this comes from the feed, where
-- correctly spelled labels never disagree (see deliverables/data_findings.md, F-05).
CREATE TABLE IF NOT EXISTS products (
    product_id text PRIMARY KEY,
    category   text NOT NULL
);

INSERT INTO products (product_id, category)
SELECT id::text,
       CASE WHEN id <= 9008 THEN 'Phones and Accessories'
            WHEN id <= 9014 THEN 'Appliances'
            WHEN id <= 9020 THEN 'Fashion'
            ELSE 'Groceries' END
FROM generate_series(9001, 9026) AS id
ON CONFLICT (product_id) DO NOTHING;

-- One row per real event. The key is a hash of the 12 original columns, event ID included, because
-- the feed reuses IDs for different events (F-04).
CREATE TABLE IF NOT EXISTS events (
    event_key       uuid PRIMARY KEY,
    event_id        text NOT NULL,
    event_time      timestamptz NOT NULL,
    kind            text NOT NULL CHECK (kind IN ('view', 'cart', 'purchase')),
    category        text NOT NULL,
    product_id      text,
    session_id      text,
    customer_id     text,
    quantity        integer CHECK (quantity > 0),           -- blank when unusable
    unit_price_ghs  numeric(12, 2) CHECK (unit_price_ghs > 0), -- blank when unusable
    device          text,
    city            text,
    ab_variant      text,
    raw_event_type  text NOT NULL,
    raw_category    text,
    raw_quantity    text,
    raw_unit_price  text,
    raw_currency    text,
    source          text NOT NULL,
    position        bigint NOT NULL,
    batch_file      text NOT NULL,
    landed_at       timestamptz NOT NULL,
    stored_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS events_by_time ON events (event_time);

-- What Nana watches: counts by the minute the event happened, not the minute it arrived.
CREATE TABLE IF NOT EXISTS scoreboard_minute (
    minute     timestamptz NOT NULL,
    category   text NOT NULL,
    city       text NOT NULL,
    views      bigint NOT NULL DEFAULT 0,
    carts      bigint NOT NULL DEFAULT 0,
    purchases  bigint NOT NULL DEFAULT 0,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (minute, category, city)
);

CREATE TABLE IF NOT EXISTS duplicate_rows (
    source     text NOT NULL,
    position   bigint NOT NULL,
    batch_file text NOT NULL,
    event_id   text NOT NULL,
    event_key  uuid NOT NULL,
    reason     text NOT NULL,
    landed_at  timestamptz NOT NULL,
    PRIMARY KEY (source, position)
);

CREATE TABLE IF NOT EXISTS rejected_rows (
    source     text NOT NULL,
    position   bigint NOT NULL,
    batch_file text NOT NULL,
    reason     text NOT NULL,
    raw_line   text NOT NULL,
    landed_at  timestamptz NOT NULL,
    PRIMARY KEY (source, position)
);

-- For the same-file rule when a file's rows arrive in several batches, as they can from a queue. The columns
-- were added later, so they are blank in older rows. Those came from files, which are never split.
ALTER TABLE events ADD COLUMN IF NOT EXISTS contents_key uuid;
ALTER TABLE duplicate_rows ADD COLUMN IF NOT EXISTS contents_key uuid;
CREATE INDEX IF NOT EXISTS events_by_file ON events (batch_file);
CREATE INDEX IF NOT EXISTS duplicate_rows_by_file ON duplicate_rows (batch_file);
CREATE INDEX IF NOT EXISTS duplicate_rows_resent ON duplicate_rows (event_key)
WHERE reason = 'same contents, new ID, same file';

-- How far each source has been read. Reading a file again, after a crash or a lost checkpoint, is
-- recognised here and changes nothing.
CREATE TABLE IF NOT EXISTS source_progress (
    source        text PRIMARY KEY,
    last_position bigint NOT NULL
);

-- queryable_at is set just after the rows are committed, so it never flatters the latency.
CREATE TABLE IF NOT EXISTS landed_files (
    batch_file   text PRIMARY KEY,
    landed_at    timestamptz NOT NULL,
    queryable_at timestamptz,
    data_rows    bigint NOT NULL
);
CREATE INDEX IF NOT EXISTS landed_files_not_queryable ON landed_files (batch_file) WHERE queryable_at IS NULL;

-- Check 1: difference must be 0.
CREATE OR REPLACE VIEW check_rows AS
SELECT landed, events, duplicates, rejected, landed - events - duplicates - rejected AS difference
FROM (SELECT (SELECT coalesce(sum(data_rows), 0) FROM landed_files) AS landed,
             (SELECT count(*) FROM events)                          AS events,
             (SELECT count(*) FROM duplicate_rows)                  AS duplicates,
             (SELECT count(*) FROM rejected_rows)                   AS rejected) AS counts;

-- Check 2: must return no rows. Each row is a scoreboard line that disagrees with the events.
CREATE OR REPLACE VIEW check_scoreboard AS
WITH recounted AS (
    SELECT date_trunc('minute', event_time) AS minute, category, split_part(city, ',', 1) AS city,
           count(*) FILTER (WHERE kind = 'view')     AS views,
           count(*) FILTER (WHERE kind = 'cart')     AS carts,
           count(*) FILTER (WHERE kind = 'purchase') AS purchases
    FROM events
    GROUP BY 1, 2, 3
)
SELECT minute, category, city, s.views, s.carts, s.purchases,
       r.views AS recounted_views, r.carts AS recounted_carts, r.purchases AS recounted_purchases
FROM scoreboard_minute AS s
FULL JOIN recounted AS r USING (minute, category, city)
WHERE (s.views, s.carts, s.purchases) IS DISTINCT FROM (r.views, r.carts, r.purchases);

-- Landed-to-queryable time of each file, in seconds.
CREATE OR REPLACE VIEW file_latency AS
SELECT batch_file, landed_at, queryable_at, data_rows,
       extract(epoch FROM queryable_at - landed_at) AS seconds
FROM landed_files;

-- For Finance to compare with its own figures. Days are Ghana days (UTC). Events have arrived up to 30
-- hours late, so a day is final 36 hours after it ends (ADR-003). Later ones still count, and show.
CREATE OR REPLACE VIEW daily_purchases AS
WITH sales AS (
    SELECT (event_time AT TIME ZONE 'UTC')::date AS day, quantity * unit_price_ghs AS value_ghs, landed_at
    FROM events
    WHERE kind = 'purchase'
)
SELECT day,
       count(*)                                  AS purchases,
       sum(value_ghs)                            AS value_ghs,
       count(*) FILTER (WHERE value_ghs IS NULL) AS purchases_without_value,
       now() >= (day + 1)::timestamp AT TIME ZONE 'UTC' + interval '36 hours' AS is_final,
       count(*) FILTER (WHERE landed_at >= (day + 1)::timestamp AT TIME ZONE 'UTC' + interval '36 hours')
                                                 AS added_after_final
FROM sales
GROUP BY day;
