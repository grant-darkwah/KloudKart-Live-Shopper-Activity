"""Look closely at the odd groups found by profile_feed.py.

Run: python3 investigation/examine_oddities.py samples/bulk
"""

import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from profile_feed import COLUMNS, parse_time, read_rows, shape, show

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
        versions = list({r["raw"]: r for r in group}.values())
        if len(versions) < 2:
            continue
        sizes[len(versions)] += 1
        first, second = versions[:2]
        differs[tuple(c for c in COLUMNS[1:] if first[c] != second[c])] += 1
        kinds[(first["kind"], second["kind"])] += 1
        if first["time"] and second["time"]:
            gaps.append(abs((first["time"] - second["time"]).total_seconds()))
    show("reused IDs: which columns differ", differs, 12)
    show("reused IDs: event kinds", kinds)
    print("versions per reused ID:", dict(sizes), "| median seconds apart:", median(gaps) if gaps else None)
    copies = [g for g in groups.values() if len(g) > 1 and len({r["raw"] for r in g}) == 1]
    print("exact copies per ID:", dict(Counter(len(g) for g in copies)))
    print("exact copies, kinds:", dict(Counter(r["kind"] for g in copies for r in g[1:])))
    print("exact copies, line distance:", Counter(g[1]["line"] - g[0]["line"] for g in copies).most_common(5))


def same_content_new_id(rows):
    groups = defaultdict(dict)
    for row in rows:
        groups[tuple(row[c] for c in COLUMNS[1:])].setdefault(row["event_id"], row)
    repeats = [list(g.values()) for g in groups.values() if len(g) > 1]
    print("\n== same content, different event ID:", sum(len(g) - 1 for g in repeats), "extra rows")
    print("kinds:", dict(Counter(g[0]["kind"] for g in repeats)))
    print("same file:", sum(len({r["file"] for r in g}) == 1 for g in repeats), "of", len(repeats))
    sessions = Counter(g[0]["session_id"] for g in repeats)
    print("sessions involved:", len(sessions), "busiest:", sessions.most_common(5))
    for group in repeats[:4]:
        print(*[f"    {r['file'][:13]} line {r['line']:>3} {r['raw']}" for r in group], sep="\n")


def sessions(rows):
    count = Counter(r["session_id"] for r in rows)
    print("\n== sessions:", len(count), "| blank:", count[""], "| busiest:", count.most_common(8))
    busiest = count.most_common(1)[0][0]
    group = [r for r in rows if r["session_id"] == busiest]
    print("busiest session kinds:", dict(Counter(r["kind"] for r in group)), "files:", len({r["file"] for r in group}))
    print(*["    " + r["raw"] for r in group[:4]], sep="\n")
    customers = defaultdict(set)
    for row in rows:
        customers[row["session_id"]].add(row["customer_id"])
    print("sessions with more than one customer:", sum(len(c - {""}) > 1 for c in customers.values()))
    print("sessions part blank, part named:", sum("" in c and len(c) > 1 for c in customers.values()))
    buyers = Counter("blank" if not r["customer_id"] else "named" for r in rows if r["kind"] == "purchase")
    print("purchases by customer:", dict(buyers))


def checkout(rows):
    kinds = defaultdict(set)
    for row in rows:
        if row["kind"] in ("purchase", "checkout", "cart"):
            kinds[(row["session_id"], row["product_id"])].add(row["kind"])
    print(
        "\n== checkout or purchase? session and product pairs:",
        dict(Counter("+".join(sorted(k)) for k in kinds.values())),
    )


def products(rows):
    prices, categories = defaultdict(Counter), defaultdict(Counter)
    for row in rows:
        prices[(row["product_id"], row["currency"])][row["unit_price"]] += 1
        categories[row["product_id"]][row["category"].strip().lower()] += 1
    known = {p for p in categories if len(p) == 4}
    print("\n== products:", len(known), "with 4 digits;", sorted(known))
    print(
        "5-digit products:",
        len({p for p in categories if len(p) == 5}),
        dict(Counter(p for p in categories if len(p) == 5).most_common(3)),
    )
    print(
        "products with more than one category:",
        {p: dict(c) for p, c in categories.items() if p in known and len(c) > 1},
    )
    main = {p: c.most_common(1)[0][0] for (p, cur), c in prices.items() if cur == "GHS" and p in known}
    ratios = Counter()
    for row in rows:
        price, usual = number(row["unit_price"]), number(main.get(row["product_id"], ""))
        if price is not None and usual:
            ratios[(row["currency"], round(price / usual, 2))] += 1
    show("price divided by the product's usual price", ratios, 12)
    show(
        "prices that are not numbers",
        Counter((r["currency"], r["unit_price"]) for r in rows if number(r["unit_price"]) is None),
        12,
    )
    odd_price = Counter(r["kind"] for r in rows if number(r["unit_price"]) is None)
    print("not-a-number prices by kind:", dict(odd_price))
    for label, test in [
        ("5-digit product", lambda r: len(r["product_id"]) == 5),
        ("blank product", lambda r: not r["product_id"]),
        ("quantity 0 or less", lambda r: (number(r["quantity"]) or 0) <= 0),
        ("GHp", lambda r: r["currency"] == "GHp"),
    ]:
        group = [r for r in rows if test(r)]
        print(
            f"\n{label}: {len(group)}",
            dict(Counter(r["kind"] for r in group)),
            "files:",
            len({r["file"] for r in group}),
        )
        print(*["    " + r["raw"] for r in group[:3]], sep="\n")


def files(rows):
    late, total, by_file = Counter(), Counter(), defaultdict(list)
    from datetime import datetime, timezone

    for row in rows:
        total[row["file"]] += 1
        if row["time"]:
            written = datetime.strptime(row["file"][14:29], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
            by_file[row["file"]].append((written - row["time"]).total_seconds())
            late[row["kind"]] += (written - row["time"]).total_seconds() > 300
    whole = {f: round(min(d)) for f, d in by_file.items() if min(d) > 60}
    print("\n== files where every event is over 60 s old:", len(whole), dict(list(whole.items())[:12]))
    print("events over 5 min late by kind:", dict(late))
    single = [(f, round(x)) for f, d in by_file.items() if f not in whole for x in d if x > 300]
    print(
        "other events over 5 min late:",
        len(single),
        Counter(round(x / 3600) for _, x in single).most_common(),
        "(hours)",
    )
    print("no readable time:", dict(Counter(r["event_time"] for r in rows if not r["time"])))
    print("events after the file time:", sum(x < -2 for d in by_file.values() for x in d))
    print("rows per file min/median/max:", min(total.values()), median(total.values()), max(total.values()))
    large = {f: n for f, n in total.items() if n > 125}
    print("files over 125 rows:", large)


def main():
    folder = Path(sys.argv[1])
    rows = load(folder)
    reused_ids(rows)
    same_content_new_id(rows)
    sessions(rows)
    checkout(rows)
    products(rows)
    files(rows)
    show("cities with two parts", Counter(r["raw"].split(",", 11)[-1] for r in rows if ", " in r["city"]), 3)
    heads = {
        p.name: p.open().readline().count(",") + 1 if p.open().readline().startswith("event_id") else 0
        for p in folder.glob("events_*.csv")
    }
    show(
        "columns in header (0 = no header) against columns in row",
        Counter((heads[r["file"]], r["width"]) for r in rows),
    )
    print(
        "event_id shapes other than e- plus 13 characters:",
        sum(shape(r["event_id"])[:2] != "a-" or len(r["event_id"]) != 15 for r in rows),
    )


if __name__ == "__main__":
    main()
