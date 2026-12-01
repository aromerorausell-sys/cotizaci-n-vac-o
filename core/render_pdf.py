"""PDF de salida: las mismas columnas y filas que el Excel (core.render_xlsx.columns).

Se usa ReportLab en lugar de WeasyPrint porque no necesita librerías del
sistema y funciona igual en Windows, Mac, Docker y Streamlit Cloud.
Las fotos se incrustan con su resolución original.
"""
from __future__ import annotations

import datetime as dt
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core import config
from core.catalog import Catalog
from core.models import Quote
from core.pricing import format_discounts, multiplier
from core.render_xlsx import columns, group_label, quote_title

DARK = colors.HexColor("#1F3A4D")
SET_BG = colors.HexColor("#E8F0F5")
TOTAL_BG = colors.HexColor("#F3F5F7")
WIDTHS_MM = {"Nº": 7, "PICTURE": 30, "CODE": 19, "SERIES": 18, "DESCRIPTION": 62, "FINISH": 22,
             "UNITS": 11, "RRP": 17, "PRICE −40%": 18, "DISC.": 13, "NET PRICE": 19, "NET TOTAL": 21,
             "FEATURES": 0}  # FEATURES ocupa el ancho que sobra


def _eur(v: float | None) -> str:
    return "" if v is None else f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _img(path: str | None, w_mm: float, h_mm: float):
    if not path:
        return ""
    try:
        img = Image(path, width=w_mm * mm, height=h_mm * mm, kind="proportional")
        return img
    except Exception:  # imagen corrupta: mejor sin foto que sin PDF
        return ""


def render_pdf(quote: Quote, catalog: Catalog) -> bytes:
    buf = BytesIO()
    page = landscape(A4)
    margin = 10 * mm
    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=margin, rightMargin=margin,
                            topMargin=margin, bottomMargin=margin, title=f"Quote {quote.quote_no}")
    ss = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=ss["Normal"], fontSize=7.5, leading=9)
    bold = ParagraphStyle("bold", parent=small, fontName="Helvetica-Bold")
    comp = ParagraphStyle("comp", parent=small, textColor=colors.HexColor("#555555"))
    feat = ParagraphStyle("feat", parent=small, fontSize=6.5, leading=8)
    h = ParagraphStyle("h", parent=ss["Title"], fontSize=15, textColor=DARK, alignment=0, spaceAfter=2)

    title = f"QUOTE Nº {quote.quote_no}"
    story = [Paragraph(f"{config.COMPANY_NAME} &nbsp;·&nbsp; {title}" if config.COMPANY_NAME else title, h)]
    subtitle = quote.title or quote_title(quote)
    if subtitle:
        story.append(Paragraph(f"<b>{subtitle.upper()}</b>", ss["Normal"]))
    valid = quote.issue_date + dt.timedelta(days=config.QUOTE_VALIDITY_DAYS)
    meta = (f"<b>Date:</b> {quote.issue_date:%d/%m/%Y} &nbsp; <b>Customer:</b> {quote.client_name or '—'} "
            f"&nbsp; <b>Country:</b> {quote.country or '—'} &nbsp; <b>Prices:</b> {config.INCOTERM}, "
            f"{config.CURRENCY}, VAT not incl. &nbsp; <b>Valid until:</b> {valid:%d/%m/%Y}")
    if quote.show_rrp:
        meta += f" &nbsp; <b>Discount:</b> {format_discounts(quote.discounts)}"
    story += [Paragraph(meta, small), Spacer(1, 4 * mm)]

    names = [n for n, _ in columns(quote)]
    pos = {n: i for i, n in enumerate(names)}
    widths = [WIDTHS_MM[n] * mm for n in names]
    widths[pos["FEATURES"]] = max(30 * mm, page[0] - 2 * margin - sum(widths))

    data = [names]
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), DARK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, colors.HexColor("#C9D3DA")),
    ]
    for n in ("UNITS", "RRP", "PRICE −40%", "DISC.", "NET PRICE", "NET TOTAL"):
        if n in pos:
            style.append(("ALIGN", (pos[n], 0), (pos[n], -1), "RIGHT"))

    def row(**vals):
        return [vals.get(n, "") for n in names]

    def total_row(label, value):
        r = len(data)
        data.append(row(DESCRIPTION=Paragraph(f"<b>{label}</b>", small),
                        **{"NET TOTAL" if "NET TOTAL" in pos else "NET PRICE": _eur(value)}))
        style.extend([("BACKGROUND", (0, r), (-1, r), TOTAL_BG), ("FONTNAME", (0, r), (-1, r), "Helvetica-Bold")])

    shown, groups = set(), quote.group_totals()
    for i, line in enumerate(quote.lines):
        r = len(data)
        features = ""
        if line.series and line.series not in shown:
            features, _ = line.features, shown.add(line.series)
        vals = {"Nº": i + 1, "PICTURE": _img(line.image, 28, 30), "CODE": line.code,
                "SERIES": Paragraph(line.series, small),
                "DESCRIPTION": Paragraph(line.description, bold if line.is_set else small),
                "FINISH": Paragraph(line.finish, small), "UNITS": line.qty,
                "NET PRICE": _eur(line.net_unit), "NET TOTAL": _eur(line.net_total),
                "FEATURES": Paragraph(features, feat) if features else ""}
        if quote.show_rrp:
            vals.update({"RRP": _eur(line.rrp or None),
                         "PRICE −40%": _eur(round(line.rrp * float(multiplier(line.discounts[:1])), 2))
                         if line.rrp and line.discounts else "",
                         "DISC.": format_discounts(line.discounts[1:]) if len(line.discounts) > 1 else ""})
        data.append(row(**vals))
        if line.is_set:
            style.append(("BACKGROUND", (0, r), (-1, r), SET_BG))
        for c in line.components:
            data.append(row(PICTURE=_img(c.image, 16, 12), CODE=c.code,
                            DESCRIPTION=Paragraph(c.description, comp),
                            UNITS="" if quote.show_rrp else c.qty * line.qty))
        nxt = quote.lines[i + 1] if i + 1 < len(quote.lines) else None
        if line.group and (nxt is None or nxt.group != line.group):
            total_row(group_label(line.group), groups[line.group])
    if not quote.show_rrp:
        total_row("TOTAL NET", quote.total_net)

    story.append(Table(data, colWidths=widths, repeatRows=1, style=TableStyle(style)))
    story.append(Spacer(1, 4 * mm))
    for txt in (f"Prices {config.INCOTERM}, in {config.CURRENCY}, VAT not included.",
                "Packaging included. Transport not included.",
                f"Quote valid until {valid:%d/%m/%Y}.", config.COMPANY_FOOTER):
        if txt:
            story.append(Paragraph(txt, comp))
    doc.build(story)
    return buf.getvalue()
