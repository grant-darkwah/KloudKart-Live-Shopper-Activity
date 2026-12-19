"""Watch how fresh the numbers are, and email someone when they stop being fresh.

Runs in its own container, so that it survives the streaming job.

Run once, to see the state now: docker compose exec monitor python3 jobs/monitor.py --status
"""

import argparse
import logging
import os
import smtplib
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

import psycopg

from lib.alert_rules import AlertRules
from lib.cart_watch import read_categories, write_cart_email

TARGET_SECONDS = 30  # agreed with Nana: from a file landing to its rows being queryable
CHECK_EVERY = 10
BAD_CHECKS_TO_FIRE = 3  # a crash that heals itself in under a minute should not wake anyone
GOOD_SECONDS_TO_CLEAR = 60
REMINDER_SECONDS = 30 * 60
QUIET_FEED_SECONDS = 10 * 60  # the storefront normally sends a file every 3 seconds
CART_CHECK_EVERY = 60
CART_GOOD_SECONDS_TO_CLEAR = 5 * 60
log = logging.getLogger("monitor")


@dataclass
class State:
    lag: float  # age in seconds of the stalest rows: waiting now, or stored since the last check
    waiting: int  # files that landed and cannot be queried yet
    newest_file_age: float | None
    problem: str = ""


def read_state(landing, since):
    """Compare the landing folder with what the database says is queryable."""
    now = time.time()
    landed = {}
    for entry in os.scandir(landing):
        # Spark passes over empty files, so they would otherwise look stuck for ever.
        if entry.name.startswith("events_") and entry.name.endswith(".csv") and entry.stat().st_size > 0:
            landed[entry.name] = entry.stat().st_mtime
    newest = now - max(landed.values()) if landed else None
    try:
        with psycopg.connect(connect_timeout=5) as connection:
            queryable = connection.execute(
                "SELECT batch_file, extract(epoch FROM queryable_at)::float8,"
                " extract(epoch FROM queryable_at - landed_at)::float8"
                # Only files still in the folder, so that a check stays quick when years of files are stored.
                " FROM landed_files WHERE batch_file = ANY(%s) AND queryable_at IS NOT NULL",
                (list(landed),),
            ).fetchall()
    except psycopg.Error as error:
        # The reason goes to the log. The email names only the kind, as its reader cannot act on more.
        log.error("the database cannot be read: %s", error)
        return State(float("inf"), 0, newest, f"the database cannot be read ({type(error).__name__})")
    done = {name for name, _, _ in queryable}
    waiting = [now - landed_at for name, landed_at in landed.items() if name not in done]
    recent = [seconds for _, stored_at, seconds in queryable if stored_at > since]
    return State(max([*waiting, *recent, 0.0]), len(waiting), newest)


def write_email(kind, state, minutes, worst):
    """Return the subject and text. Written for the person on call, not for a developer."""
    lag = f"{state.lag:.0f} seconds" if not state.problem else "unknown"
    if kind == "clear":
        return (
            "[Kloud Kart] CLEARED: shopper numbers are fresh again",
            f"New shopper activity is visible within {TARGET_SECONDS} seconds again.\n"
            f"The problem lasted about {minutes:.1f} minutes. Worst delay seen: {worst}.\n\n"
            "Nothing to do now. Rows that were waiting have been added.\n",
        )
    label = "STILL STALE" if kind == "reminder" else "STALE"
    cause = state.problem or f"{state.waiting} files are waiting; the oldest rows are {lag} old"
    return (
        f"[Kloud Kart] {label}: shopper numbers are behind",
        f"What is wrong: {cause}. The limit is {TARGET_SECONDS} seconds.\n"
        "What it means: the scoreboard is missing the latest activity. What it already shows is right.\n\n"
        "Who acts: the analyst on call.\n"
        'First step: open deliverables/runbook.md at "The freshness alert fired" and run the status command there.\n'
        "Tell Nana if a promotion is running: do not change a discount using the live numbers until this clears.\n",
    )


def write_quiet_email(is_quiet, age):
    if is_quiet:
        return (
            "[Kloud Kart] QUIET: no shopper activity is arriving",
            f"No file has arrived from the storefront for {age / 60:.0f} minutes. Our system is not behind.\n\n"
            "First step: open the shop. If it is down or very quiet, that explains it.\n"
            "If shoppers are active, call the web team: their feed has stopped.\n",
        )
    return "[Kloud Kart] CLEARED: shopper activity is arriving again", "Files are arriving again. Nothing to do.\n"


def send(subject, text, to):
    """Send an email. Returns False when it could not be delivered, so that it is tried again."""
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = subject, os.environ["ALERT_FROM"], to
    message.set_content(text)
    try:
        with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ["SMTP_PORT"]), timeout=5) as server:
            server.send_message(message)
    except OSError as error:
        log.error("email not sent, will try again: %s", error)
        return False
    log.info("email sent: %s", subject)
    return True


def watch_carts(rules_by_category, now):
    """Email Nana when a category's carts fill up but its sales do not follow."""
    try:
        with psycopg.connect(connect_timeout=5) as connection:
            categories = read_categories(connection, datetime.fromtimestamp(now, timezone.utc))
    except psycopg.Error as error:
        log.warning("carts not checked: %s", error)
        return
    for sales in categories:
        if not sales.can_judge:  # too quiet to say anything, good or bad
            continue
        rules = rules_by_category.setdefault(
            sales.category, AlertRules(BAD_CHECKS_TO_FIRE, CART_GOOD_SECONDS_TO_CLEAR, REMINDER_SECONDS)
        )
        kind = rules.next_message(now, sales.is_weak)
        if kind and send(*write_cart_email(kind, sales), os.environ["SALES_ALERT_TO"]):
            rules.sent(kind, now)


def watch(landing):
    rules = AlertRules(BAD_CHECKS_TO_FIRE, GOOD_SECONDS_TO_CLEAR, REMINDER_SECONDS)
    last_check, worst = time.time(), 0.0
    feed_seen = quiet_open = False
    on_call = os.environ["ALERT_TO"]
    cart_rules, next_cart_check = {}, 0.0
    while True:
        checked_at = time.time()
        state = read_state(landing, since=last_check)
        last_check = checked_at
        is_bad = state.lag > TARGET_SECONDS
        worst = max(worst, state.lag) if is_bad or rules.last_message else 0.0
        log.info("lag_s=%.1f waiting=%s %s %s", state.lag, state.waiting, "BAD" if is_bad else "ok", state.problem)

        kind = rules.next_message(checked_at, is_bad)
        if kind:
            problem_end = rules.good_since or checked_at
            minutes = (problem_end - rules.problem_since) / 60
            worst_text = "unknown, the database was unreachable" if worst == float("inf") else f"{worst:.0f} seconds"
            if send(*write_email(kind, state, minutes, worst_text), on_call):
                rules.sent(kind, checked_at)

        # A quiet feed is a different problem with a different owner, so it has its own message.
        age = state.newest_file_age
        is_quiet = age is not None and age > QUIET_FEED_SECONDS
        feed_seen = feed_seen or (age is not None and age < CHECK_EVERY * 2)
        if feed_seen and is_quiet != quiet_open and send(*write_quiet_email(is_quiet, age), on_call):
            quiet_open = is_quiet

        # Stale numbers would look like missing sales, so carts are judged only while we are up to date.
        if not is_bad and checked_at >= next_cart_check:
            watch_carts(cart_rules, checked_at)
            next_cart_check = checked_at + CART_CHECK_EVERY

        time.sleep(max(0.0, CHECK_EVERY - (time.time() - checked_at)))


def print_status(landing):
    state = read_state(landing, since=time.time() - 60)
    healthy = state.lag <= TARGET_SECONDS
    print("HEALTHY" if healthy else "BEHIND", f"- {state.problem}" if state.problem else "")
    if state.problem:
        return
    print(f"stalest rows, now or in the last minute: {state.lag:.0f} s (limit {TARGET_SECONDS} s)")
    print(f"files waiting: {state.waiting}")
    if state.newest_file_age is not None:
        print(f"last file arrived: {state.newest_file_age:.0f} s ago")
    with psycopg.connect() as connection:
        rows = connection.execute("SELECT * FROM check_rows").fetchone()
        try:
            wrong = connection.execute("SELECT count(*) FROM check_scoreboard").fetchone()[0]
        except psycopg.errors.UndefinedTable:
            wrong = "not known: the scoreboard was rebuilt and the job has not started since"
    print("rows landed {} = events {} + duplicates {} + rejected {}, difference {}".format(*rows))
    print(f"scoreboard lines that disagree with the events: {wrong}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", action="store_true", help="print the state once and stop")
    arguments = parser.parse_args()
    landing = Path(os.environ["LANDING_DIR"])
    if arguments.status:
        print_status(landing)
        return
    logging.Formatter.converter = time.gmtime
    logging.basicConfig(level=logging.INFO, format="%(asctime)sZ %(name)s %(message)s")
    watch(landing)


if __name__ == "__main__":
    main()
