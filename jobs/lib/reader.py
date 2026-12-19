"""Where rows come from: a folder of files, or a queue. No other module knows how either one works.

Every reader returns the same columns, so the rest of the pipeline does not care about the source:
    source, position   which delivery this line is, and where in it: file and line, or partition and offset
    batch_file         the file name the storefront gave the batch
    landed_at          when it reached us
    line               the raw text
    layout_known       False when a header shows the columns are not where we expect them
"""

from pyspark.sql import functions as F

from lib.rules import HEADER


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


def read_topic(spark, servers, topic, max_rows_per_batch):
    """Stream the messages of a topic. Each one is a row, and a header names the file it would have been in.

    No header line is sent, so the columns are taken to be in the documented order. If messages expire before
    they are read, Spark stops with an error, which is what we want: a gap must not pass unnoticed.
    """
    batch_file = F.expr("get(filter(headers, header -> header.key = 'batch_file'), 0).value").cast("string")
    return (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", servers)
        .option("subscribe", topic)
        .option("startingOffsets", "earliest")  # without a checkpoint, read everything the queue still has
        .option("includeHeaders", True)
        .option("maxOffsetsPerTrigger", max_rows_per_batch)
        .load()
        .select(
            F.concat_ws("-", "topic", "partition").alias("source"),
            F.col("offset").alias("position"),
            F.coalesce(F.regexp_replace(F.col("value").cast("string"), "\\x00", ""), F.lit("")).alias("line"),
            F.coalesce(batch_file, F.col("topic")).alias("batch_file"),
            F.col("timestamp").alias("landed_at"),
            F.lit(True).alias("layout_known"),
        )
    )
