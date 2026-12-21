import sqlite3
from pathlib import Path


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    return con


def fts_query(q: str) -> str:
    """Transforma texto livre numa consulta FTS5 segura (prefixo em cada palavra)."""
    toks = ["".join(c for c in t if c.isalnum()) for t in q.split()]
    return " ".join(f'"{t}"*' for t in toks if t)
