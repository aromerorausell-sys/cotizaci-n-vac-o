"""Utilidades para leer los Excel generados en los tests."""
from io import BytesIO

from openpyxl import load_workbook


def sheet(xlsx: bytes):
    return load_workbook(BytesIO(xlsx)).active


def values(ws) -> list:
    return [c.value for row in ws.iter_rows() for c in row if c.value is not None]


def header(ws) -> list[str]:
    for row in ws.iter_rows(values_only=True):
        if "CODE" in row:
            return [v for v in row if v]
    raise AssertionError("No hay cabecera de tabla")
