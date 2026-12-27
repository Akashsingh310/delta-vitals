# Security and privacy

- Only single statements starting with SELECT, SHOW or DESCRIBE can be sent, without string
  literals or comments. AI calls (`ai_gen`, `ai_query`) are separate. This is a guard, not a
  substitute for least-privilege grants.
- Identifiers are backtick-escaped; the schema value is a bound parameter.
- No table rows are read, except rows of `information_schema.tables`.
- Common secret patterns are redacted from errors. Redaction is best effort.
- Reports contain table and column names. Treat them as internal.
- Network egress: your workspace only, unless you construct an AI provider or pass `ai=True`. The AI payload holds
  metrics and findings, with object and column names removed unless `include_names=True`.
- `DatabricksServingProvider` uses HTTPS only and does not follow redirects.
- Snapshot files are written only to the path you give.
