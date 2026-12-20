"""Send rows and files that the feed has not sent yet, and check that none is lost or crashes the job.

Run: python3 tests/check_odd_rows.py
"""

import shutil
from pathlib import Path

from expected_counts import HEADER
from stack import compose, query, recreate_database, require_idle_spark, start_run

DATABASE = "kk_test_odd"
FOLDER = Path("samples/odd")
CHECKPOINT = "checkpoints/test_odd"
# Each row has its own session, so that none counts as another row resent.
GOOD = "{id},2026-12-19 10:00:00,s-{id},c-1,{product},{category},{type},{quantity},{price},{currency},ios,Accra"
DEFAULTS = dict(product="9001", category="Fashion", type="purchase", quantity="1", price="10.00", currency="GHS")


def row(event_id, **changes):
    return GOOD.format(id=event_id, **(DEFAULTS | changes))


# (line, expected result): a reject reason, or (category, quantity, price) as stored.
PHONES = "Phones and Accessories"
CASES = [
    (row("ok"), (PHONES, "1", "10.00")),
    (row("pesewas", price="1050", currency="GHp"), (PHONES, "1", "10.50")),
    (row("dollars", currency="USD"), (PHONES, "1", "")),
    (row("huge-price", price="99999999999999999999"), (PHONES, "1", "")),
    (row("power-price", price="1e5"), (PHONES, "1", "")),
    (row("zero-price", price="0"), (PHONES, "1", "")),
    (row("huge-quantity", quantity="99999999999"), (PHONES, "", "10.00")),
    (row("half-quantity", quantity="1.5"), (PHONES, "", "10.00")),
    (row("new-category", product="7777", category="Toys"), ("Unknown", "1", "10.00")),
    (row("new-product", product="7777", category=" FASHION "), ("Fashion", "1", "10.00")),
    (row("zero-byte") + "\0", (PHONES, "1", "10.00")),
    (row("tab") + "\t", (PHONES, "1", "10.00")),
    (row("backslash") + "\\N", (PHONES, "1", "10.00")),
    (row("extra-columns") + ",A,B,C", (PHONES, "1", "10.00")),
    (row("accent").replace("Accra", "Sékou"), (PHONES, "1", "10.00")),
    (row("new-type", type="refund"), "unknown event type"),
    (row("30-february").replace("2026-12-19", "2026-02-30"), "unreadable time"),
    (row("hour-25").replace("10:00:00", "25:00:00"), "unreadable time"),
    ("just some text", "cut-off row"),
    (row("open-quote").replace("s-open", '"s-open'), "unknown event type"),
]


def write_files():
    shutil.rmtree(FOLDER, ignore_errors=True)
    FOLDER.mkdir(parents=True)
    lines = [HEADER, *(line for line, _ in CASES[:5]), "", *(line for line, _ in CASES[5:])]
    (FOLDER / "events_000001_20261219T100000.csv").write_text("\n".join(lines), encoding="utf-8")
    moved = HEADER.replace("session_id,customer_id", "customer_id,session_id")
    (FOLDER / "events_000002_20261219T100003.csv").write_text(f"{moved}\n{row('moved-1')}\n{row('moved-2')}\n")
    (FOLDER / "events_000003_20261219T100006.csv").write_text("")
    (FOLDER / "events_000004_20261219T100009.csv").write_text(HEADER + "\n")
    (FOLDER / "events_000005_20261219T100012.csv").write_bytes(row("bad-byte").encode() + b"\xff\n")
    (FOLDER / ".events_000006_20261219T100015.csv.partial").write_text(row("unfinished"))


def rows_of(sql):
    return [tuple(line.split("|")) for line in query(sql, DATABASE).splitlines()]


def main():
    start_run()
    require_idle_spark()
    write_files()
    recreate_database(DATABASE)
    job = f"spark-submit jobs/stream_events.py --catch-up --landing {FOLDER} --checkpoint {CHECKPOINT}"
    compose("-e", f"PGDATABASE={DATABASE}", "spark", "sh", "-c", f"rm -rf {CHECKPOINT}; {job}")

    events = {
        key: tuple(rest) for key, *rest in rows_of("SELECT event_id, category, quantity, unit_price_ghs FROM events")
    }
    rejected = dict(rows_of("SELECT split_part(raw_line, ',', 1), reason FROM rejected_rows"))
    expected = {line.split(",")[0]: result for line, result in CASES}
    expected |= {"moved-1": "unexpected header", "moved-2": "unexpected header", "bad-byte": (PHONES, "1", "10.00")}

    stored = events | rejected
    failures = [(name, want, stored.get(name)) for name, want in expected.items() if stored.get(name) != want]
    files = {name: int(rows) for name, rows in rows_of("SELECT batch_file, data_rows FROM landed_files")}
    # Spark passes over a file of 0 bytes. It holds no rows, but it is never recorded as landed either.
    if sorted(files.values()) != [0, 1, 2, len(CASES)]:
        failures.append(("rows per file", "4 files: 0, 1, 2 and all cases", files))
    if rows_of("SELECT difference FROM check_rows") != [("0",)]:
        failures.append(
            ("check_rows", 0, rows_of("SELECT landed, events, duplicates, rejected, difference FROM check_rows"))
        )
    wrong_lines = rows_of("SELECT minute, category FROM check_scoreboard")
    if wrong_lines:
        failures.append(("check_scoreboard", "no rows", wrong_lines))
    for name, want, have in failures:
        print(f"DIFFERS {name}: expected {want}, got {have}")
    if failures:
        raise SystemExit("FAILED")
    print(f"PASSED: {len(expected)} odd rows and 5 odd files handled as expected")


if __name__ == "__main__":
    main()
