"""
Database connection and schema for the Lab Inventory app.
Uses PostgreSQL via psycopg2 (e.g. Supabase).
Connection string is read from st.secrets["DATABASE_URL"].
"""

import os
import psycopg2
import psycopg2.extras
import psycopg2.errors
import streamlit as st


# ── Schema ────────────────────────────────────────────────────────────────────

_SCHEMA_STATEMENTS = [
    """CREATE TABLE IF NOT EXISTS locations (
        location_id   SERIAL PRIMARY KEY,
        location_name TEXT   NOT NULL UNIQUE
    )""",
    """CREATE TABLE IF NOT EXISTS users (
        user_id SERIAL PRIMARY KEY,
        name    TEXT   NOT NULL,
        role    TEXT   NOT NULL,
        email   TEXT   NOT NULL UNIQUE
    )""",
    """CREATE TABLE IF NOT EXISTS projects (
        project_id   SERIAL PRIMARY KEY,
        project_name TEXT   NOT NULL,
        grant_code   TEXT,
        status       TEXT   NOT NULL CHECK(status IN ('Active', 'Completed'))
    )""",
    """CREATE TABLE IF NOT EXISTS categories (
        category_id   SERIAL PRIMARY KEY,
        category_name TEXT   NOT NULL UNIQUE
    )""",
    """CREATE TABLE IF NOT EXISTS login_accounts (
        account_id    SERIAL PRIMARY KEY,
        username      TEXT   NOT NULL UNIQUE,
        password_hash TEXT   NOT NULL,
        salt          TEXT   NOT NULL,
        role          TEXT   NOT NULL DEFAULT 'viewer'
                      CHECK(role IN ('admin', 'viewer'))
    )""",
    """CREATE TABLE IF NOT EXISTS import_log (
        import_id   SERIAL PRIMARY KEY,
        file_hash   TEXT   NOT NULL UNIQUE,
        file_name   TEXT   NOT NULL,
        imported_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        imported_by TEXT   NOT NULL,
        row_count   INTEGER NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS items (
        internal_id          TEXT    PRIMARY KEY,
        item_name            TEXT    NOT NULL,
        category             TEXT,
        category_id          INTEGER REFERENCES categories(category_id),
        model                TEXT,
        manufacturer_sn      TEXT,
        quantity             INTEGER DEFAULT 1,
        condition            TEXT    NOT NULL,
        received             TEXT,
        unit_price_ex_vat    REAL,
        unit_price_inc_vat   REAL,
        total_price_ex_vat   REAL,
        total_price_inc_vat  REAL,
        expected_return_date TEXT,
        project_id           INTEGER REFERENCES projects(project_id),
        user_id              INTEGER REFERENCES users(user_id),
        location_id          INTEGER NOT NULL REFERENCES locations(location_id)
    )""",
]



# ── Connection wrapper ────────────────────────────────────────────────────────

class DBConn:
    """
    Thin psycopg2 wrapper with a sqlite3-compatible API.
    - execute()  → uses RealDictCursor (row["col"] access)
    - scalar()   → returns a single value (for COUNT queries)
    - commit() / rollback() / close()
    - raw        → underlying psycopg2 connection (for pandas)
    - ? placeholders are auto-converted to %s
    """

    def __init__(self, dsn: str):
        # Supabase (and most hosted PostgreSQL) require SSL
        if "sslmode" not in dsn:
            dsn += ("&" if "?" in dsn else "?") + "sslmode=require"
        self._conn = psycopg2.connect(dsn)
        self._conn.autocommit = False

    def execute(self, sql: str, params=()):
        cur = self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(sql.replace("?", "%s"), params or None)
        return cur

    def scalar(self, sql: str, params=()):
        """Execute and return the first column of the first row."""
        cur = self._conn.cursor()
        cur.execute(sql.replace("?", "%s"), params or None)
        row = cur.fetchone()
        return row[0] if row else None

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()

    @property
    def raw(self):
        """Underlying psycopg2 connection (e.g. for pandas read_sql_query)."""
        return self._conn


def get_connection() -> DBConn:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        dsn = st.secrets["DATABASE_URL"]
    if os.environ.get("INVENTORY_DEMO") == "1":
        from urllib.parse import urlparse
        parsed = urlparse(dsn)
        if parsed.hostname not in ("localhost", "127.0.0.1") or parsed.path != "/inventory_demo":
            raise RuntimeError("Demo mode only connects to local inventory_demo.")
    return DBConn(dsn)


# ── Bootstrap ─────────────────────────────────────────────────────────────────

def initialize_db() -> None:
    """Create tables if they don't exist."""
    conn = get_connection()
    cur = conn.raw.cursor()
    for stmt in _SCHEMA_STATEMENTS:
        cur.execute(stmt)
    cur.execute("ALTER TABLE items ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ")
    cur.execute("ALTER TABLE items ADD COLUMN IF NOT EXISTS change_version BIGINT NOT NULL DEFAULT 0")
    cur.execute("""CREATE TABLE IF NOT EXISTS subcategories (
        subcategory_id SERIAL PRIMARY KEY,
        category_id INTEGER NOT NULL REFERENCES categories(category_id),
        subcategory_name TEXT NOT NULL,
        UNIQUE(category_id, subcategory_name),
        UNIQUE(category_id, subcategory_id)
    )""")
    cur.execute("ALTER TABLE items ADD COLUMN IF NOT EXISTS subcategory_id INTEGER")
    cur.execute("""DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='items_subcategory_parent_fk' AND conrelid='items'::regclass) THEN
            ALTER TABLE items ADD CONSTRAINT items_subcategory_parent_fk
                FOREIGN KEY (category_id, subcategory_id) REFERENCES subcategories(category_id, subcategory_id);
            ALTER TABLE items ADD CONSTRAINT items_subcategory_needs_category
                CHECK (subcategory_id IS NULL OR category_id IS NOT NULL);
        END IF;
    END $$""")
    cur.execute("CREATE INDEX IF NOT EXISTS items_subcategory_idx ON items(subcategory_id)")
    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS subcategories_parent_normalized_name_idx ON subcategories(category_id, LOWER(TRIM(subcategory_name)))")
    cur.execute("""CREATE TABLE IF NOT EXISTS import_batches (
        batch_id SERIAL PRIMARY KEY,
        import_id INTEGER REFERENCES import_log(import_id),
        file_name TEXT NOT NULL,
        sheet_name TEXT NOT NULL,
        imported_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        imported_by TEXT NOT NULL,
        row_count INTEGER NOT NULL DEFAULT 0
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS import_batch_items (
        batch_id INTEGER NOT NULL REFERENCES import_batches(batch_id) ON DELETE CASCADE,
        internal_id TEXT NOT NULL REFERENCES items(internal_id) ON DELETE CASCADE,
        original_data JSONB NOT NULL,
        PRIMARY KEY(batch_id, internal_id)
    )""")
    cur.execute("ALTER TABLE categories ADD COLUMN IF NOT EXISTS equipment_group TEXT")
    cur.execute("ALTER TABLE categories ALTER COLUMN equipment_group SET DEFAULT 'Δευτερεύων εξοπλισμός'")
    from inventory import PRIMARY_CATEGORIES, GROUPS, normalize
    cur.execute("SELECT category_id, category_name FROM categories WHERE equipment_group IS NULL")
    for cid, name in cur.fetchall():
        group = GROUPS[0] if normalize(name).strip() in PRIMARY_CATEGORIES else GROUPS[1]
        cur.execute("UPDATE categories SET equipment_group=%s WHERE category_id=%s", (group, cid))
    conn.commit()
    conn.close()

