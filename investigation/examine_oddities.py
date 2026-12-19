"""Look closely at the odd groups found by profile_feed.py.

Run: python3 investigation/examine_oddities.py samples/normal
"""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from statistics import median

from profile_feed import COLUMNS, parse_time, read_folder_argument, read_rows, shape, show

KIND = {
    **dict.fromkeys(["view", "View", "product_view", "PAGE_VIEW"], "view"),
    **dict.fromkeys(["add_to_cart", "cart_add", "AddToCart"], "cart"),
    **dict.fromkeys(["purchase", "PURCHASE", "Purchase"], "purchase"),
}


def load(folder):
    rows = []
    for path, number, line, fields in read_rows(folder):
        if fields[:1] == ["event_id"] or len(fields) < len(COLUMNS):
            continue
        row = dict(zip(COLUMNS, fields, strict=False))
        row.update(file=path.name, line=number, raw=line, width=len(fields), time=parse_time(row["event_time"]))
        row["kind"] = KIND.get(row["event_type"], row["event_type"])
        rows.append(row)
    return rows


def number(text):
    try:
        return float(text)
    except ValueError:
        return None


def reused_ids(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["event_id"]].append(row)
    differs, kinds, sizes, gaps = Counter(), Counter(), Counter(), []
    for group in groups.values():
        versions = list({row["raw"]: row for row in group}.values())
        if len(versions) < 2:
            continue
        sizes[len(versions)] += 1
        first, second = versions[:2]
        differs[tuple(column for column in COLUMNS[1:] if first[column] != second[column])] += 1
        kinds[(first["kind"], second["kind"])] += 1
        if first["time"] and second["time"]:
            gaps.append(abs((first["time"] - second["time"]).total_seconds()))
    show("reused IDs: which columns differ", differs, 12)
    show("reused IDs: event kinds", kinds)
    print("versions per reused ID:", dict(sizes), "| median seconds apart:", median(gaps) if gaps else None)
    copies = [group for group in groups.values() if len(group) > 1 and len({row["raw"] for row in group}) == 1]
    print("exact copies per ID:", dict(Counter(len(group) for group in copies)))
    print("exact copies, kinds:", dict(Counter(row["kind"] for group in copies for row in group[1:])))
    print(
        "exact copies, line distance:", Counter(group[1]["line"] - group[0]["line"] for group in copies).most_common(5)
    )


def same_content_new_id(rows):
    groups = defaultdict(dict)
    for row in rows:
        groups[tuple(row[column] for column in COLUMNS[1:])].setdefault(row["event_id"], row)
    repeats = [list(group.values()) for group in groups.values() if len(group) > 1]
    print("\n== same content, different event ID:", sum(len(group) - 1 for group in repeats), "extra rows")
    print("kinds:", dict(Counter(group[0]["kind"] for group in repeats)))
    print("same file:", sum(len({row["file"] for row in group}) == 1 for group in repeats), "of", len(repeats))
    sessions = Counter(group[0]["session_id"] for group in repeats)
    print("sessions involved:", len(sessions), "busiest:", sessions.most_common(5))
    for group in repeats[:4]:
        print(*[f"    {row['file'][:13]} line {row['line']:>3} {row['raw']}" for row in group], sep="\n")


def sessions(rows):
    count = Counter(row["session_id"] for row in rows)
    print("\n== sessions:", len(count), "| blank:", count[""], "| busiest:", count.most_common(8))
    busiest = count.most_common(1)[0][0]
    group = [row for row in rows if row["session_id"] == busiest]
    print(
        "busiest session kinds:",
        dict(Counter(row["kind"] for row in group)),
        "files:",
        len({row["file"] for row in group}),
    )
    print(*["    " + row["raw"] for row in group[:4]], sep="\n")
    customers = defaultdict(set)
    for row in rows:
        customers[row["session_id"]].add(row["customer_id"])
    print("sessions with more than one customer:", sum(len(names - {""}) > 1 for names in customers.values()))
    print("sessions part blank, part named:", sum("" in names and len(names) > 1 for names in customers.values()))
    buyers = Counter("blank" if not row["customer_id"] else "named" for row in rows if row["kind"] == "purchase")
    print("purchases by customer:", dict(buyers))


def checkout(rows):
    kinds = defaultdict(set)
    for row in rows:
        if row["kind"] in ("purchase", "checkout", "cart"):
            kinds[(row["session_id"], row["product_id"])].add(row["kind"])
    print(
        "\n== checkout or purchase? session and product pairs:",
        dict(Counter("+".join(sorted(found)) for found in kinds.values())),
    )


def products(rows):
    prices, categories = defaultdict(Counter), defaultdict(Counter)
    for row in rows:
        prices[(row["product_id"], row["currency"])][row["unit_price"]] += 1
        categories[row["product_id"]][row["category"].strip().lower()] += 1
    known = {product for product in categories if len(product) == 4}
    print("\n== products:", len(known), "with 4 digits;", sorted(known))
    print(
        "5-digit products:",
        len({product for product in categories if len(product) == 5}),
        dict(Counter(product for product in categories if len(product) == 5).most_common(3)),
    )
    print(
        "products with more than one category:",
        {product: dict(counts) for product, counts in categories.items() if product in known and len(counts) > 1},
    )
    usual_prices = {
        product: counts.most_common(1)[0][0]
        for (product, currency), counts in prices.items()
        if currency == "GHS" and product in known
    }
    ratios = Counter()
    for row in rows:
        price, usual = number(row["unit_price"]), number(usual_prices.get(row["product_id"], ""))
        if price is not None and usual:
            ratios[(row["currency"], round(price / usual, 2))] += 1
    show("price divided by the product's usual price", ratios, 12)
    show(
        "prices that are not numbers",
        Counter((row["currency"], row["unit_price"]) for row in rows if number(row["unit_price"]) is None),
        12,
    )
    odd_price = Counter(row["kind"] for row in rows if number(row["unit_price"]) is None)
    print("not-a-number prices by kind:", dict(odd_price))
    for label, test in [
        ("5-digit product", lambda row: len(row["product_id"]) == 5),
        ("blank product", lambda row: not row["product_id"]),
        ("quantity 0 or less", lambda row: (number(row["quantity"]) or 0) <= 0),
        ("GHp", lambda row: row["currency"] == "GHp"),
    ]:
        group = [row for row in rows if test(row)]
        print(
            f"\n{label}: {len(group)}",
            dict(Counter(row["kind"] for row in group)),
            "files:",
            len({row["file"] for row in group}),
        )
        print(*["    " + row["raw"] for row in group[:3]], sep="\n")


def files(rows):
    late, total, by_file = Counter(), Counter(), defaultdict(list)
    for row in rows:
        total[row["file"]] += 1
        if row["time"]:
            written = datetime.strptime(row["file"][14:29], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
            by_file[row["file"]].append((written - row["time"]).total_seconds())
            late[row["kind"]] += (written - row["time"]).total_seconds() > 300
    whole = {name: round(min(delays)) for name, delays in by_file.items() if min(delays) > 60}
    print("\n== files where every event is over 60 s old:", len(whole), dict(list(whole.items())[:12]))
    print("events over 5 min late by kind:", dict(late))
    single = [
        (name, round(delay)) for name, delays in by_file.items() if name not in whole for delay in delays if delay > 300
    ]
    print(
        "other events over 5 min late:",
        len(single),
        Counter(round(delay / 3600) for _, delay in single).most_common(),
        "(hours)",
    )
    print("no readable time:", dict(Counter(row["event_time"] for row in rows if not row["time"])))
    print("events after the file time:", sum(delay < -2 for delays in by_file.values() for delay in delays))
    print("rows per file min/median/max:", min(total.values()), median(total.values()), max(total.values()))
    large = {name: count for name, count in total.items() if count > 125}
    print("files over 125 rows:", large)


def count_header_columns(path):
    """Number of columns the header names, or 0 when the file has no header."""
    with path.open(encoding="utf-8") as file:
        first_line = file.readline()
    return first_line.count(",") + 1 if first_line.startswith("event_id") else 0


def main():
    folder = read_folder_argument(__doc__)
    rows = load(folder)
    reused_ids(rows)
    same_content_new_id(rows)
    sessions(rows)
    checkout(rows)
    products(rows)
    files(rows)
    show("cities with two parts", Counter(row["raw"].split(",", 11)[-1] for row in rows if ", " in row["city"]), 3)
    heads = {path.name: count_header_columns(path) for path in folder.glob("events_*.csv")}
    show(
        "columns in header (0 = no header) against columns in row",
        Counter((heads[row["file"]], row["width"]) for row in rows),
    )
    print(
        "event_id shapes other than e- plus 13 characters:",
        sum(shape(row["event_id"])[:2] != "a-" or len(row["event_id"]) != 15 for row in rows),
    )


if __name__ == "__main__":
    main()
