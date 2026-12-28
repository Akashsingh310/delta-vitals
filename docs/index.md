---
title: Delta Lake Health Checks for Databricks
description: delta-vitals is a free, read-only Python library that finds small files, VACUUM, OPTIMIZE and clustering issues in Databricks Delta tables.
---

# delta-vitals: Delta Lake health checks for Databricks

delta-vitals is a free, open-source Python library that checks the health of Delta tables on
Databricks. It finds small files, tables that may need OPTIMIZE or VACUUM, and partitioning,
clustering and MERGE problems. It suggests SQL to review and never changes your tables.

![delta-vitals health report for a Databricks Delta table](images/report.png)

## Quick start

```python
%pip install delta-vitals
```

```python
from delta_vitals import diagnose

diagnose("main.sales.orders")
```

## Learn more

- [How to find small files in a Delta table](guides/find-small-files-delta-table.md)
- [All health checks and thresholds](checks.md)
- [Introduction on Medium](https://medium.com/databrickscommunity/i-built-delta-vitals-an-open-source-health-checker-for-delta-lake-tables-in-databricks-1635ca1e91b9)
- [delta-vitals on PyPI](https://pypi.org/project/delta-vitals/)
