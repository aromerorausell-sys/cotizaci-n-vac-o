"""Catálogo en SQLite: un único fichero, de solo lectura en el uso diario.

Las dos fuentes (demo sintética y tarifas reales) se normalizan primero a los
mismos CSV (products, sets, set_items, finishes, series) y de ahí se construye
la base de datos. Así el resto del código no sabe de dónde vienen los datos.
"""
from __future__ import annotations

import csv
import sqlite3
from functools import cached_property
from pathlib import Path

from core import config

SCHEMA = """
CREATE TABLE finishes (
    finish_code TEXT PRIMARY KEY,
    name_en     TEXT NOT NULL,
    name_es     TEXT DEFAULT '',
    hex         TEXT DEFAULT ''
);
CREATE TABLE series (
    series      TEXT PRIMARY KEY,
    features_en TEXT DEFAULT ''
);
CREATE TABLE products (
    code        TEXT NOT NULL,
    catalog     TEXT NOT NULL,            -- general | folleto
    series      TEXT NOT NULL,
    family      TEXT NOT NULL,            -- mueble | lavabo | espejo | luminaria | otro
    size_cm     INTEGER,
    finish_code TEXT DEFAULT '',
    desc_es     TEXT DEFAULT '',
    desc_en     TEXT NOT NULL,
    rrp         REAL NOT NULL,
    ean         TEXT DEFAULT '',
    image       TEXT DEFAULT '',
    PRIMARY KEY (code, catalog)
);
CREATE TABLE sets (
    set_code    TEXT PRIMARY KEY,
    set_type    TEXT NOT NULL,            -- MLV+LAV | BASIC | COMPLETO | PREMIUM …
    series      TEXT NOT NULL,
    size_cm     INTEGER,
    finish_code TEXT DEFAULT '',
    desc_es     TEXT DEFAULT '',
    desc_en     TEXT NOT NULL,
    rrp         REAL NOT NULL,
    image       TEXT DEFAULT ''
);
CREATE TABLE set_items (
    set_code     TEXT NOT NULL,
    product_code TEXT NOT NULL,
    qty          INTEGER NOT NULL DEFAULT 1,
    description  TEXT DEFAULT ''
);
CREATE INDEX ix_products_series ON products(series);
CREATE INDEX ix_sets_series ON sets(series);
CREATE INDEX ix_items_set ON set_items(set_code);
"""

TABLES = ["finishes", "series", "products", "sets", "set_items"]


class CatalogError(RuntimeError):
    pass


def build_db(data_dir: Path, db_path: Path | None = None) -> Path:
    """(Re)construye catalog.db desde los CSV de data_dir. Valida lo básico."""
    db_path = db_path or data_dir / "catalog.db"
    tmp = db_path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA)
    for table in TABLES:
        path = data_dir / f"{table}.csv"
        if not path.exists():
            con.close()
            tmp.unlink(missing_ok=True)
            raise CatalogError(f"Falta {path}. Ejecuta el ETL o el generador de la demo.")
        with path.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        if not rows:
            continue
        cols = list(rows[0].keys())
        # INSERT OR IGNORE: un código duplicado en la tarifa no rompe la carga
        con.executemany(
            f"INSERT OR IGNORE INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
            [[None if (c == "size_cm" and r[c] == "") else r[c] for c in cols] for r in rows],
        )
    con.commit()
    _validate(con)
    con.close()
    tmp.replace(db_path)  # reemplazo atómico: nunca queda una BD a medias
    return db_path


def _validate(con: sqlite3.Connection) -> None:
    bad = con.execute("SELECT COUNT(*) FROM products WHERE rrp IS NULL OR rrp <= 0").fetchone()[0]
    if bad:
        raise CatalogError(f"{bad} productos sin PVP válido")
    bad = con.execute("SELECT COUNT(*) FROM sets WHERE rrp IS NULL OR rrp <= 0").fetchone()[0]
    if bad:
        raise CatalogError(f"{bad} sets sin PVP válido")


def ensure_db(data_dir: Path = config.DATA_DIR) -> Path:
    """Devuelve catalog.db, regenerándola si algún CSV es más nuevo."""
    db = data_dir / "catalog.db"
    csvs = [data_dir / f"{t}.csv" for t in TABLES]
    if not db.exists() or any(c.exists() and c.stat().st_mtime > db.stat().st_mtime for c in csvs):
        build_db(data_dir, db)
    return db


class Catalog:
    """Acceso de solo lectura al catálogo."""

    def __init__(self, data_dir: Path = config.DATA_DIR):
        self.data_dir = Path(data_dir)
        self.db_path = ensure_db(self.data_dir)
        self.con = sqlite3.connect(self.db_path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row

    def q(self, sql: str, *args) -> list[sqlite3.Row]:
        return self.con.execute(sql, args).fetchall()

    # ── listas que se pasan a la IA (solo nombres, nunca precios) ──────────
    @cached_property
    def series_names(self) -> list[str]:
        rows = self.q("SELECT series FROM series UNION SELECT series FROM sets UNION SELECT series FROM products ORDER BY 1")
        return [r[0] for r in rows]

    @cached_property
    def finishes(self) -> dict[str, sqlite3.Row]:
        return {r["finish_code"]: r for r in self.q("SELECT * FROM finishes")}

    @cached_property
    def set_types(self) -> list[str]:
        return [r[0] for r in self.q("SELECT DISTINCT set_type FROM sets ORDER BY 1")]

    def finish_name(self, code: str) -> str:
        if (code or "").strip("0") == "":  # "000" = sin acabado
            return ""
        f = self.finishes.get(code or "")
        return f["name_en"] if f else (code or "")

    def series_features(self, series: str) -> str:
        r = self.q("SELECT features_en FROM series WHERE series = ?", series)
        return r[0][0] if r and r[0][0] else ""

    # ── búsquedas ──────────────────────────────────────────────────────────
    def get_set(self, code: str):
        r = self.q("SELECT * FROM sets WHERE set_code = ?", code)
        return r[0] if r else None

    def get_product(self, code: str, prefer_catalog: str = "general"):
        rows = self.q(
            "SELECT * FROM products WHERE code = ? ORDER BY catalog = ? DESC", code, prefer_catalog
        )
        return rows[0] if rows else None

    def set_items(self, set_code: str) -> list[sqlite3.Row]:
        return self.q("SELECT * FROM set_items WHERE set_code = ?", set_code)

    def image_path(self, rel: str | None) -> str | None:
        """Ruta absoluta de la imagen si existe en disco."""
        if not rel:
            return None
        p = self.data_dir / rel
        return str(p) if p.exists() else None

    def stats(self) -> dict[str, int]:
        return {t: self.q(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("products", "sets", "series")}
