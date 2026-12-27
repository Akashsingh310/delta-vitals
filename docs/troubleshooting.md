# Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Missing environment variables | Set the variables in docs/auth.md |
| Cannot list catalog.schema | Check the name and USE CATALOG / USE SCHEMA |
| Status PARTIAL | See Unavailable: a "history error" is usually permissions; for "VACUUM assessment", raise `history_limit` (the default is 1000) or check the retention property |
| Many skipped objects | Views and non-Delta tables are skipped; reasons are listed |
| `tables_truncated` above 0 | Raise `--max-tables` |
| Slow scan | Two metadata queries per table; in notebooks set `max_workers` to 4, or lower `history_limit` |
