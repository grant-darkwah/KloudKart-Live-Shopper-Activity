"""Check that Spark can write to PostgreSQL and read the same rows back.

Run: docker compose exec spark spark-submit /opt/kloudkart/jobs/smoke_test.py
"""

import os

import psycopg
from pyspark.sql import SparkSession

TABLE = "smoke_test"
ROW_COUNT = 1000


def main():
    url = f"jdbc:postgresql://{os.environ['PGHOST']}:{os.environ['PGPORT']}/{os.environ['PGDATABASE']}"
    login = {
        "user": os.environ["PGUSER"],
        "password": os.environ["PGPASSWORD"],
        "driver": "org.postgresql.Driver",
    }
    spark = SparkSession.builder.appName("smoke_test").getOrCreate()
    spark.sparkContext.setLogLevel("WARN")

    sent = spark.range(ROW_COUNT)
    try:
        sent.write.jdbc(url, TABLE, mode="overwrite", properties=login)
        received = spark.read.jdbc(url, TABLE, properties=login)
        missing = sent.exceptAll(received).count()
        extra = received.exceptAll(sent).count()
    finally:
        # psycopg finds the connection details in the PG* environment variables.
        with psycopg.connect() as connection:
            connection.execute(f"DROP TABLE IF EXISTS {TABLE}")

    print(f"Spark {spark.version}: {ROW_COUNT} rows sent, {missing} missing, {extra} extra")
    spark.stop()
    if missing or extra:
        raise SystemExit("FAILED: the rows read back differ from the rows sent")
    print("PASSED: Spark can write to and read from PostgreSQL")


if __name__ == "__main__":
    main()
