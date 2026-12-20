"""Count what is in a folder of landed files, without fixing anything.

Run: python3 investigation/profile_feed.py samples/normal
"""

import argparse
import csv
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

COLUMNS = (
    "event_id,event_time,session_id,customer_id,product_id,category,event_type,quantity,unit_price,currency,device,city"
).split(",")
LOW_VARIETY = ["category", "event_type", "quantity", "currency", "device", "city"]


def read_folder_argument(description):
    """The folder named on the command line, or a clear message when it holds no feed files."""
    parser = argparse.ArgumentParser(description=description, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path, help="folder with events_*.csv files, such as samples/normal")
    folder = parser.parse_args().folder
    if not any(folder.glob("events_*.csv")):
        parser.error(f"no events_*.csv files in {folder}")
    return folder


def file_time(name):
    """When the feed named the file: events_000001_20261219T145232.csv gives 14:52:32 UTC."""
    return datetime.strptime(Path(name).stem.split("_")[2], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)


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
    sequences = [int(path.name.split("_")[1]) for path in paths if path.name.startswith("events_")]
    seen = set(sequences)
    print(f"files {len(paths)}, sequence {min(seen)}-{max(seen)}")
    print("missing sequence numbers:", sorted(set(range(1, max(seen) + 1)) - seen))
    print("repeated sequence numbers:", [number for number, count in Counter(sequences).items() if count > 1])
    print(
        "other file names:",
        [path.name for path in paths if not re.fullmatch(r"events_\d{6}_\d{8}T\d{6}\.csv", path.name)],
    )
    print("empty files:", [path.name for path in paths if path.stat().st_size == 0])
    print("files not ending in a newline:", sum(not path.read_bytes().endswith(b"\n") for path in paths))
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
    print("rows identical except for event_id:", sum(count - 1 for count in content.values() if count > 1))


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
            delays[shape(fields[1])].append((file_time(path.name) - event_time).total_seconds())
    print("\n== seconds from event to file name time, by time format")
    for name, values in delays.items():
        values.sort()
        points = [values[int(share * (len(values) - 1))] for share in (0, 0.01, 0.5, 0.9, 0.99, 0.999, 1)]
        print(f"{name:<34} n={len(values):>6} min/p1/p50/p90/p99/p99.9/max", [round(point) for point in points])
    everything = [delay for values in delays.values() for delay in values]
    edges = [-3600, -60, 0, 60, 300, 600, 1800, 3600, 7200, 14400, 86400]
    print("later than (s):", {edge: sum(delay > edge for delay in everything) for edge in edges})


def main():
    folder = read_folder_argument(__doc__)
    report_files(folder)
    everything = list(read_rows(folder))
    headers = [row for row in everything if row[3][:1] == ["event_id"]]
    blank = [row for row in everything if not row[2].strip()]
    data = [row for row in everything if row[3][:1] != ["event_id"] and row[2].strip()]
    full = [row for row in data if len(row[3]) >= len(COLUMNS)]
    short = [row for row in data if len(row[3]) < len(COLUMNS)]
    print(
        f"\nlines {len(everything)} = headers {len(headers)} + blank {len(blank)} "
        f"+ full {len(full)} + short {len(short)}"
    )
    print("files without a header:", len({row[0] for row in everything}) - len({row[0] for row in headers}))
    print("header lines not on line 1:", sum(row[1] != 1 for row in headers))
    show("header shapes", Counter(row[2] for row in headers))
    last_line = {row[0]: row[1] for row in everything}
    print("short rows on the last line of a file:", sum(row[1] == last_line[row[0]] for row in short))
    for _, number, line, _ in short[:5]:
        print("   line", number, line)
    show("columns per full row", Counter(len(row[3]) for row in full))
    show("13th column", Counter(row[3][12] for row in full if len(row[3]) > 12))

    for name in LOW_VARIETY:
        show(name, Counter(row[3][COLUMNS.index(name)] for row in full))
    for name in ("event_id", "event_time", "session_id", "customer_id", "product_id", "unit_price"):
        show(f"{name} formats", Counter(shape(row[3][COLUMNS.index(name)]) for row in full), 15)
    padded = Counter(
        COLUMNS[index] for row in full for index, value in enumerate(row[3][:12]) if value != value.strip()
    )
    print("\nvalues with spaces around them:", dict(padded))
    report_duplicates(full)
    report_lateness(full)


if __name__ == "__main__":
    main()
