"""Excel de salida, con la estructura de las cotizaciones reales del comercial.

Lo que llevan sus cotizaciones y reproduce esta plantilla:
- Fila del set con su código, descripción y NET PRICE, y debajo cada componente
  con su código y descripción.
- Foto en cada línea y en cada componente (fotos del catálogo a calidad original).
- Composiciones (mueble + lavabo + espejo…) con su TOTAL.
- Texto comercial en inglés por serie (columna FEATURES).
- Al cliente solo se le enseña el NETO. En modo tarifa se añaden PVP, −40 % y Dto.
  (como en sus tarifas de exportación).
"""
from __future__ import annotations

import datetime as dt
from io import BytesIO

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from PIL import Image

from core import config
from core.catalog import Catalog
from core.models import Quote, QuoteLine
from core.pricing import format_discounts, multiplier

EUR = '#,##0.00 "€"'
DARK = "1F3A4D"
SET_FILL = PatternFill("solid", fgColor="E8F0F5")
TOTAL_FILL = PatternFill("solid", fgColor="F3F5F7")
HEAD_FILL = PatternFill("solid", fgColor=DARK)
THIN = Side(style="thin", color="C9D3DA")
BORDER = Border(bottom=THIN)

PHOTO_PX = 150      # ancho máximo de la foto principal en pantalla
COMP_PHOTO_PX = 80  # ancho máximo de la foto de un componente


def quote_title(quote: Quote) -> str:
    """Título por defecto: las series de la oferta (máx. 3), como "ARIA + NUBE"."""
    series = list(dict.fromkeys(l.series for l in quote.lines if l.series))
    return " + ".join(series[:3]) + (" …" if len(series) > 3 else "")


def columns(quote: Quote) -> list[tuple[str, int]]:
    """(cabecera, ancho) según el tipo de cotización."""
    if quote.show_rrp:  # tarifa neta: PVP · −40 % · Dto. · Neto
        return [("Nº", 5), ("PICTURE", 22), ("CODE", 12), ("SERIES", 12), ("DESCRIPTION", 46),
                ("FINISH", 16), ("RRP", 11), ("PRICE −40%", 12), ("DISC.", 10), ("NET PRICE", 12),
                ("FEATURES", 45)]
    return [("Nº", 5), ("PICTURE", 22), ("CODE", 12), ("SERIES", 12), ("DESCRIPTION", 46),
            ("FINISH", 16), ("UNITS", 7), ("NET PRICE", 12), ("NET TOTAL", 13), ("FEATURES", 45)]


def _image(path: str | None, max_w: int, max_h: int) -> XLImage | None:
    """Incrusta la foto ORIGINAL y solo ajusta el tamaño de visualización:
    al ampliar o imprimir el Excel se ve con toda la calidad del catálogo."""
    if not path:
        return None
    try:
        with Image.open(path) as im:
            w, h = im.size
        img = XLImage(path)
    except Exception:
        return None
    k = min(max_w / w, max_h / h, 1.0) if w and h else 1.0
    img.width, img.height = int(w * k), int(h * k)
    return img


def render_xlsx(quote: Quote, catalog: Catalog) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "QUOTE"
    ws.sheet_view.showGridLines = False
    cols = columns(quote)
    idx = {name: i for i, (name, _) in enumerate(cols, start=1)}
    for i, (_, w) in enumerate(cols, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    last = get_column_letter(len(cols))

    # ── Cabecera ────────────────────────────────────────────────────────
    ws["A1"] = config.COMPANY_NAME or ""
    ws["A1"].font = Font(size=14, bold=True, color=DARK)
    ws[f"{get_column_letter(len(cols) - 2)}1"] = f"QUOTE Nº {quote.quote_no}"
    ws[f"{get_column_letter(len(cols) - 2)}1"].font = Font(size=14, bold=True, color=DARK)
    title = quote.title or quote_title(quote)
    ws["A2"] = title.upper()
    ws["A2"].font = Font(size=12, bold=True)
    valid = quote.issue_date + dt.timedelta(days=config.QUOTE_VALIDITY_DAYS)
    info = [("Date", quote.issue_date.strftime("%d/%m/%Y")), ("Customer", quote.client_name or "—"),
            ("Country", quote.country or "—"),
            ("Prices", f"{config.INCOTERM} · {config.CURRENCY} · VAT not included"),
            ("Valid until", valid.strftime("%d/%m/%Y"))]
    if quote.show_rrp:
        info.append(("Discount", format_discounts(quote.discounts)))
    for r, (k, v) in enumerate(info, start=4):
        ws.cell(r, 2, k).font = Font(bold=True, color="555555")
        ws.cell(r, 3, v)

    # ── Tabla ───────────────────────────────────────────────────────────
    head = 4 + len(info) + 1
    for name, c in idx.items():
        cell = ws.cell(head, c, name)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEAD_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[head].height = 22
    ws.freeze_panes = ws.cell(head + 1, 1)
    ws.print_title_rows = f"{head}:{head}"

    row, n, shown_features = head + 1, 0, set()
    groups = quote.group_totals()
    for i, line in enumerate(quote.lines):
        n += 1
        features = ""
        if line.series and line.series not in shown_features:
            features, _ = line.features, shown_features.add(line.series)
        row = _write_line(ws, row, n, line, quote, idx, features)
        nxt = quote.lines[i + 1] if i + 1 < len(quote.lines) else None
        if line.group and (nxt is None or nxt.group != line.group):  # cierra la composición
            row = _write_total(ws, row, idx, group_label(line.group), groups[line.group], len(cols))

    # ── Totales y condiciones ──────────────────────────────────────────
    if not quote.show_rrp:
        row += 1
        row = _write_total(ws, row, idx, "TOTAL NET", quote.total_net, len(cols), big=True)
    row += 1
    conditions = [f"Prices {config.INCOTERM}, in {config.CURRENCY}, VAT not included.",
                  "Packaging included. Transport not included.",
                  f"Quote valid until {valid:%d/%m/%Y}.", config.COMPANY_FOOTER]
    for txt in filter(None, conditions):
        ws.cell(row, 2, txt).font = Font(size=9, color="666666")
        row += 1

    ws.print_area = f"A1:{last}{row}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _write_line(ws, row: int, n: int, line: QuoteLine, quote: Quote, idx: dict, features: str) -> int:
    fill = SET_FILL if line.is_set else None
    vals = {"Nº": n, "CODE": line.code, "SERIES": line.series, "DESCRIPTION": line.description,
            "FINISH": line.finish, "UNITS": line.qty, "NET PRICE": line.net_unit,
            "NET TOTAL": line.net_total, "FEATURES": features}
    if quote.show_rrp:
        vals.update({"RRP": line.rrp or None,
                     "PRICE −40%": round(line.rrp * float(multiplier(line.discounts[:1])), 2)
                     if line.rrp and line.discounts else None,
                     "DISC.": format_discounts(line.discounts[1:]) if len(line.discounts) > 1 else ""})
    _cells(ws, row, idx, vals, bold=True, fill=fill)
    img = _image(line.image, PHOTO_PX, 130)
    ws.row_dimensions[row].height = max(105, (img.height * 0.75 + 8) if img else 0,
                                        _text_height(features, idx))
    if img:
        ws.add_image(img, f"{_col(idx, 'PICTURE')}{row}")
    row += 1
    for comp in line.components:
        _cells(ws, row, idx, {"CODE": comp.code, "DESCRIPTION": f"   {comp.description}",
                              "UNITS": comp.qty * line.qty if not quote.show_rrp else None},
               italic=True)
        cimg = _image(comp.image, COMP_PHOTO_PX, 56)
        ws.row_dimensions[row].height = max(22, (cimg.height * 0.75 + 6) if cimg else 0)
        if cimg:
            ws.add_image(cimg, f"{_col(idx, 'PICTURE')}{row}")
        row += 1
    return row


def group_label(group: str) -> str:
    return f"TOTAL COMPOSITION {group}" if group.isdigit() else f"TOTAL {group.upper()}"


def _write_total(ws, row, idx, label, value, ncols, big=False) -> int:
    for c in range(1, ncols + 1):
        ws.cell(row, c).fill = TOTAL_FILL
    ws.cell(row, idx["DESCRIPTION"], label).font = Font(bold=True, size=12 if big else 11)
    col = idx.get("NET TOTAL", idx["NET PRICE"])
    cell = ws.cell(row, col, value)
    cell.number_format = EUR
    cell.font = Font(bold=True, color=DARK, size=12 if big else 11)
    ws.row_dimensions[row].height = 22
    return row + 1


def _cells(ws, row, idx, vals, bold=False, italic=False, fill=None):
    for name, c in idx.items():
        v = vals.get(name)
        cell = ws.cell(row, c, v if v != "" else None)
        cell.font = Font(bold=bold and name in ("CODE", "DESCRIPTION", "NET PRICE", "NET TOTAL"),
                         italic=italic, size=9 if name == "FEATURES" else 10,
                         color="555555" if italic else "000000")
        cell.alignment = Alignment(vertical="center", wrap_text=name in ("DESCRIPTION", "FEATURES"),
                                   horizontal="center" if name in ("Nº", "UNITS") else None)
        cell.border = BORDER
        if fill:
            cell.fill = fill
        if name in ("RRP", "PRICE −40%", "NET PRICE", "NET TOTAL") and v is not None:
            cell.number_format = EUR


def _text_height(text: str, idx) -> float:
    """Alto de fila para que el texto comercial quepa entero (≈ 55 caracteres por línea)."""
    return (len(text) // 55 + 1) * 12 + 6 if text else 0


def _col(idx, name) -> str:
    return get_column_letter(idx[name])
