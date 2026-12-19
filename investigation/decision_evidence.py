"""Measure what each cleaning choice would do to the counts Nana sees.

Run: python3 investigation/decision_evidence.py samples/normal
"""

import sys
from collections import Counter, defaultdict
from pathlib import Path

from examine_oddities import KIND, load, number
from profile_feed import COLUMNS, read_rows

SALE = {"purchase", "checkout"}


def twins(rows):
    """Rows that match in everything but event_id: same file or different files?"""
    groups = defaultdict(dict)
    for row in rows:
        groups[tuple(row[c] for c in COLUMNS[1:])].setdefault(row["event_id"], row)
    where, distance, minute_only, sales = Counter(), Counter(), 0, []
    for group in groups.values():
        first, *others = sorted(group.values(), key=lambda r: (r["file"], r["line"]))
        for other in others:
            same = other["file"] == first["file"]
            where["same file" if same else "different files"] += 1
            minute_only += "/" in first["event_time"]
            if same:
                distance[other["line"] - first["line"]] += 1
            if first["kind"] in SALE:
                sales.append((first, other))
    print("twins with a new ID:", dict(where), "| times with no seconds:", minute_only)
    print("lines apart in the same file:", sorted(distance.items())[:12])
    for pair in sales:
        print(*[f"    {r['file'][:13]} line {r['line']} {r['raw']}" for r in pair], sep="\n")


def main():
    folder = Path(sys.argv[1])
    rows = load(folder)
    twins(rows)

    unique = {tuple(row[c] for c in COLUMNS): row for row in rows}.values()
    by_id = {}
    for row in unique:
        by_id.setdefault(row["event_id"], row)
    print(
        "\nrows with all columns:", len(rows), "| unique by ID and contents:", len(unique), "| by ID only:", len(by_id)
    )
    sales = [r for r in unique if r["kind"] in SALE]
    print("sales in all rows:", sum(r["kind"] in SALE for r in rows), "| unique:", len(sales))
    print("sales lost if only the ID is checked:", len(sales) - sum(r["kind"] in SALE for r in by_id.values()))
    print("sales lost if 'checkout' is ignored:", sum(r["kind"] == "checkout" for r in sales))
    checks = {
        "unreadable time": lambda r: r["time"] is None,
        "unusable price": lambda r: number(r["unit_price"]) is None,
        "quantity 0 or less": lambda r: number(r["quantity"]) <= 0,
    }
    for label, test in checks.items():
        print(f"{label}: {sum(map(test, unique))} unique rows, {sum(map(test, sales))} sales")

    short = [f for _, _, line, f in read_rows(folder) if line.strip() and f[0] != "event_id" and len(f) < len(COLUMNS)]
    print(
        "cut-off rows:",
        len(short),
        "| readable as sales:",
        sum(len(f) > 6 and KIND.get(f[6], f[6]) in SALE for f in short),
    )
    usual = defaultdict(Counter)
    for row in rows:
        if number(row["unit_price"]) is not None and row["currency"] == "GHS":
            usual[row["product_id"]][float(row["unit_price"])] += 1
    for text, value in (("GHS 240.00", 240.0), ("1,240.00", 1240.0)):
        group = [r for r in rows if r["unit_price"] == text and len(r["product_id"]) == 4]
        right = sum(usual[r["product_id"]].most_common(1)[0][0] == value for r in group)
        print(
            f"price {text!r}: {len(group)} rows, {len({r['product_id'] for r in group})} products, "
            f"matches real price in {right}"
        )

    revenue = sum(
        number(r["quantity"]) * number(r["unit_price"])
        for r in sales
        if number(r["unit_price"]) and number(r["quantity"]) > 0
    )
    in_cedis = sum(
        number(r["quantity"]) * number(r["unit_price"]) / (100 if r["currency"] == "GHp" else 1)
        for r in sales
        if number(r["unit_price"]) and number(r["quantity"]) > 0
    )
    print(f"sales value ignoring currency: {revenue:,.0f} | with pesewas converted: {in_cedis:,.0f}")


if __name__ == "__main__":
    main()
