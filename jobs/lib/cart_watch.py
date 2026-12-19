"""Warn when a category's carts fill up but its sales do not follow."""

from dataclasses import dataclass
from pathlib import Path

QUERY = (Path(__file__).parent.parent / "sql" / "cart_watch.sql").read_text(encoding="utf-8")
WEAK_SHARE = 0.5  # warn when sales are under half of what these carts usually bring
MIN_EXPECTED = 30  # with fewer expected sales, chance alone could halve them


@dataclass
class CategorySales:
    category: str
    carts: int
    purchases: int
    expected: float | None  # None when there is nothing to compare with

    @property
    def can_judge(self):
        return self.expected is not None and self.expected >= MIN_EXPECTED

    @property
    def is_weak(self):
        return self.can_judge and self.purchases < self.expected * WEAK_SHARE


def read_categories(connection, as_of):
    return [CategorySales(*row) for row in connection.execute(QUERY, {"as_of": as_of})]


def write_cart_email(kind, sales):
    """Return the subject and text, for Nana rather than for the person on call."""
    if kind == "clear":
        return (
            f"[Kloud Kart] {sales.category}: shoppers are buying again",
            f"Sales in {sales.category} are back near their usual level for the number of carts.\n",
        )
    return (
        f"[Kloud Kart] {sales.category}: carts are filling, but few are buying",
        f"In the last 15 minutes shoppers added to cart {sales.carts} times in {sales.category} and bought "
        f"{sales.purchases} times.\nThat many carts usually bring about {sales.expected:.0f} sales.\n\n"
        "Worth checking now:\n"
        "1. Does checkout work? Try to buy one item in this category.\n"
        "2. Is the promotion price showing in the cart?\n"
        "3. If both are fine, the discount may not be enough. You can still change it while the sale runs.\n",
    )
