# Installation and authentication

Notebook mode uses the Spark session you pass and therefore your identity. No credentials needed.

CLI mode reads `DATABRICKS_SERVER_HOSTNAME` and `DATABRICKS_HTTP_PATH`, plus either:

1. `DATABRICKS_CLIENT_ID` and `DATABRICKS_CLIENT_SECRET` (service principal, OAuth M2M;
   preferred). Grant it CAN USE on the warehouse.
2. `DATABRICKS_TOKEN` (personal access token; development only).

The CLI does not read `.env` files itself.
