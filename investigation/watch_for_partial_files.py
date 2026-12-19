"""Watch a folder and report files that grow, or use other names, after appearing.

Run: python3 investigation/watch_for_partial_files.py samples/normal 55
"""

import os
import sys
import time


def main():
    folder, seconds = sys.argv[1], float(sys.argv[2])
    known = set(os.listdir(folder))
    sizes, grew, polls = {}, {}, 0
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        for name in os.listdir(folder):
            if name in known and name not in sizes:
                continue
            try:
                size = os.stat(os.path.join(folder, name)).st_size
            except FileNotFoundError:
                continue
            if name in sizes and size != sizes[name]:
                grew.setdefault(name, [sizes[name]]).append(size)
            sizes[name] = size
        polls += 1
        time.sleep(0.0005)
    print(f"{polls} looks in {seconds:.0f} s; {len(sizes)} new names; {len(grew)} changed size after appearing")
    print("sizes seen:", dict(list(grew.items())[:5]))
    print("unusual names:", [n for n in sizes if not (n.startswith("events_") and n.endswith(".csv"))][:5])


if __name__ == "__main__":
    main()
