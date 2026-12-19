"""Play hours of checks through the alert rules in a moment.

Run: python3 tests/check_alert_rules.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "jobs"))
from lib.alert_rules import AlertRules


def play(is_bad_at, minutes):
    """Check every 10 seconds. Returns the messages as (second, kind)."""
    rules, messages = AlertRules(3, 60, 1800), []
    for now in range(1000, 1000 + minutes * 60, 10):
        kind = rules.next_message(now, is_bad_at(now - 1000))
        if kind:
            messages.append((now - 1000, kind))
            rules.sent(kind, now)
    return messages


CASES = {
    "always healthy": (lambda s: False, 120, []),
    "two bad checks, as after a crash that heals itself": (lambda s: 100 <= s < 120, 10, []),
    "one bad check every minute of a two-hour sale": (lambda s: s % 60 == 0, 120, []),
    "behind for 5 minutes": (lambda s: 100 <= s < 400, 15, [(120, "alert"), (460, "clear")]),
    "behind for a whole two-hour sale": (
        lambda s: s < 7200,
        125,
        [(20, "alert"), (1820, "reminder"), (3620, "reminder"), (5420, "reminder"), (7260, "clear")],
    ),
    "on and off while recovering: one alert, one all-clear": (
        lambda s: s < 300 or (s < 600 and s % 50 == 0),
        15,
        [(20, "alert"), (620, "clear")],
    ),
}


def main():
    failed = False
    for name, (is_bad_at, minutes, expected) in CASES.items():
        messages = play(is_bad_at, minutes)
        failed |= messages != expected
        print("ok     " if messages == expected else "DIFFERS", name, messages)
    rules = AlertRules(1, 60, 1800)
    retried = rules.next_message(0, True) == rules.next_message(10, True) == "alert"
    print("ok     " if retried else "DIFFERS", "an email that was not delivered is tried again")
    if failed or not retried:
        raise SystemExit("FAILED")
    print("PASSED")


if __name__ == "__main__":
    main()
