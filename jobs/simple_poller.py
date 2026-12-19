"""The simpler design that Spark is compared with: one Python process that looks for new files.

It follows the same rules and writes through the same BatchWriter as the Spark job, so any difference
between the two comes from Spark itself.

Run: docker compose exec spark python3 jobs/simple_poller.py
"""

import argparse
import csv
import hashlib
import logging
import os
import re
import time
from datetime import datetime, timezone
from decimal import Decimal

from lib.arguments import positive_number
from lib.rules import CATEGORY_OF_LABEL, COLUMNS, HEADER, KIND_OF_EVENT_TYPE, STAGED_COLUMNS
from lib.writer import BatchWriter

ISO_TIME = re.compile(r"\d{4}-\d\d-\d\d( \d\d:\d\d:\d\d|T\d\d:\d\d:\d\d(Z|[+-]\d\d:\d\d))")
DAY_FIRST_TIME = re.compile(r"\d\d/\d\d/\d{4} \d\d:\d\d")
MILLISECONDS = re.compile(r"\d{13}")
PRICE = re.compile(r"\d+(\.\d+)?")
MAX_PRICE, MAX_QUANTITY = Decimal("9999999999.99"), 2**31 - 1  # what the database columns hold


def parse_time(text):
    if MILLISECONDS.fullmatch(text):
        return datetime.fromtimestamp(int(text) / 1000, timezone.utc)
    try:
        if ISO_TIME.fullmatch(text):
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        elif DAY_FIRST_TIME.fullmatch(text):
            parsed = datetime.strptime(text, "%d/%m/%Y %H:%M")
        else:
            return None
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def parse_price(price, currency):
    if currency not in ("GHS", "GHp") or not PRICE.fullmatch(price):
        return None
    cedis = Decimal(price) / (100 if currency == "GHp" else 1)
    return cedis if 0 < cedis <= MAX_PRICE else None


def parse_quantity(text):
    return int(text) if text.isdecimal() and 0 < int(text) <= MAX_QUANTITY else None


def content_key(values):
    return hashlib.md5("\x1f".join(values).encode()).hexdigest()


def clean_line(line, position, file_name, landed_at, layout_known):
    """Return one line as a row in STAGED_COLUMNS order."""
    row = dict.fromkeys(STAGED_COLUMNS)
    is_data = bool(line.strip(" ")) and not line.startswith("event_id,")
    row.update(source=file_name, position=position, batch_file=file_name, landed_at=landed_at)
    row.update(is_data=is_data, raw_line=line)
    if not is_data:
        return tuple(row.values())

    fields = next(csv.reader([line]))
    values = (fields + [""] * len(COLUMNS))[: len(COLUMNS)]
    raw = dict(zip(COLUMNS, values, strict=True))
    label = raw["category"].strip(" ").lower().replace("&", "and")
    event_time, kind = parse_time(raw["event_time"]), KIND_OF_EVENT_TYPE.get(raw["event_type"])
    if not layout_known:
        row["reject_reason"] = "unexpected header"
    elif len(fields) < len(COLUMNS):
        row["reject_reason"] = "cut-off row"
    elif event_time is None:
        row["reject_reason"] = "unreadable time"
    elif kind is None:
        row["reject_reason"] = "unknown event type"
    row.update(
        event_key=content_key(values),
        contents_key=content_key(values[1:]),
        event_id=raw["event_id"],
        event_time=event_time,
        kind=kind,
        category=CATEGORY_OF_LABEL.get(label, "Unknown"),
        product_id=raw["product_id"] or None,
        session_id=raw["session_id"] or None,
        customer_id=raw["customer_id"] or None,
        quantity=parse_quantity(raw["quantity"]),
        unit_price_ghs=parse_price(raw["unit_price"], raw["currency"]),
        device=raw["device"],
        city=raw["city"],
        ab_variant=(fields[len(COLUMNS)] or None) if len(fields) > len(COLUMNS) else None,
        raw_event_type=raw["event_type"],
        raw_category=raw["category"],
        raw_quantity=raw["quantity"],
        raw_unit_price=raw["unit_price"],
        raw_currency=raw["currency"],
    )
    return tuple(row.values())


def read_files(paths):
    """Yield the cleaned rows of each file."""
    for path in paths:
        with open(path, "rb") as file:
            text = file.read().decode("utf-8", errors="replace").replace("\x00", "")
        landed_at = datetime.fromtimestamp(os.stat(path).st_mtime, timezone.utc)
        lines = re.split("\r?\n", text)
        layout_known = not lines[0].startswith("event_id,") or lines[0].startswith(HEADER)
        for position, line in enumerate(lines):
            yield clean_line(line, position, os.path.basename(path), landed_at, layout_known)


def find_new_files(folder, done):
    """Files not stored yet, oldest first. Empty ones hold no rows and are passed over, as Spark does."""
    new = [
        (entry.stat().st_mtime, entry.path)
        for entry in os.scandir(folder)
        if entry.name.startswith("events_")
        and entry.name.endswith(".csv")
        and entry.name not in done
        and entry.stat().st_size > 0
    ]
    return [path for _, path in sorted(new)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--landing", default=os.environ.get("LANDING_DIR"))
    parser.add_argument("--every", type=float, default=5, help="seconds between looks at the folder")
    parser.add_argument("--max-files", type=positive_number, default=1000, help="most files in one batch")
    parser.add_argument("--catch-up", action="store_true", help="process what has landed, then stop")
    arguments = parser.parse_args()
    logging.Formatter.converter = time.gmtime
    logging.basicConfig(level=logging.INFO, format="%(asctime)sZ %(name)s %(message)s")

    writer = BatchWriter()
    # The database is the bookmark: there is no checkpoint to lose.
    done = {name for (name,) in writer.connection.execute("SELECT batch_file FROM landed_files")}
    logging.info("polling %s", arguments.landing)
    batch_id = 0
    while True:
        started = time.monotonic()
        files = find_new_files(arguments.landing, done)[: arguments.max_files]
        if files:
            writer.write(read_files(files), batch_id)
            done.update(os.path.basename(path) for path in files)
            batch_id += 1
        elif arguments.catch_up:
            return
        # With a full batch there may be more waiting, so look again at once.
        if len(files) < arguments.max_files:
            time.sleep(max(0.0, arguments.every - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
