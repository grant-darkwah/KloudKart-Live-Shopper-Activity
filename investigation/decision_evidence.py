"""Measure what each cleaning choice would do to the counts Nana sees.

Run: python3 investigation/decision_evidence.py samples/normal
"""

from collections import Counter, defaultdict

from examine_oddities import KIND, load, number
from profile_feed import COLUMNS, read_folder_argument, read_rows

SALE = {"purchase", "checkout"}


def twins(rows):
    """Rows that match in everything but event_id: same file or different files?"""
    groups = defaultdict(dict)
    for row in rows:
        groups[tuple(row[column] for column in COLUMNS[1:])].setdefault(row["event_id"], row)
    where, distance, minute_only, sales = Counter(), Counter(), 0, []
    for group in groups.values():
        first, *others = sorted(group.values(), key=lambda row: (row["file"], row["line"]))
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
        print(*[f"    {row['file'][:13]} line {row['line']} {row['raw']}" for row in pair], sep="\n")


def main():
    folder = read_folder_argument(__doc__)
    rows = load(folder)
    twins(rows)

    unique = {tuple(row[column] for column in COLUMNS): row for row in rows}.values()
    by_id = {}
    for row in unique:
        by_id.setdefault(row["event_id"], row)
    print(
        "\nrows with all columns:", len(rows), "| unique by ID and contents:", len(unique), "| by ID only:", len(by_id)
    )
    sales = [row for row in unique if row["kind"] in SALE]
    print("sales in all rows:", sum(row["kind"] in SALE for row in rows), "| unique:", len(sales))
    print("sales lost if only the ID is checked:", len(sales) - sum(row["kind"] in SALE for row in by_id.values()))
    print("sales lost if 'checkout' is ignored:", sum(row["kind"] == "checkout" for row in sales))
    checks = {
        "unreadable time": lambda row: row["time"] is None,
        "unusable price": lambda row: number(row["unit_price"]) is None,
        "quantity 0 or less": lambda row: number(row["quantity"]) <= 0,
    }
    for label, test in checks.items():
        print(f"{label}: {sum(map(test, unique))} unique rows, {sum(map(test, sales))} sales")

    data = [fields for _, _, line, fields in read_rows(folder) if line.strip() and fields[0] != "event_id"]
    short = [fields for fields in data if len(fields) < len(COLUMNS)]
    print(
        "cut-off rows:",
        len(short),
        "| readable as sales:",
        sum(len(fields) > 6 and KIND.get(fields[6], fields[6]) in SALE for fields in short),
    )
    usual = defaultdict(Counter)
    for row in rows:
        if number(row["unit_price"]) is not None and row["currency"] == "GHS":
            usual[row["product_id"]][float(row["unit_price"])] += 1
    for text, value in (("GHS 240.00", 240.0), ("1,240.00", 1240.0)):
        group = [row for row in rows if row["unit_price"] == text and len(row["product_id"]) == 4]
        right = sum(usual[row["product_id"]].most_common(1)[0][0] == value for row in group)
        print(
            f"price {text!r}: {len(group)} rows, {len({row['product_id'] for row in group})} products, "
            f"matches real price in {right}"
        )

    revenue = sum(
        number(row["quantity"]) * number(row["unit_price"])
        for row in sales
        if number(row["unit_price"]) and number(row["quantity"]) > 0
    )
    in_cedis = sum(
        number(row["quantity"]) * number(row["unit_price"]) / (100 if row["currency"] == "GHp" else 1)
        for row in sales
        if number(row["unit_price"]) and number(row["quantity"]) > 0
    )
    print(f"sales value ignoring currency: {revenue:,.0f} | with pesewas converted: {in_cedis:,.0f}")


if __name__ == "__main__":
    main()
