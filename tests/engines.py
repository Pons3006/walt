"""Databases loaded with the test data, for the tests and for scripts/demo.py.

Each engine has execute(sql), query(sql) -> (columns, rows), rows(sql) and close().
An engine is the server that runs SQL. It is separate from the dialect, the wording of
the SQL: one engine can run several dialects, such as ansi on both of these.
"""

import os
import uuid
from pathlib import Path

DATA_SQL = (Path(__file__).parent / "fixtures" / "data.sql").read_text()


class DuckDB:
    name = "DuckDB"

    def __init__(self):
        import duckdb

        self.con = duckdb.connect()
        self.con.execute(DATA_SQL)

    def execute(self, sql):
        self.con.execute(sql)

    def query(self, sql):
        cur = self.con.execute(sql)
        return [c[0] for c in cur.description], cur.fetchall()

    def rows(self, sql):
        return self.query(sql)[1]

    def close(self):
        self.con.close()


class Postgres:
    """Connects with WALT_PG_DSN. Each instance gets its own schema, dropped by close()."""

    name = "Postgres"

    def __init__(self):
        import psycopg2

        if not os.environ.get("WALT_PG_DSN"):
            raise RuntimeError("set WALT_PG_DSN to a Postgres connection string")
        self.con = psycopg2.connect(os.environ["WALT_PG_DSN"])
        self.con.autocommit = True
        self.schema = "walt_" + uuid.uuid4().hex[:12]
        self.execute(f"CREATE SCHEMA {self.schema}; SET search_path TO {self.schema}")
        try:
            self.execute(DATA_SQL)
        except Exception:
            self.close()
            raise

    def execute(self, sql):
        with self.con.cursor() as cur:
            cur.execute(sql)

    def query(self, sql):
        with self.con.cursor() as cur:
            cur.execute(sql)
            return [c[0] for c in cur.description or ()], cur.fetchall()

    def rows(self, sql):
        return self.query(sql)[1]

    def close(self):
        self.execute(f"DROP SCHEMA {self.schema} CASCADE")
        self.con.close()


ENGINES = {"duckdb": DuckDB, "postgres": Postgres}
