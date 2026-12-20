"""One log format for the job, the simple script and the monitor."""

import logging
import time


def start_logging():
    """Log to the container's output, with times in UTC."""
    logging.Formatter.converter = time.gmtime
    logging.basicConfig(level=logging.INFO, format="%(asctime)sZ %(name)s %(message)s")
