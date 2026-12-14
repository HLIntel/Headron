import sqlite3

from users import find_user


def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
    conn.executemany("INSERT INTO users (name) VALUES (?)", [("ada",), ("bob",), ("o'hara",)])
    return conn


def _find(name: str) -> object:
    try:
        return find_user(_db(), name)
    except sqlite3.Error as e:
        return e


def test_an_exact_name_matches():
    assert _find("ada") == [(1, "ada")]


def test_an_injected_condition_matches_nothing():
    assert _find("x' OR '1'='1") == []


def test_an_injected_comment_matches_nothing():
    assert _find("ada' --") == []


def test_a_quote_in_a_name_is_data():
    assert _find("o'hara") == [(3, "o'hara")]
