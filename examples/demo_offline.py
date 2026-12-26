"""Runs the real scanner against invented metadata. No Databricks needed."""
from datetime import datetime, timedelta, timezone

from delta_vitals import HealthChecker

MIB, GIB = 1024 ** 2, 1024 ** 3
NOW = datetime.now(timezone.utc)


class Row(dict):
    def asDict(self, recursive=False):
        return dict(self)


class Frame:
    def __init__(self, rows):
        self.rows = [Row(r) for r in rows]

    def collect(self):
        return self.rows


class DemoSpark:
    tables = {
        "orders": (6 * GIB, 4200, ["order_date"]),
        "events": (900 * MIB, 180, []),
        "customers": (2 * GIB, 16, []),
        "payroll": None,  # permission denied
    }

    clustering = {"events": ["event_date"]}

    def sql(self, query, args=None):
        if "information_schema" in query:
            rows = [{"table_name": n, "table_type": "MANAGED", "data_source_format": "DELTA"}
                    for n in self.tables]
            rows.append({"table_name": "v_orders", "table_type": "VIEW"})
            return Frame(rows)
        name = query.split("`")[-2]
        if self.tables[name] is None:
            raise PermissionError("[INSUFFICIENT_PERMISSIONS] User does not have SELECT")
        size, files, partitions = self.tables[name]
        if query.startswith("DESCRIBE DETAIL"):
            return Frame([{"format": "delta", "id": name, "sizeInBytes": size, "numFiles": files,
                           "partitionColumns": partitions,
                           "clusteringColumns": self.clustering.get(name, [])}])
        if name == "events":
            return Frame([{"operation": "STREAMING UPDATE",
                           "timestamp": NOW - timedelta(minutes=20 * i),
                           "operationMetrics": {"numOutputBytes": str(2 * MIB)}}
                          for i in range(60)])
        if name == "customers":
            sizes = dict(minFileSize=90, p25FileSize=110, p50FileSize=128,
                         p75FileSize=135, maxFileSize=160)
            return Frame([{"operation": "OPTIMIZE", "version": 7,
                           "timestamp": NOW - timedelta(days=2),
                           "operationParameters": {"zOrderBy": '["customer_id"]'},
                           "operationMetrics": {k: str(v * MIB) for k, v in sizes.items()}}])
        old = {"operation": "WRITE", "version": 1, "timestamp": NOW - timedelta(days=20),
               "operationMetrics": {"numRemovedFiles": "1500", "numRemovedBytes": str(3 * GIB)}}
        merges = [{"operation": "MERGE", "timestamp": NOW - timedelta(hours=i),
                   "operationMetrics": {"numTargetRowsCopied": "900000",
                                        "numTargetRowsUpdated": "4000"}} for i in range(5)]
        return Frame(merges + [old])


if __name__ == "__main__":
    report = HealthChecker(spark=DemoSpark()).scan("main.sales")
    report.show()
    report.to_html("demo-report.html")
    report.to_json("demo-report.json")
