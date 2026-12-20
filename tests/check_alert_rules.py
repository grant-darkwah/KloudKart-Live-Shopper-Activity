"""Play hours of checks through the alert rules in a moment.

Run: python3 tests/check_alert_rules.py
"""

from pipeline_code import alert_rules

START = 1000  # any moment that is not 0


def new_rules():
    return alert_rules.AlertRules(
        alert_rules.BAD_CHECKS_TO_FIRE, alert_rules.GOOD_SECONDS_TO_CLEAR, alert_rules.REMINDER_SECONDS
    )


def retries_undelivered_alert():
    """An alert that could not be sent must be offered again at the next check."""
    rules = new_rules()
    for check in range(alert_rules.BAD_CHECKS_TO_FIRE):
        first_offer = rules.next_message(START + check * alert_rules.CHECK_EVERY, True)
    second_offer = rules.next_message(START + alert_rules.BAD_CHECKS_TO_FIRE * alert_rules.CHECK_EVERY, True)
    return first_offer == second_offer == "alert"


def play(is_bad_at, minutes):
    """Check as often as the monitor does, with its limits. Returns the messages as (second, kind)."""
    rules = new_rules()
    messages = []
    for second in range(0, minutes * 60, alert_rules.CHECK_EVERY):
        kind = rules.next_message(START + second, is_bad_at(second))
        if kind:
            messages.append((second, kind))
            rules.sent(kind, START + second)
    return messages


# What happens: (is the check at this second bad?, minutes to play, expected messages)
CASES = {
    "always healthy": (lambda second: False, 120, []),
    "two bad checks, as after a crash that heals itself": (lambda second: 100 <= second < 120, 10, []),
    "one bad check every minute of a two-hour sale": (lambda second: second % 60 == 0, 120, []),
    "behind for 5 minutes": (lambda second: 100 <= second < 400, 15, [(120, "alert"), (460, "clear")]),
    "behind for a whole two-hour sale": (
        lambda second: second < 7200,
        125,
        [(20, "alert"), (1820, "reminder"), (3620, "reminder"), (5420, "reminder"), (7260, "clear")],
    ),
    "on and off while recovering: one alert, one all-clear": (
        lambda second: second < 300 or (second < 600 and second % 50 == 0),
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
    retried = retries_undelivered_alert()
    print("ok     " if retried else "DIFFERS", "an email that was not delivered is tried again")
    if failed or not retried:
        raise SystemExit("FAILED")
    print("PASSED")


if __name__ == "__main__":
    main()
