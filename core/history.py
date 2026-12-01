"""Numeración automática e historial de cotizaciones (SQLite, en la carpeta de datos).

Nombre de fichero: "Quote NN Cliente Serie DDMM" (como hace hoy el comercial).
El historial sirve además para medir el uso real (métrica de la Fase 8).
"""
from __future__ import annotations

import datetime as dt
import re
import sqlite3
from pathlib import Path

from core import config
from core.models import Quote

SCHEMA = """CREATE TABLE IF NOT EXISTS quotes (
    quote_no   INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    client     TEXT, series TEXT, mode TEXT,
    lines      INTEGER, total_net REAL,
    seconds    REAL            -- segundos desde que se pegó el email hasta generar
)"""


def _con(path: Path | None) -> sqlite3.Connection:
    path = path or config.HISTORY_PATH  # se lee en cada llamada (tests y cambio de modo)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute(SCHEMA)
    return con


def next_quote_no(path: Path | None = None) -> int:
    with _con(path) as con:
        return (con.execute("SELECT MAX(quote_no) FROM quotes").fetchone()[0] or 0) + 1


def save(quote: Quote, seconds: float | None = None, path: Path | None = None) -> None:
    with _con(path) as con:
        con.execute(
            "INSERT OR REPLACE INTO quotes VALUES (?,?,?,?,?,?,?,?)",
            (int(quote.quote_no), dt.datetime.now().isoformat(timespec="seconds"), quote.client_name,
             main_series(quote), quote.mode, len(quote.lines), quote.total_net, seconds))


def recent(limit: int = 20, path: Path | None = None) -> list[tuple]:
    with _con(path) as con:
        return con.execute(
            "SELECT quote_no, created_at, client, series, lines, total_net, seconds "
            "FROM quotes ORDER BY quote_no DESC LIMIT ?", (limit,)).fetchall()


def main_series(quote: Quote) -> str:
    series = list(dict.fromkeys(l.series for l in quote.lines))
    return "-".join(series[:2]) + ("…" if len(series) > 2 else "")


def filename(quote: Quote) -> str:
    """Quote 51 Bagno Uno ARIA 0112E (sin caracteres no válidos en Windows)."""
    raw = f"Quote {quote.quote_no} {quote.client_name} {main_series(quote)} {quote.issue_date:%d%m}E"
    return re.sub(r'[\\/:*?"<>|]+', "", re.sub(r"\s+", " ", raw)).strip()
