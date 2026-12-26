# Architecture

![Architecture](images/architecture.png)

The notebook and the CLI share one engine, and every query passes the same read-only guard.

![Scan flow](images/scan-flow.png)

If one table can't be read, the scan reports it and carries on with the rest.

![Status logic](images/status-logic.png)

A table gets the first status that matches, from top to bottom.

| Module | Job |
|---|---|
| `checker.py` | Public API, scan orchestration |
| `adapters/` | Spark and SQL execution, discovery, read-only guard |
| `checks/` | History parsing and rules |
| `snapshots.py` | Optional local growth tracking |
| `renderers/` | Text and HTML; JSON lives in `models.py` |
| `ai.py` | Opt-in provider interface and output validation |
