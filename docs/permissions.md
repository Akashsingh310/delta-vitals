# Permissions

| Operation | Expected need | If denied |
|---|---|---|
| Discovery | USE CATALOG, USE SCHEMA | Scan fails with a schema error |
| DESCRIBE DETAIL | SELECT on the table | Table marked ERROR |
| DESCRIBE HISTORY | SELECT on the table | Table marked PARTIAL, unless it has warnings |
| CLI mode | CAN USE on a SQL Warehouse | Connection error |

`information_schema` and SHOW TABLES list only what your principal can see.
