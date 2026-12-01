"""Tarifas reales en la nube SIN subirlas a GitHub.

Los datos de `data/real` se empaquetan en un zip cifrado (etl.make_datapack).
Ese fichero cifrado se guarda donde se quiera (p. ej. Google Drive con enlace) y la
app lo descarga y lo descifra al arrancar con la clave guardada en los Secrets:
  DATA_URL = enlace al fichero cifrado
  DATA_KEY = clave (sin ella el fichero es ilegible)
Si los datos ya están en disco (portátil, Docker) no hace nada.
"""
from __future__ import annotations

import io
import re
import urllib.request
import zipfile
from pathlib import Path

from core import config


class DataPackError(RuntimeError):
    pass


def ensure(data_dir: Path) -> bool:
    """Descarga y descifra las tarifas si faltan. Devuelve True si las ha descargado."""
    if config.DATA_MODE != "real" or (data_dir / "products.csv").exists():
        return False
    url, key = config.DATA_URL, config.DATA_KEY
    if not url or not key:
        raise DataPackError("faltan DATA_URL y DATA_KEY en los Secrets (o la carpeta data/real).")
    extract(decrypt(download(url), key), data_dir)
    return True


def direct_url(url: str) -> str:
    """Convierte un enlace de compartir de Google Drive en descarga directa."""
    m = re.search(r"drive\.google\.com/(?:file/d/|open\?id=|uc\?.*id=)([\w-]+)", url)
    # confirm=t salta el aviso de "no se puede analizar en busca de virus" de los ficheros grandes
    return (f"https://drive.usercontent.google.com/download?id={m.group(1)}&export=download&confirm=t"
            if m else url)


def download(url: str) -> bytes:
    try:
        with urllib.request.urlopen(direct_url(url), timeout=60) as r:
            data = r.read()
    except Exception as exc:
        raise DataPackError(f"no se pudo descargar el fichero ({exc}). Revisa DATA_URL.") from exc
    if data[:15].lstrip().lower().startswith((b"<!doctype", b"<html")):
        raise DataPackError("el enlace devuelve una página web, no el fichero. "
                            "En Google Drive: Compartir → «Cualquier persona con el enlace».")
    return data


def decrypt(blob: bytes, key: str) -> bytes:
    from cryptography.fernet import Fernet, InvalidToken
    try:
        return Fernet(key.strip().encode()).decrypt(blob)
    except (InvalidToken, ValueError) as exc:
        raise DataPackError("la clave DATA_KEY no corresponde a este fichero.") from exc


def encrypt(raw: bytes) -> tuple[bytes, str]:
    from cryptography.fernet import Fernet
    key = Fernet.generate_key()
    return Fernet(key).encrypt(raw), key.decode()


def extract(raw_zip: bytes, data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    root = data_dir.resolve()
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as z:
        for name in z.namelist():
            target = (data_dir / name).resolve()
            if not target.is_relative_to(root):  # nada fuera de la carpeta de datos
                raise DataPackError(f"ruta no permitida en el paquete: {name}")
        z.extractall(data_dir)
