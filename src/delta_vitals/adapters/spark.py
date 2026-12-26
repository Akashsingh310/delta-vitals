from typing import Any

from .base import Adapter


class SparkAdapter(Adapter):
    mode = "spark"

    def __init__(self, spark: Any):
        self.spark = spark

    def _query(self, sql, params=None):
        frame = self.spark.sql(sql, args=params) if params else self.spark.sql(sql)
        return [r.asDict(recursive=True) if hasattr(r, "asDict") else dict(r)
                for r in frame.collect()]
