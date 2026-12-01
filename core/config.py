"""Configuración central: rutas, modo de datos (demo/real) y reglas de negocio.

Todo lo que cambia entre la versión real (privada) y la demo (pública) vive aquí,
así el resto del código es idéntico en los dos modos.
"""
from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path

try:  # .env es opcional: en producción las variables vienen del entorno
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass


def _load_streamlit_secrets() -> None:
    """En Streamlit Cloud las claves van en «Secrets» (ANTHROPIC_API_KEY, DATA_MODE…).
    Se copian a variables de entorno para leerlo todo igual en local, Docker y la nube.
    Una variable de entorno ya definida siempre manda."""
    try:
        import streamlit as st
        for k, v in st.secrets.items():
            if isinstance(v, (str, int, float)) and k not in os.environ:
                os.environ[k] = str(v)
    except Exception:  # sin secrets.toml o fuera de Streamlit: no pasa nada
        pass


_load_streamlit_secrets()

ROOT = Path(__file__).resolve().parent.parent

# ── Modo de datos ────────────────────────────────────────────────────────────
DATA_MODE = os.getenv("DATA_MODE", "demo").strip().lower()
if DATA_MODE not in {"demo", "real"}:
    raise ValueError(f"DATA_MODE debe ser 'demo' o 'real', no '{DATA_MODE}'")

DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data" / DATA_MODE))
DB_PATH = DATA_DIR / "catalog.db"          # catálogo (se regenera desde los CSV)
HISTORY_PATH = DATA_DIR / "history.db"     # numeración e historial de cotizaciones
IMAGES_DIR = DATA_DIR / "images"
OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", ROOT / "output"))

# ── Reglas de negocio (Especificación, sección 6) ─────────────────────────────
BASE_DISCOUNT = Decimal("40")              # −40 % fijo sobre PVP
# Aviso si el descuento efectivo supera el de −40 −32 = 1 − 0,60 × 0,68 = 59,2 %
WARN_EFFECTIVE_DISCOUNT = Decimal("1") - Decimal("0.60") * Decimal("0.68")
MAX_DISCOUNT_STEPS = 3                     # −40 −20 −10 como máximo
QUOTE_VALIDITY_DAYS = 30
INCOTERM = "EXW Valencia (Spain)"
CURRENCY = "EUR"

# ── Textos de la cabecera ─────────────────────────────────────────────────────
_DEFAULT_COMPANY = "Demo Bath Furniture S.L." if DATA_MODE == "demo" else ""
COMPANY_NAME = os.getenv("COMPANY_NAME") or _DEFAULT_COMPANY
COMPANY_FOOTER = os.getenv("COMPANY_FOOTER") or (
    "Fictitious demo company · all products, codes and prices are invented"
    if DATA_MODE == "demo" else ""
)

# ── IA ───────────────────────────────────────────────────────────────────────
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
APP_PASSWORD = os.getenv("APP_PASSWORD", "")

# Tarifas reales cifradas fuera de GitHub (ver core/datapack.py)
DATA_URL = os.getenv("DATA_URL", "").strip()
DATA_KEY = os.getenv("DATA_KEY", "").strip()
