"""The agreed rules about the feed, in plain Python. The evidence for them is in deliverables/data_findings.md."""

COLUMNS = [
    "event_id",
    "event_time",
    "session_id",
    "customer_id",
    "product_id",
    "category",
    "event_type",
    "quantity",
    "unit_price",
    "currency",
    "device",
    "city",
]
HEADER = ",".join(COLUMNS)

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
