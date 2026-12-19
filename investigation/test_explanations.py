"""Test the competing explanations for the oddities that have more than one.

Run: python3 investigation/test_explanations.py samples/normal
"""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import combinations

from examine_oddities import load
from profile_feed import COLUMNS, read_folder_argument, show

CLEAN_CATEGORIES = {"Phones and Accessories", "Groceries", "Appliances", "Fashion"}


def repeated_action_gaps(rows):
    """Compare pairs 0 seconds apart with pairs 1-3 seconds apart, which cannot be resends.

    A resend copies the event_type spelling and quantity. If spelling agrees no more often at
    0 seconds than at 1-3 seconds, the pairs are separate actions that share a second.
    """
    groups = defaultdict(list)
    for row in {row["event_id"]: row for row in rows}.values():
        if row["time"] and row["session_id"] and row["product_id"] and "/" not in row["event_time"]:
            groups[(row["session_id"], row["product_id"], row["kind"])].append(row)
    pairs, agree = Counter(), Counter()
    for group in groups.values():
        for first, second in combinations(group, 2):
            gap = abs(int((second["time"] - first["time"]).total_seconds()))
            pairs[gap] += 1
            agree[gap] += (first["event_type"], first["quantity"]) == (second["event_type"], second["quantity"])
    print("\n== same session, product and action, different ID: all pairs by seconds apart")
    for gap in range(6):
        print(f"{gap} s: {pairs[gap]} pairs, {agree[gap] / max(pairs[gap], 1):.0%} with the same spelling and quantity")


def odd_category_labels(rows):
    usual = defaultdict(Counter)
    for row in rows:
        if row["category"] in CLEAN_CATEGORIES:
            usual[row["product_id"]][row["category"]] += 1
    clean_mismatch = sum(len(labels) > 1 for product, labels in usual.items() if len(product) == 4)
    print("\n== 4-digit products that have two cleanly spelled categories:", clean_mismatch)
    matches = Counter()
    for row in rows:
        if row["category"] not in CLEAN_CATEGORIES and len(row["product_id"]) == 4:
            label = row["category"].strip().lower().replace("&", "and")
            true = usual[row["product_id"]].most_common(1)[0][0].lower()
            matches[(row["category"], "right for product" if label == true else "WRONG for product")] += 1
    show("odd category spellings against the product's usual category", matches)


def near_identical_reused_ids(rows):
    groups = defaultdict(dict)
    for row in rows:
        groups[row["event_id"]][row["raw"]] = row
    print("\n== reused IDs whose 12 standard columns match")
    for group in groups.values():
        versions = list(group.values())
        if len(versions) > 1 and all(versions[0][column] == versions[1][column] for column in COLUMNS):
            print(*[f"    {row['file']} line {row['line']} {row['raw'][-60:]!r}" for row in versions], sep="\n")


def lateness(rows):
    buckets, order = Counter(), []
    for row in rows:
        if row["time"]:
            written = datetime.strptime(row["file"][14:29], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
            minutes = (written - row["time"]).total_seconds() / 60
            order.append(minutes)
            buckets[
                next(
                    (
                        f"<= {limit} min"
                        for limit in (1, 2, 5, 10, 15, 20, 25, 30, 60, 120, 720, 1440, 1860)
                        if minutes <= limit
                    ),
                    "more",
                )
            ] += 1
    print("\n== lateness buckets:", dict(buckets), "| latest (hours):", round(max(order) / 60, 2))


def file_order(folder):
    paths = sorted(folder.glob("events_*.csv"), key=lambda path: path.stat().st_mtime_ns)
    numbers = [int(path.name.split("_")[1]) for path in paths]
    late = [(numbers[i - 1], numbers[i]) for i in range(1, len(numbers)) if numbers[i] < numbers[i - 1]]
    print("\n== files landing after a higher number:", len(late), late[:10])
    gaps = [
        path.stat().st_mtime
        - datetime.strptime(path.name[14:29], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc).timestamp()
        for path in paths
    ]
    print("landing time minus file name time, seconds: min", round(min(gaps), 1), "max", round(max(gaps), 1))


def main():
    folder = read_folder_argument(__doc__)
    rows = load(folder)
    repeated_action_gaps(rows)
    odd_category_labels(rows)
    near_identical_reused_ids(rows)
    lateness(rows)
    file_order(folder)


if __name__ == "__main__":
    main()
