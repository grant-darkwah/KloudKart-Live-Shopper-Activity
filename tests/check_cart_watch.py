"""Check the cart warning: silent on ordinary traffic, and quick when sales in one category stop.

Run: docker compose exec -T -e PGDATABASE=kk_test_cart monitor python3 - < tests/check_cart_watch.py
The database is a copy of a test database, with two hours of ordinary traffic made from its 20 minutes.
"""

import sys
from datetime import timedelta

import psycopg

sys.path.insert(0, "/opt/kloudkart/jobs")
from lib.cart_watch import read_categories

BROKEN = "Fashion"


def repeat_the_sample(connection):
    """Lay the 20 sampled minutes end to end, 9 times over: 3 hours of real per-minute counts."""
    connection.execute(
        "DELETE FROM scoreboard_minute"
        " WHERE minute < (SELECT max(minute) FROM scoreboard_minute) - interval '18 minutes'"
    )
    connection.execute(
        "INSERT INTO scoreboard_minute (minute, category, views, carts, purchases)"
        " SELECT minute - n * interval '19 minutes', category, views, carts, purchases"
        " FROM scoreboard_minute, generate_series(1, 9) AS n"
    )
    return connection.execute("SELECT max(minute) FROM scoreboard_minute").fetchone()[0]


def weak_at(connection, moment):
    return {sales.category for sales in read_categories(connection, moment) if sales.is_weak}


def main():
    # Nothing is committed, so the test can be run again.
    with psycopg.connect() as connection:
        end = repeat_the_sample(connection)
        minutes = [end - timedelta(minutes=m) for m in range(45, -1, -1)]
        false_alarms = [m for m in minutes if weak_at(connection, m)]
        print("ordinary traffic:", len(minutes), "checks,", len(false_alarms), "warnings")

        stopped = end - timedelta(minutes=40)
        connection.execute(
            "UPDATE scoreboard_minute SET purchases = purchases / 5 WHERE category = %s AND minute >= %s",
            (BROKEN, stopped),
        )
        found = [(m, weak_at(connection, m)) for m in minutes if weak_at(connection, m)]
        delay = (found[0][0] - stopped).total_seconds() / 60 if found else None
        others = {name for _, names in found for name in names} - {BROKEN}
        print(f"{BROKEN} sales fall to a fifth: first seen after {delay} minutes")
        print("other categories warned:", others or "none")
        for sales in read_categories(connection, stopped + timedelta(minutes=20)):
            print(
                f"   {sales.category}: carts {sales.carts}, sales {sales.purchases},"
                f" usual {sales.expected:.0f}, weak {sales.is_weak}"
            )
        connection.rollback()
    if false_alarms or others or delay is None or delay > 20:
        raise SystemExit("FAILED")
    print("PASSED")


if __name__ == "__main__":
    main()
