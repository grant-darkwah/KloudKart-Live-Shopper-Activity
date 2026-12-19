-- Build the scoreboard again from the stored events, keeping the old one for comparison.
-- Run it only while the streaming job is stopped. See deliverables/runbook.md, "The scoreboard must change".
--
-- For a change of rule, edit the marked parts here, in schema.sql and in merge.sql in the same way.
\set ON_ERROR_STOP on
BEGIN;

-- Refuse to run beside the job: it holds lock 52026 for as long as it is connected.
DO $$
BEGIN
    IF NOT pg_try_advisory_xact_lock(52026) THEN
        RAISE EXCEPTION 'The streaming job is still running. Stop it first: docker compose stop stream';
    END IF;
END $$;

DROP VIEW check_scoreboard; -- it would keep pointing at the old table; the job creates it again
DROP TABLE IF EXISTS scoreboard_minute_old;
ALTER TABLE scoreboard_minute RENAME TO scoreboard_minute_old;

CREATE TABLE scoreboard_minute (
    minute     timestamptz NOT NULL,
    category   text NOT NULL,                                  -- CHANGE HERE: grouping columns
    city       text NOT NULL,
    views      bigint NOT NULL DEFAULT 0,
    carts      bigint NOT NULL DEFAULT 0,
    purchases  bigint NOT NULL DEFAULT 0,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (minute, category, city)                             -- CHANGE HERE
);

INSERT INTO scoreboard_minute (minute, category, city, views, carts, purchases)
SELECT date_trunc('minute', event_time), category, split_part(city, ',', 1),             -- CHANGE HERE
       count(*) FILTER (WHERE kind = 'view'),
       count(*) FILTER (WHERE kind = 'cart'),
       count(*) FILTER (WHERE kind = 'purchase')
FROM events
GROUP BY 1, 2, 3;                                                 -- CHANGE HERE
COMMIT;

-- The totals must be identical in all three rows, whatever the grouping.
SELECT 'old scoreboard' AS source, sum(views) AS views, sum(carts) AS carts, sum(purchases) AS purchases
FROM scoreboard_minute_old
UNION ALL
SELECT 'new scoreboard', sum(views), sum(carts), sum(purchases) FROM scoreboard_minute
UNION ALL
SELECT 'stored events', count(*) FILTER (WHERE kind = 'view'), count(*) FILTER (WHERE kind = 'cart'),
       count(*) FILTER (WHERE kind = 'purchase')
FROM events;
