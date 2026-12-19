"""Stream shopper events from the landing folder into PostgreSQL.

Run: docker compose exec spark spark-submit /opt/kloudkart/jobs/stream_events.py
"""

import argparse
import logging
import os
import time

from pyspark.sql import SparkSession

from lib.reader import read_folder
from lib.validate import clean
from lib.writer import BatchWriter


def parse_arguments():
    default_checkpoint = f"{os.environ.get('CHECKPOINT_DIR')}/{os.environ.get('CHECKPOINT_NAME', 'stream_events')}"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--landing", default=os.environ.get("LANDING_DIR"))
    parser.add_argument("--checkpoint", default=default_checkpoint)
    parser.add_argument("--every", type=int, default=10, help="seconds between batches")
    parser.add_argument("--max-files", type=int, default=1000, help="most files in one batch")
    parser.add_argument("--catch-up", action="store_true", help="process what has landed, then stop")
    return parser.parse_args()


def main():
    arguments = parse_arguments()
    logging.Formatter.converter = time.gmtime
    logging.basicConfig(level=logging.INFO, format="%(asctime)sZ %(name)s %(message)s")
    logging.getLogger("py4j").setLevel(logging.WARNING)

    spark = (
        SparkSession.builder.appName("stream_events")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.legacy.timeParserPolicy", "CORRECTED")
        # Above 32 files Spark checks them with one task each, which took 3-5 s per 100 files on 2 CPUs.
        .config("spark.sql.sources.parallelPartitionDiscovery.threshold", 10_000)
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    writer = BatchWriter()

    trigger = {"availableNow": True} if arguments.catch_up else {"processingTime": f"{arguments.every} seconds"}
    events = clean(read_folder(spark, arguments.landing, arguments.max_files))
    query = (
        events.writeStream.foreachBatch(lambda batch, batch_id: writer.write(batch.collect(), batch_id))
        .option("checkpointLocation", arguments.checkpoint)
        .queryName("stream_events")
        .trigger(**trigger)
        .start()
    )
    logging.info("streaming from %s, checkpoint %s", arguments.landing, arguments.checkpoint)
    query.awaitTermination()


if __name__ == "__main__":
    main()
