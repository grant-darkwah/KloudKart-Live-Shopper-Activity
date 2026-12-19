"""Count what is in a folder of landed files, without fixing anything.

Run: python3 investigation/profile_feed.py samples/bulk
"""

import csv
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

COLUMNS = (
    "event_id,event_time,session_id,customer_id,product_id,category,event_type,quantity,unit_price,currency,device,city"
).split(",")
LOW_VARIETY = ["category", "event_type", "quantity", "currency", "device", "city"]


def shape(value):
    """Replace digits with 9 and letters with a, so formats can be counted."""
    return re.sub(r"[A-Za-z]", "a", re.sub(r"\d", "9", value))


def read_rows(folder):
    """Yield (file, line number, raw line, fields) for every line, headers included."""
    for path in sorted(folder.glob("events_*.csv")):
        text = path.read_bytes().decode("utf-8", errors="replace")
        for number, line in enumerate(text.splitlines(), start=1):
            yield path, number, line, next(csv.reader([line]), [])


def show(title, counter, limit=40):
    print(f"\n== {title} ({len(counter)} distinct)")
    for value, count in counter.most_common(limit):
        print(f"{count:>8}  {value!r}")


def report_files(folder):
    paths = sorted(folder.glob("*"))
    sequences = [int(p.name.split("_")[1]) for p in paths if p.name.startswith("events_")]
    seen = set(sequences)
    print(f"files {len(paths)}, sequence {min(seen)}-{max(seen)}")
    print("missing sequence numbers:", sorted(set(range(1, max(seen) + 1)) - seen))
    print("repeated sequence numbers:", [n for n, c in Counter(sequences).items() if c > 1])
    print("other file names:", [p.name for p in paths if not re.fullmatch(r"events_\d{6}_\d{8}T\d{6}\.csv", p.name)])
    print("empty files:", [p.name for p in paths if p.stat().st_size == 0])
    print("files not ending in a newline:", sum(not p.read_bytes().endswith(b"\n") for p in paths))
    non_utf8 = Counter()
    for path in paths:
        data = path.read_bytes()
        non_utf8["byte order mark"] += data.startswith(b"\xef\xbb\xbf")
        non_utf8["non-ASCII bytes"] += any(byte > 127 for byte in data)
        non_utf8["replacement needed"] += "\ufffd" in data.decode("utf-8", errors="replace")
    print("encoding:", dict(non_utf8))


def report_duplicates(rows):
    by_id = defaultdict(list)
    for path, _, line, fields in rows:
        by_id[fields[0]].append((path.name, line))
    copies = {key: group for key, group in by_id.items() if len(group) > 1}
    kinds = Counter()
    examples = []
    for key, group in copies.items():
        same_text = len({line for _, line in group}) == 1
        same_file = len({name for name, _ in group}) == 1
        kinds[("identical" if same_text else "different", "same file" if same_file else "several files")] += (
            len(group) - 1
        )
        if not same_text and len(examples) < 6:
            examples.append((key, group))
    print(f"\n== event IDs: {len(by_id)} distinct in {len(rows)} full rows")
    print("extra copies:", dict(kinds))
    for key, group in examples:
        print(key, *[f"\n    {name}  {line}" for name, line in group])

    content = Counter(tuple(fields[1:]) for _, _, _, fields in rows)
    print("rows identical except for event_id:", sum(c - 1 for c in content.values() if c > 1))


def parse_time(text):
    """Best-effort reading of the formats seen; None when not recognised."""
    if re.fullmatch(r"\d{13}", text):
        return datetime.fromtimestamp(int(text) / 1000, timezone.utc)
    for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S"):
        try:
            return datetime.strptime(text, pattern).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def report_lateness(rows):
    delays = defaultdict(list)
    for path, _, _, fields in rows:
        event_time = parse_time(fields[1])
        if event_time:
            written = datetime.strptime(path.stem.split("_")[2], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
            delays[shape(fields[1])].append((written - event_time).total_seconds())
    print("\n== seconds from event to file name time, by time format")
    for name, values in delays.items():
        values.sort()
        points = [values[int(q * (len(values) - 1))] for q in (0, 0.01, 0.5, 0.9, 0.99, 0.999, 1)]
        print(f"{name:<34} n={len(values):>6} min/p1/p50/p90/p99/p99.9/max", [round(p) for p in points])
    everything = [v for values in delays.values() for v in values]
    edges = [-3600, -60, 0, 60, 300, 600, 1800, 3600, 7200, 14400, 86400]
    print("later than (s):", {edge: sum(v > edge for v in everything) for edge in edges})


def main():
    folder = Path(sys.argv[1])
    report_files(folder)
    everything = list(read_rows(folder))
    headers = [r for r in everything if r[3][:1] == ["event_id"]]
    blank = [r for r in everything if not r[2].strip()]
    data = [r for r in everything if r[3][:1] != ["event_id"] and r[2].strip()]
    full = [r for r in data if len(r[3]) >= len(COLUMNS)]
    short = [r for r in data if len(r[3]) < len(COLUMNS)]
    print(
        f"\nlines {len(everything)} = headers {len(headers)} + blank {len(blank)} "
        f"+ full {len(full)} + short {len(short)}"
    )
    print("files without a header:", len({r[0] for r in everything}) - len({r[0] for r in headers}))
    print("header lines not on line 1:", sum(r[1] != 1 for r in headers))
    show("header shapes", Counter(r[2] for r in headers))
    last_line = {r[0]: r[1] for r in everything}
    print("short rows on the last line of a file:", sum(r[1] == last_line[r[0]] for r in short))
    for _, number, line, _ in short[:5]:
        print("   line", number, line)
    show("columns per full row", Counter(len(r[3]) for r in full))
    show("13th column", Counter(r[3][12] for r in full if len(r[3]) > 12))

    for name in LOW_VARIETY:
        show(name, Counter(r[3][COLUMNS.index(name)] for r in full))
    for name in ("event_id", "event_time", "session_id", "customer_id", "product_id", "unit_price"):
        show(f"{name} formats", Counter(shape(r[3][COLUMNS.index(name)]) for r in full), 15)
    padded = Counter(COLUMNS[i] for r in full for i, v in enumerate(r[3][:12]) if v != v.strip())
    print("\nvalues with spaces around them:", dict(padded))
    report_duplicates(full)
    report_lateness(full)


if __name__ == "__main__":
    main()
