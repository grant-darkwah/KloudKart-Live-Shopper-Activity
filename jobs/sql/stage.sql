-- A private table for one batch. It disappears when the transaction ends, either way.
CREATE TEMP TABLE staged_rows (
    source          text,
    position        bigint,
    batch_file      text,
    landed_at       timestamptz,
    is_data         boolean, -- false for header and blank lines, kept so that every file is recorded
    reject_reason   text,
    raw_line        text,
    event_key       uuid,
    contents_key    uuid,
    event_id        text,
    event_time      timestamptz,
    kind            text,
    category        text,
    product_id      text,
    session_id      text,
    customer_id     text,
    quantity        integer,
    unit_price_ghs  numeric(12, 2),
    device          text,
    city            text,
    ab_variant      text,
    raw_event_type  text,
    raw_category    text,
    raw_quantity    text,
    raw_unit_price  text,
    raw_currency    text
) ON COMMIT DROP;
