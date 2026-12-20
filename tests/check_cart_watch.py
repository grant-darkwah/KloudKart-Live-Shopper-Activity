"""Check the cart warning: silent on ordinary traffic, and quick when sales in one category stop.

Run it in a container, because it needs the database library:

    docker compose run --rm -T --no-deps -v "$PWD/tests:/opt/kloudkart/tests:ro" \\
        monitor python3 tests/check_cart_watch.py

Uses real per-minute counts from a 20-minute run, saved in tests/fixtures/. They go into a temporary table that
hides the real scoreboard from this connection only, so the live numbers are neither read nor changed.
"""

import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg
from pipeline_code import cart_watch

SAMPLE = Path(__file__).parent / "fixtures" / "scoreboard_19_minutes.csv"
SAMPLE_MINUTES = 19
COPIES = 10  # just over three hours: the warning compares with the two hours before
END = datetime(2026, 12, 19, 18, 0, tzinfo=timezone.utc)
BROKEN = "Fashion"
SALES_STOPPED = END - timedelta(minutes=40)
# The query looks at 15 minutes and leaves out the newest 2. So 17 minutes after sales fall it sees only weak
# minutes, and must have noticed. The other 3 are room for chance.
SLOWEST_WARNING_MINUTES = 20


def lay_out_traffic(connection):
    """Repeat the sample end to end, to make hours of ordinary traffic."""
    connection.execute(
        "CREATE TEMP TABLE scoreboard_minute"
        " (minute timestamptz, category text, views bigint, carts bigint, purchases bigint)"
    )
    with SAMPLE.open(encoding="utf-8", newline="") as file:
        sample = list(csv.DictReader(file))
    with connection.cursor() as cursor, cursor.copy("COPY scoreboard_minute FROM STDIN") as copy:
        for repeat in range(COPIES):
            for row in sample:
                minute = END - timedelta(minutes=int(row["minutes_before_end"]) + repeat * SAMPLE_MINUTES)
                copy.write_row((minute, row["category"], row["views"], row["carts"], row["purchases"]))


def weak_at(connection, moment):
    return {sales.category for sales in cart_watch.read_categories(connection, moment) if sales.is_weak}


def main():
    print(f"Run on {datetime.now(timezone.utc):%Y-%m-%d}: tests/check_cart_watch.py")
    with psycopg.connect() as connection:
        lay_out_traffic(connection)
        moments = [END - timedelta(minutes=before) for before in range(45, -1, -1)]
        false_alarms = [moment for moment in moments if weak_at(connection, moment)]
        print("ordinary traffic:", len(moments), "checks,", len(false_alarms), "warnings")

        connection.execute(
            "UPDATE scoreboard_minute SET purchases = purchases / 5 WHERE category = %s AND minute >= %s",
            (BROKEN, SALES_STOPPED),
        )
        warnings = {moment: weak_at(connection, moment) for moment in moments}
        warned = [moment for moment, names in warnings.items() if BROKEN in names]
        delay = (warned[0] - SALES_STOPPED).total_seconds() / 60 if warned else None
        others = set().union(*warnings.values()) - {BROKEN}
        print(f"{BROKEN} sales fall to a fifth: first seen after {delay} minutes")
        print("other categories warned:", others or "none")
        for sales in cart_watch.read_categories(connection, SALES_STOPPED + timedelta(minutes=20)):
            print(
                f"   {sales.category}: carts {sales.carts}, sales {sales.purchases},"
                f" usual {sales.expected:.0f}, weak {sales.is_weak}"
            )
    if false_alarms or others or delay is None or delay > SLOWEST_WARNING_MINUTES:
        raise SystemExit("FAILED")
    print("PASSED")


if __name__ == "__main__":
    main()
