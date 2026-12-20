"""Compare what the pipeline stored with the answer key for the same files.

Run: python3 tests/compare_with_expected.py <folder> <database>
"""

import argparse
import json
from pathlib import Path

from expected_counts import expected, scoreboard
from stack import query

QUERY = """
SELECT json_build_object(
    'rows', (SELECT json_build_object('landed', landed, 'events', events, 'duplicates', duplicates,
                                      'rejected', rejected) FROM check_rows),
    'reasons', (SELECT json_object_agg(reason, row_count) FROM (
        SELECT reason, count(*) AS row_count FROM rejected_rows GROUP BY reason
        UNION ALL
        SELECT reason, count(*) FROM duplicate_rows GROUP BY reason) AS counted),
    'scoreboard', (SELECT json_object_agg(category, kinds) FROM (
        SELECT category, json_build_object('cart', sum(carts), 'purchase', sum(purchases), 'view', sum(views)) AS kinds
        FROM scoreboard_minute GROUP BY category) AS totals),
    'scoreboard lines that disagree with events', (SELECT count(*) FROM check_scoreboard),
    'files not marked queryable', (SELECT count(*) FROM landed_files WHERE queryable_at IS NULL))
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path, help="folder with every file that has landed")
    parser.add_argument("database")
    arguments = parser.parse_args()
    if not any(arguments.folder.glob("events_*.csv")):
        parser.error(f"no events_*.csv files in {arguments.folder}")
    events, outcome, reasons = expected(arguments.folder)
    want = {
        "rows": dict(outcome),
        "reasons": dict(reasons),
        "scoreboard": scoreboard(events),
        "scoreboard lines that disagree with events": 0,
        "files not marked queryable": 0,
    }
    have = json.loads(query(QUERY, arguments.database))
    for part, value in want.items():
        print("same  " if have[part] == value else "DIFFERS", part, have[part])
        if have[part] != value:
            print("        expected", value)
    if have != want:
        raise SystemExit("FAILED: the database differs from the answer key")
    print("PASSED: the database matches the answer key")


if __name__ == "__main__":
    main()
