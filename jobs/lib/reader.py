"""Where rows come from. This is the only module that knows the feed is a folder of files.

Every reader returns the same columns, so the rest of the pipeline does not care about the source:
    source, position   which delivery this line is, and where in it
    batch_file         the file name the storefront gave the batch
    landed_at          when it reached us
    line               the raw text
    layout_known       False when a header shows the columns are not where we expect them
"""

from pyspark.sql import functions as F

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


def read_folder(spark, folder, max_files_per_batch):
    """Stream the lines of each new file in the folder.

    Files are read whole rather than as CSV because some have no header and some have an extra
    column. Spark's CSV reader would apply one layout to all of them.
    """
    files = (
        spark.readStream.format("text")
        .option("wholetext", True)
        .option("pathGlobFilter", "events_*.csv")
        .option("maxFilesPerTrigger", max_files_per_batch)
        .load(folder)
        .select(
            F.col("_metadata.file_name").alias("source"),
            F.col("_metadata.file_modification_time").alias("landed_at"),
            # PostgreSQL text cannot hold a zero byte, so one would block the whole batch.
            F.split(F.regexp_replace("value", "\\x00", ""), "\r?\n").alias("lines"),
        )
    )
    first_line = F.col("lines")[0]
    return files.withColumn("layout_known", ~first_line.startswith("event_id,") | first_line.startswith(HEADER)).select(
        "source",
        F.posexplode("lines").alias("position", "line"),
        F.col("source").alias("batch_file"),
        "landed_at",
        "layout_known",
    )
