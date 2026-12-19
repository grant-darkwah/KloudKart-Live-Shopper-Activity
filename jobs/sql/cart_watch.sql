-- For each category: are shoppers who add to cart still buying as usual?
-- Compares the last 15 minutes with the 2 hours before them. The newest 2 minutes are left out,
-- because their sales may still be on the way (96 in 100 events arrive within 1 minute).
WITH totals AS (
    SELECT category,
           coalesce(sum(carts)     FILTER (WHERE minute >= %(as_of)s - interval '17 minutes'), 0) AS carts,
           coalesce(sum(purchases) FILTER (WHERE minute >= %(as_of)s - interval '17 minutes'), 0) AS purchases,
           coalesce(sum(carts)     FILTER (WHERE minute <  %(as_of)s - interval '17 minutes'), 0) AS usual_carts,
           coalesce(sum(purchases) FILTER (WHERE minute <  %(as_of)s - interval '17 minutes'), 0) AS usual_purchases
    FROM scoreboard_minute
    WHERE minute >= %(as_of)s - interval '137 minutes'
      AND minute <  %(as_of)s - interval '2 minutes'
    GROUP BY category
)
SELECT category, carts::int, purchases::int,
       (carts * usual_purchases / nullif(usual_carts, 0))::float8 AS expected_purchases
FROM totals
ORDER BY category;
