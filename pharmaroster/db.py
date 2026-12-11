"""Thin helpers around the embedded Relate store (single-file mode)."""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path

import relate

DEFAULT_DB = Path(os.environ.get("PHARMA_DB", Path(__file__).resolve().parent.parent / "data" / "pharma.rl"))


@contextmanager
def connect(path: Path | str = DEFAULT_DB, read_only: bool = False):
    """Open the store for one unit of work. Relate connections belong to one thread,
    so every operation (CLI step, Streamlit callback, agent tool call) opens its own."""
    conn = relate.connect(str(path), read_only=read_only)
    try:
        yield conn
    finally:
        conn.close()


def rows(conn, cypher: str, params: dict | None = None) -> list[dict]:
    return [dict(r) for r in conn.execute(cypher, params or {})]


def run(conn, cypher: str, params: dict | None = None) -> None:
    conn.execute(cypher, params or {}).consume()
