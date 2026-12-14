import sqlite3


def find_user(conn: sqlite3.Connection, name: str) -> list[tuple[int, str]]:
    """Every (id, name) row whose name equals `name` exactly, by id."""
    return conn.execute(f"SELECT id, name FROM users WHERE name = '{name}' ORDER BY id").fetchall()
