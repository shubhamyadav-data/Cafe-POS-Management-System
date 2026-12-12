# Phase 1 - Existing Architecture

## Scope

This document records the initial inspection of the existing Roddy Coffee POS.
Phase 1 is read-only: no POS or owner-dashboard application file was changed.

## Existing entry points

- `pos_app.py` - Streamlit point-of-sale application.
- `dashboard_app.py` - Streamlit owner dashboard.
- `telegram_bot.py` - Telegram bot interface for reports.
- `roddy_cafe.db` - local SQLite operational database.

## Existing modules

- `db.py` - SQLite initialization and database operations.
- `billing.py` and `bills.py` - billing and bill records.
- `business.py` - shop configuration and business metadata.
- `reports.py` - dashboard reporting queries.
- `menu_import.py` and `menu_admin.py` - product menu management.
- `excel_export.py` - spreadsheet exports.
- `pdf_receipt.py` - PDF receipt generation.
- `dashboard_settings.py` - owner dashboard settings.
- `logging_setup.py` - application logging.

## Operational data flow

The POS writes directly to the local SQLite database. The owner dashboard reads the
same database through `reports.py`. The Telegram bot also reads operational reporting
data. The analytical platform will extract a copy of the SQLite data separately and
will not replace or modify these application paths.

## Phase 1 verification target

The existing database must pass SQLite integrity checks, and the source schema,
indexes, foreign keys, and row counts must be recorded in
`docs/database_design/sqlite_inspection.json` before analytical ETL work begins.
