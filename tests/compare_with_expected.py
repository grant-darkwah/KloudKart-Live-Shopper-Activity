"""Compare what the pipeline stored with the answer key for the same files.

Run: python3 tests/compare_with_expected.py <folder> <database>
"""

import json
import subprocess
import sys
from pathlib import Path

from expected_counts import expected, scoreboard

QUERY = """
SELECT json_build_object(
    'rows', (SELECT json_build_object('landed', landed, 'events', events, 'duplicates', duplicates,
                                      'rejected', rejected) FROM check_rows),
    'reasons', (SELECT json_object_agg(reason, n) FROM (
        SELECT reason, count(*) AS n FROM rejected_rows GROUP BY reason
        UNION ALL SELECT reason, count(*) FROM duplicate_rows GROUP BY reason) AS r),
    'scoreboard', (SELECT json_object_agg(category, json_build_object('cart', c, 'purchase', p, 'view', v)) FROM (
        SELECT category, sum(carts) AS c, sum(purchases) AS p, sum(views) AS v
        FROM scoreboard_minute GROUP BY category) AS s),
    'scoreboard lines that disagree with events', (SELECT count(*) FROM check_scoreboard),
    'files not marked queryable', (SELECT count(*) FROM landed_files WHERE queryable_at IS NULL))
"""


def stored(database):
    command = ["docker", "compose", "exec", "-T", "db", "sh", "-c", f'psql -U "$POSTGRES_USER" -d {database} -At']
    result = subprocess.run(command, input=QUERY, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def main():
    folder, database = Path(sys.argv[1]), sys.argv[2]
    events, outcome, reasons = expected(folder)
    want = {
        "rows": dict(outcome),
        "reasons": dict(reasons),
        "scoreboard": scoreboard(events),
        "scoreboard lines that disagree with events": 0,
        "files not marked queryable": 0,
    }
    have = stored(database)
    for part, value in want.items():
        print("same  " if have[part] == value else "DIFFERS", part, have[part])
        if have[part] != value:
            print("        expected", value)
    if have != want:
        raise SystemExit("FAILED: the database differs from the answer key")
    print("PASSED: the database matches the answer key")


if __name__ == "__main__":
    main()
