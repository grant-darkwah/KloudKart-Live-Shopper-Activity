"""Turn raw lines into typed events, and say why a line cannot be used.

Nothing is dropped here. Every line comes out, either clean or with a reject_reason. The rules and
the evidence for them are in data_findings.md.
"""

from pyspark.sql import functions as F

from lib.reader import COLUMNS

KIND_OF_EVENT_TYPE = {
    "view": "view",
    "View": "view",
    "product_view": "view",
    "PAGE_VIEW": "view",
    "add_to_cart": "cart",
    "cart_add": "cart",
    "AddToCart": "cart",
    "purchase": "purchase",
    "Purchase": "purchase",
    "PURCHASE": "purchase",
    "checkout": "purchase",
}
CATEGORY_OF_LABEL = {
    "phones and accessories": "Phones and Accessories",
    "appliances": "Appliances",
    "fashion": "Fashion",
    "groceries": "Groceries",
}
# The order the writer copies columns in. It matches jobs/sql/stage.sql.
STAGED_COLUMNS = [
    "source",
    "position",
    "batch_file",
    "landed_at",
    "is_data",
    "reject_reason",
    "raw_line",
    "event_key",
    "contents_key",
    "event_id",
    "event_time",
    "kind",
    "category",
    "product_id",
    "session_id",
    "customer_id",
    "quantity",
    "unit_price_ghs",
    "device",
    "city",
    "ab_variant",
    "raw_event_type",
    "raw_category",
    "raw_quantity",
    "raw_unit_price",
    "raw_currency",
]
LINE_SCHEMA = ", ".join(f"{name} string" for name in [*COLUMNS, "ab_variant"])


def lookup(mapping, key):
    pairs = [F.lit(text) for pair in mapping.items() for text in pair]
    return F.create_map(*pairs)[key]


def count_columns(line):
    """Count the columns, ignoring commas inside quotes such as "Accra, Greater Accra"."""
    return F.size(F.split(F.regexp_replace(line, '"[^"]*"', ""), ",", -1))


def parse_time(text):
    """Read the four time formats in the feed. Anything else, or an impossible date, gives null."""
    return F.coalesce(
        F.when(text.rlike(r"^\d{13}$"), F.timestamp_millis(text.try_cast("bigint"))),
        F.when(text.rlike(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$"), F.try_to_timestamp(text, F.lit("yyyy-MM-dd HH:mm:ss"))),
        F.when(text.rlike(r"^\d{4}-\d\d-\d\dT"), F.try_to_timestamp(text, F.lit("yyyy-MM-dd'T'HH:mm:ssXXX"))),
        F.when(text.rlike(r"^\d\d/\d\d/\d{4} \d\d:\d\d$"), F.try_to_timestamp(text, F.lit("dd/MM/yyyy HH:mm"))),
    )


def parse_price(price, currency):
    """Price in cedis. GHp is pesewas, 100 to the cedi. Unusable prices give null, never a guess."""
    amount = F.when(price.rlike(r"^\d+(\.\d+)?$"), price.try_cast("decimal(14,2)"))
    cedis = F.when(currency == "GHS", amount).when(currency == "GHp", amount / 100)
    return F.when(cedis > 0, cedis.try_cast("decimal(12,2)"))


def parse_quantity(text):
    quantity = F.when(text.rlike(r"^\d+$"), text.try_cast("int"))
    return F.when(quantity > 0, quantity)


def as_utc_text(timestamp):
    """Send times as text with their offset, so Python's local time zone cannot shift them."""
    return F.date_format(timestamp, "yyyy-MM-dd HH:mm:ss.SSSSSSXXX")


def clean(lines):
    """Add the typed columns and a reject_reason to the lines from a reader."""
    parsed = lines.withColumn("row", F.from_csv("line", LINE_SCHEMA))
    original = {name: F.coalesce(F.col(f"row.{name}"), F.lit("")) for name in COLUMNS}
    label = F.regexp_replace(F.lower(F.trim(original["category"])), "&", "and")
    is_data = (F.trim("line") != "") & ~F.col("line").startswith("event_id,")
    typed = parsed.select(
        "source",
        "position",
        "batch_file",
        as_utc_text(F.col("landed_at")).alias("landed_at"),
        is_data.alias("is_data"),
        F.col("line").alias("raw_line"),
        "layout_known",
        count_columns(F.col("line")).alias("column_count"),
        F.md5(F.concat_ws("\x1f", *original.values())).alias("event_key"),
        F.md5(F.concat_ws("\x1f", *[original[name] for name in COLUMNS[1:]])).alias("contents_key"),
        original["event_id"].alias("event_id"),
        as_utc_text(parse_time(original["event_time"])).alias("event_time"),
        lookup(KIND_OF_EVENT_TYPE, original["event_type"]).alias("kind"),
        F.coalesce(lookup(CATEGORY_OF_LABEL, label), F.lit("Unknown")).alias("category"),
        F.nullif(original["product_id"], F.lit("")).alias("product_id"),
        F.nullif(original["session_id"], F.lit("")).alias("session_id"),
        F.nullif(original["customer_id"], F.lit("")).alias("customer_id"),
        parse_quantity(original["quantity"]).alias("quantity"),
        parse_price(original["unit_price"], original["currency"]).alias("unit_price_ghs"),
        original["device"].alias("device"),
        original["city"].alias("city"),
        F.col("row.ab_variant").alias("ab_variant"),
        original["event_type"].alias("raw_event_type"),
        original["category"].alias("raw_category"),
        original["quantity"].alias("raw_quantity"),
        original["unit_price"].alias("raw_unit_price"),
        original["currency"].alias("raw_currency"),
    )
    reason = (
        F.when(~F.col("is_data"), None)
        .when(~F.col("layout_known"), "unexpected header")
        .when(F.col("column_count") < len(COLUMNS), "cut-off row")
        .when(F.col("event_time").isNull(), "unreadable time")
        .when(F.col("kind").isNull(), "unknown event type")
    )
    return typed.withColumn("reject_reason", reason).select(*STAGED_COLUMNS)
