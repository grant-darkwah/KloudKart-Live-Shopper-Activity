-- Stamp the files of the batch just committed: only from now on can anyone query their rows.
-- Returns the files stamped, their rows, and the slowest file's seconds from landing to queryable.
WITH marked AS (
    UPDATE landed_files SET queryable_at = clock_timestamp()
    WHERE queryable_at IS NULL
    RETURNING data_rows, extract(epoch FROM queryable_at - landed_at) AS seconds
)
SELECT count(*), coalesce(sum(data_rows), 0), coalesce(max(seconds), 0)
FROM marked;
