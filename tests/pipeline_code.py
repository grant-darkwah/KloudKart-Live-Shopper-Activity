"""The one place where the tests reach into the pipeline's own code, which lives in jobs/."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "jobs"))
from lib import alert_rules, cart_watch

__all__ = ["alert_rules", "cart_watch"]
