import os
from contextlib import contextmanager
from dotenv import load_dotenv

load_dotenv()

DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "rla_shop")

_DRIVER = "mysql-connector"
_IMPORT_ERROR = None

# Try mysql-connector first (your existing code style)
try:
    import mysql.connector  # type: ignore
except Exception as exc:
    _IMPORT_ERROR = exc
    _DRIVER = "pymysql-fallback"
    import pymysql  # type: ignore
    from pymysql.cursors import DictCursor  # type: ignore


class _ConnectionWrapper:
    """
    Compatibility wrapper so routes using:
      conn.cursor(dictionary=True)
    still work when fallback driver (PyMySQL) is used.
    """

    def __init__(self, raw_conn):
        self._raw = raw_conn

    def cursor(self, dictionary=False):
        if _DRIVER == "mysql-connector":
            return self._raw.cursor(dictionary=dictionary)
        # PyMySQL fallback
        if dictionary:
            return self._raw.cursor(DictCursor)
        return self._raw.cursor()

    def __getattr__(self, name):
        return getattr(self._raw, name)


def active_driver():
    return _DRIVER, str(_IMPORT_ERROR) if _IMPORT_ERROR else ""


def get_db_connection():
    if _DRIVER == "mysql-connector":
        raw = mysql.connector.connect(
            host=DB_HOST,
            port=DB_PORT,
            user=DB_USER,
            password=DB_PASSWORD,
            database=DB_NAME,
            autocommit=False,
        )
        return _ConnectionWrapper(raw)

    raw = pymysql.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
        charset="utf8mb4",
        autocommit=False,
    )
    return _ConnectionWrapper(raw)


# Alias for older route code compatibility
get_connection = get_db_connection


@contextmanager
def db_cursor(dictionary=True):
    conn = get_db_connection()
    cur = conn.cursor(dictionary=dictionary)
    try:
        yield conn, cur
    finally:
        cur.close()
        conn.close()


def fetch_all(sql, params=()):
    with db_cursor(dictionary=True) as (_, cur):
        cur.execute(sql, params)
        return cur.fetchall()


def fetch_one(sql, params=()):
    with db_cursor(dictionary=True) as (_, cur):
        cur.execute(sql, params)
        return cur.fetchone()


def execute(sql, params=()):
    with db_cursor(dictionary=False) as (conn, cur):
        cur.execute(sql, params)
        conn.commit()
        return cur.rowcount
