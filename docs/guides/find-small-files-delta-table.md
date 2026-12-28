---
title: How to Find Small Files in a Delta Table (Databricks)
description: Find small files in a Databricks Delta table with DESCRIBE DETAIL, check a whole schema with Python, and decide when to run OPTIMIZE.
---

# How to find small files in a Delta table

Run `DESCRIBE DETAIL` and divide `sizeInBytes` by `numFiles` to get the average file size. As a
starting point, look closer at a table of 128 MiB or more whose files average under 16 MiB.

## Check one table

```sql
DESCRIBE DETAIL main.sales.orders;
```

Or calculate the average in a Databricks notebook:

```python
d = spark.sql("DESCRIBE DETAIL main.sales.orders").first()
avg_mib = d["sizeInBytes"] / max(d["numFiles"], 1) / 1024**2
print(f"{d['numFiles']:,} files, average {avg_mib:.1f} MiB")
```

For example, a 6 GiB table with 4,200 files averages about 1.5 MiB per file.

## Check every table in a schema

delta-vitals runs this check, and others, on a whole schema:

```python
%pip install delta-vitals
```

```python
from delta_vitals import diagnose

diagnose("main.sales")
```

It reads table metadata and history, not your rows, and never changes a table.

## Fix small files

```sql
OPTIMIZE main.sales.orders;
```

`OPTIMIZE` combines small files into larger ones and uses compute. First check whether predictive
optimization already runs on the table.

If small files keep coming back, look at how the table is written. Frequent small writes are a
common cause.

## When small files are not a problem

- **The table is small.** A few small files rarely matter.
- **The average is misleading.** A few large files can hide many small ones, and the reverse.
- **Queries are already fast enough.** Treat a small average as a reason to look, not proof.

See [all health checks and thresholds](../checks.md).
