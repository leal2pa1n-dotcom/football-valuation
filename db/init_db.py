"""
Initialize the database from schema.sql (raw SQL) — for first-time setup.

Usage:  python -m db.init_db
"""

import os

import psycopg
from psycopg import sql

import config


def init_from_sql():
    schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
    with open(schema_path, "r", encoding="utf-8") as f:
        ddl = f.read()

    conn = psycopg.connect(
        host=config.DB_HOST, port=config.DB_PORT,
        dbname=config.DB_NAME, user=config.DB_USER, password=config.DB_PASSWORD,
    )
    try:
        with conn.cursor() as cur:
            cur.execute(ddl)
        conn.commit()
        print(f"Database '{config.DB_NAME}' initialized from schema.sql")
    finally:
        conn.close()


if __name__ == "__main__":
    init_from_sql()
