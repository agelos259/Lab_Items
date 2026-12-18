# Inventory development branch

This branch contains the locally tested category and subcategory inventory UI, spreadsheet import/export and explicit preview/apply workflow. It does not contain real inventory data, database backups, or production credentials.

## Database and deployment

- Production remains PostgreSQL on Supabase, using `DATABASE_URL` from the process environment or Streamlit secrets. Do not commit credentials.
- The application initializes its schema and adds missing columns/tables on startup. Review and test these migrations against a separate staging PostgreSQL/Supabase database and back up production before deploying or merging.
- Docker Compose is a separate local test installation at `http://localhost:8502/`. Its demo database and credentials are only for localhost. Never point it at production.
- For a new empty hosted database, review the existing default-admin bootstrap before exposing the app publicly; configure secure administrator credentials.
- The new Export Excel and Import Export File pages support ID-based round trips. Imports only write after preview and Apply import; the existing main/default branch is not changed by this development branch.

## Verification

Offline tests: `python tests/check_export_offline.py`, `python tests/check_snapshot_offline.py`, `python tests/check_subcategories_offline.py`. The categorized inventory snapshot was also successfully imported in the local Docker instance; production Supabase was not accessed.
