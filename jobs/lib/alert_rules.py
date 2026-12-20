"""When to send an alert, a reminder and an all-clear. No clock, database or email in here."""

# The reasons for these values are in deliverables/runbook.md, "Why these limits".
CHECK_EVERY = 10
BAD_CHECKS_TO_FIRE = 3  # a crash that heals itself in under a minute should not wake anyone
GOOD_SECONDS_TO_CLEAR = 60
REMINDER_SECONDS = 30 * 60


class AlertRules:
    """Turns a series of good and bad checks into as few messages as possible."""

    def __init__(self, bad_checks_to_fire, good_seconds_to_clear, reminder_seconds):
        self.bad_checks_to_fire = bad_checks_to_fire
        self.good_seconds_to_clear = good_seconds_to_clear
        self.reminder_seconds = reminder_seconds
        self.bad_checks = 0
        self.problem_since = None
        self.good_since = None
        self.last_message = None  # None means no alert is open

    def next_message(self, now, is_bad):
        """Return "alert", "reminder", "clear" or None. Call sent() once the message has gone out."""
        if is_bad:
            self.good_since = None
            self.bad_checks += 1
            self.problem_since = self.problem_since or now
            if self.last_message is None:
                return "alert" if self.bad_checks >= self.bad_checks_to_fire else None
            return "reminder" if now - self.last_message >= self.reminder_seconds else None

        self.bad_checks = 0
        self.good_since = self.good_since or now
        if self.last_message is None:
            self.problem_since = None
            return None
        return "clear" if now - self.good_since >= self.good_seconds_to_clear else None

    def sent(self, message, now):
        """Record that a message was delivered. If it was not, the next check tries again."""
        if message == "clear":
            self.last_message = self.problem_since = None
        else:
            self.last_message = now
