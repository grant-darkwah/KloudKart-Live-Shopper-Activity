"""Work out, without Spark or the database, what the pipeline should store for a folder.

This is the answer key: it shares no code with the pipeline, so an error in one shows up
as a difference from the other.

Run: python3 tests/expected_counts.py samples/normal
"""

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HEADER = (
    "event_id,event_time,session_id,customer_id,product_id,category,event_type,quantity,unit_price,currency,device,city"
)
COLUMNS = HEADER.split(",")
WIDTH = len(COLUMNS)
TIME, PRODUCT, CATEGORY, TYPE = map(COLUMNS.index, ("event_time", "product_id", "category", "event_type"))
KNOWN_PRODUCT_LENGTH = 4  # products of the shop are 9001 to 9026; the damaged numbers in the feed are longer
EVENT_KINDS = {
    "view": {"view", "View", "product_view", "PAGE_VIEW"},
    "cart": {"add_to_cart", "cart_add", "AddToCart"},
    "purchase": {"purchase", "Purchase", "PURCHASE", "checkout"},
}
KIND_OF = {name: kind for kind, names in EVENT_KINDS.items() for name in names}
CATEGORIES = {"phones and accessories": "Phones and Accessories"} | {
    name.lower(): name for name in ("Groceries", "Appliances", "Fashion")
}


def read_time(text):
    if re.fullmatch(r"\d{13}", text):
        return datetime.fromtimestamp(int(text) / 1000, timezone.utc)
    for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S%z", "%d/%m/%Y %H:%M"):
        try:
            return datetime.strptime(text, pattern)
        except ValueError:
            pass
    return None


def rejection_reason(fields):
    if len(fields) < WIDTH:
        return "cut-off row"
    if read_time(fields[TIME]) is None:
        return "unreadable time"
    if fields[TYPE] not in KIND_OF:
        return "unknown event type"
    return None


def expected(folder):
    stored, outcome, reasons = {}, Counter(), Counter()
    for path in sorted(folder.glob("events_*.csv")):
        contents_in_file = set()
        with path.open(encoding="utf-8", newline="") as file:
            for fields in csv.reader(file):
                if not fields or fields[0] == "event_id":  # a blank line or a header
                    continue
                outcome["landed"] += 1
                reason = rejection_reason(fields)
                key = tuple(fields[:WIDTH])
                if reason:
                    outcome["rejected"] += 1
                    reasons[reason] += 1
                elif key in stored:
                    outcome["duplicates"] += 1
                    reasons["exact copy"] += 1
                elif key[1:] in contents_in_file:
                    outcome["duplicates"] += 1
                    reasons["same contents, new ID, same file"] += 1
                else:
                    outcome["events"] += 1
                    stored[key] = KIND_OF[fields[TYPE]]
                if not reason:
                    contents_in_file.add(key[1:])
    return stored, outcome, reasons


def scoreboard(stored):
    """Count by category and kind, using the product's usual category where it is known."""
    labels = defaultdict(Counter)
    for key in stored:
        if key[CATEGORY] in CATEGORIES.values() and len(key[PRODUCT]) == KNOWN_PRODUCT_LENGTH:
            labels[key[PRODUCT]][key[CATEGORY]] += 1
    board = defaultdict(Counter)
    for key, kind in stored.items():
        if key[PRODUCT] in labels:
            category = labels[key[PRODUCT]].most_common(1)[0][0]
        else:
            category = CATEGORIES.get(key[CATEGORY].strip().lower().replace("&", "and"), "Unknown")
        board[category][kind] += 1
    return {category: dict(sorted(kinds.items())) for category, kinds in sorted(board.items())}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path, help="folder with events_*.csv files")
    folder = parser.parse_args().folder
    if not any(folder.glob("events_*.csv")):
        parser.error(f"no events_*.csv files in {folder}")
    stored, outcome, reasons = expected(folder)
    print(json.dumps({"rows": outcome, "reasons": reasons, "scoreboard": scoreboard(stored)}, indent=2))


if __name__ == "__main__":
    main()
