"""Checks for command-line options shared by both designs."""

import argparse


def positive_number(text):
    """A whole number of 1 or more. A batch of 0 files would never finish."""
    if not text.isdecimal() or int(text) == 0:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number of 1 or more")
    return int(text)
