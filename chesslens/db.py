"""
Database access for every part of ChessLens.

Where the data lives is decided by CHESSLENS_DB_PATH:
  - unset or a file path  -> local DuckDB file (development)
  - "md:<database>"       -> MotherDuck, hosted DuckDB (production, survives restarts)

MotherDuck reads its token from the MOTHERDUCK_TOKEN environment variable.
"""
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
LOCAL_DB = ROOT / "data" / "chesslens.duckdb"

_md_conn = None
_md_lock = threading.Lock()


def db_path() -> str:
    return os.getenv("CHESSLENS_DB_PATH") or str(LOCAL_DB)


def is_motherduck() -> bool:
    return db_path().startswith("md:")


def motherduck_database() -> str:
    name = db_path()[3:].split("?")[0]
    return name or "chesslens"


def _motherduck_connection():
    """One connection per process. Each caller gets its own cursor from it."""
    global _md_conn
    with _md_lock:
        if _md_conn is None:
            name = motherduck_database()
            bootstrap = duckdb.connect("md:")
            bootstrap.execute(f'CREATE DATABASE IF NOT EXISTS "{name}"')
            bootstrap.close()
            _md_conn = duckdb.connect(f"md:{name}")
        return _md_conn


@contextmanager
def connect(retries: int = 120):
    """Yield a DuckDB connection.

    A local file can only be opened by one process at a time, so while dbt is
    writing we wait and retry instead of failing the page.
    """
    if is_motherduck():
        cursor = _motherduck_connection().cursor()
        try:
            yield cursor
        finally:
            cursor.close()
        return

    path = db_path()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = None
    for attempt in range(retries):
        try:
            conn = duckdb.connect(path)
            break
        except duckdb.IOException:
            if attempt == retries - 1:
                raise
            time.sleep(0.5)
    try:
        yield conn
    finally:
        conn.close()


def query(sql: str, params=None) -> pd.DataFrame:
    with connect() as conn:
        return conn.execute(sql, params or []).fetchdf()


def execute(sql: str, params=None) -> None:
    with connect() as conn:
        conn.execute(sql, params or [])


def relation_exists(schema: str, name: str) -> bool:
    try:
        df = query(
            "SELECT 1 FROM information_schema.tables WHERE table_schema = ? AND table_name = ?",
            [schema, name],
        )
    except duckdb.Error:
        return False
    return not df.empty


def relation_type(schema: str, name: str):
    df = query(
        "SELECT table_type FROM information_schema.tables WHERE table_schema = ? AND table_name = ?",
        [schema, name],
    )
    return None if df.empty else df["table_type"].iloc[0]
