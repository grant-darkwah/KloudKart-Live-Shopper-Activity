"""Write one batch to PostgreSQL so that all of it counts, exactly once, or none of it does."""

import logging
import time
from pathlib import Path

import psycopg

from lib.validate import STAGED_COLUMNS

SQL_FOLDER = Path(__file__).parent.parent / "sql"
WRITER_LOCK = 52026  # any fixed number: whoever holds it is the one allowed writer
log = logging.getLogger("writer")


def load_sql(name):
    return (SQL_FOLDER / name).read_text(encoding="utf-8")


class BatchWriter:
    """Holds the database connection, and with it the right to be the only writer."""

    def __init__(self):
        # The address and login come from the PG* environment variables, never from code.
        self.connection = psycopg.connect(autocommit=True)
        locked = self.connection.execute("SELECT pg_try_advisory_lock(%s)", (WRITER_LOCK,)).fetchone()[0]
        if not locked:
            raise SystemExit("Another copy of the job is already writing to this database. Stop it first.")
        with self.connection.transaction():
            self.connection.execute(load_sql("schema.sql"))
        self.stage_sql = load_sql("stage.sql")
        self.merge_sql = load_sql("merge.sql")

    def write(self, rows, batch_id):
        """Store a batch given as rows in STAGED_COLUMNS order."""
        started = time.monotonic()
        with self.connection.transaction():
            self.connection.execute(self.stage_sql)
            with self.connection.cursor() as cursor:
                with cursor.copy(f"COPY staged_rows ({', '.join(STAGED_COLUMNS)}) FROM STDIN") as copy:
                    for row in rows:
                        copy.write_row(row)
                cursor.execute(self.merge_sql)
            new_events = self.connection.execute("SELECT count(*) FROM new_events").fetchone()[0]
        files, data_rows, slowest = self._mark_queryable()
        log.info(
            "batch=%s files=%s rows=%s new_events=%s slowest_file_s=%.1f write_s=%.1f",
            batch_id,
            files,
            data_rows,
            new_events,
            slowest,
            time.monotonic() - started,
        )

    def _mark_queryable(self):
        """Stamp files after the commit: only then can anyone query their rows."""
        return self.connection.execute(
            """
            WITH marked AS (
                UPDATE landed_files SET queryable_at = clock_timestamp()
                WHERE queryable_at IS NULL
                RETURNING data_rows, extract(epoch FROM queryable_at - landed_at) AS seconds
            )
            SELECT count(*), coalesce(sum(data_rows), 0), coalesce(max(seconds), 0) FROM marked
            """
        ).fetchone()
