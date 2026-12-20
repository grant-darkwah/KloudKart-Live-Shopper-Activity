-- Of the files now in the landing folder, those that can be queried, with when they became queryable and
-- how many seconds that took. Only files still in the folder, so that a check stays quick when years are stored.
SELECT batch_file,
       extract(epoch FROM queryable_at)::float8             AS queryable_at,
       extract(epoch FROM queryable_at - landed_at)::float8 AS seconds
FROM landed_files
WHERE batch_file = ANY(%(files)s)
  AND queryable_at IS NOT NULL;
