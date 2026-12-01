"""Cotizador IA · app Streamlit.

Flujo en 3 pasos, pensado para que no haga falta formación:
  1. Pega el email del cliente.
  2. Revisa lo que ha entendido (y elige si hay dudas).
  3. Descarga el Excel y el PDF.

Arranque:  streamlit run app.py
"""
from __future__ import annotations

import base64
import hmac
import re
import time
from io import BytesIO

import pandas as pd
import streamlit as st
from PIL import Image

from core import config, datapack, history
from core.catalog import Catalog, CatalogError
from core.engine import QuoteEngine
from core.extractor import extract
from core.models import QuoteRequest, RequestedLine
from core.pricing import DiscountError, format_discounts
from core.render_pdf import render_pdf
from core.render_xlsx import render_xlsx

st.set_page_config(page_title="Cotizador IA", page_icon="🛁", layout="wide")

EXAMPLE = """Hello,
could you send me your best price for:
- Set completo Aria 60 and 80 in light oak
- 2x Nube vanity 100 matt white with Vela washbasin 100
- Aura mirror 80
Usual discount -40 -24.
Customer: Bagno Uno
Country: Italy"""

ITEM_TYPES = ["set", "mueble", "lavabo", "espejo", "luminaria", "otro"]
COLS = ["code", "series", "item_type", "set_type", "size_cm", "finish", "details", "qty", "group",
        "line_discounts", "net_price", "description"]


# ── Acceso ───────────────────────────────────────────────────────────────────
def check_password() -> bool:
    if not config.APP_PASSWORD or st.session_state.get("auth"):
        return True
    pwd = st.text_input("Contraseña", type="password")
    if pwd and hmac.compare_digest(pwd, config.APP_PASSWORD):
        st.session_state.auth = True
        st.rerun()
    elif pwd:
        st.error("Contraseña incorrecta")
    return False


@st.cache_resource
def load_engine() -> QuoteEngine:
    return QuoteEngine(Catalog(config.DATA_DIR))


# ── Utilidades de la tabla editable ──────────────────────────────────────────
def lines_to_df(lines: list[RequestedLine]) -> pd.DataFrame:
    rows = [l.model_dump() for l in lines] or [RequestedLine().model_dump()]
    for r in rows:  # [40, 30] → "40 30" para editarlo como texto
        r["line_discounts"] = " ".join(f"{d:g}" for d in r["line_discounts"]) if r["line_discounts"] else ""
    df = pd.DataFrame(rows)[COLS]
    text_cols = ["code", "series", "item_type", "set_type", "finish", "details", "group",
                 "line_discounts", "description"]
    df[text_cols] = df[text_cols].fillna("")  # celdas vacías en vez de "None"
    return df.astype({"size_cm": "Int64", "qty": "Int64", "net_price": "Float64"})


def df_to_lines(df: pd.DataFrame) -> list[RequestedLine]:
    out = []
    for rec in df.to_dict("records"):
        clean = {k: (None if pd.isna(v) or v == "" else v) for k, v in rec.items()}
        if not clean.get("code") and not clean.get("series") and not clean.get("description"):
            continue  # fila vacía
        clean["item_type"] = clean.get("item_type") or "set"
        clean["qty"] = int(clean.get("qty") or 1)
        clean["size_cm"] = int(clean["size_cm"]) if clean.get("size_cm") else None
        clean["line_discounts"] = parse_discounts(clean["line_discounts"]) if clean.get("line_discounts") else None
        clean["net_price"] = float(clean["net_price"]) if clean.get("net_price") is not None else None
        clean["group"] = str(clean["group"]) if clean.get("group") else None
        out.append(RequestedLine(**clean))
    return out


@st.cache_data(show_spinner=False)
def thumb_uri(path: str | None) -> str | None:
    """Miniatura como data URI para mostrar la foto dentro de la tabla."""
    if not path:
        return None
    try:
        img = Image.open(path).convert("RGB")
    except OSError:
        return None
    img.thumbnail((96, 96))
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def parse_discounts(text: str) -> list[float]:
    return [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", text)]


# ── Interfaz ─────────────────────────────────────────────────────────────────
def sidebar(engine: QuoteEngine) -> None:
    with st.sidebar:
        st.markdown("### 🛁 Cotizador IA")
        if config.DATA_MODE == "demo":
            st.info("Modo **DEMO**: catálogo inventado (series, códigos y precios ficticios).")
        else:
            st.success("Modo **REAL**: tarifas vigentes.")
        s = engine.cat.stats()
        st.caption(f"{s['products']} productos · {s['sets']} sets · {s['series']} series")
        st.caption("🤖 IA: Claude" if config.ANTHROPIC_API_KEY else
                   "🤖 IA: sin clave → parser de reglas")
        rows = history.recent(10)
        if rows:
            st.markdown("**Últimas cotizaciones**")
            st.dataframe(pd.DataFrame(rows, columns=["Nº", "Fecha", "Cliente", "Serie", "Líneas",
                                                     "Neto €", "Seg."]).drop(columns=["Fecha"]),
                         hide_index=True, width="stretch")
        if st.button("Empezar una nueva", width="stretch"):
            for k in ("req", "files", "t0", "email"):
                st.session_state.pop(k, None)
            st.rerun()


def step1(engine: QuoteEngine) -> None:
    st.subheader("1 · Pega el email del cliente")
    if config.DATA_MODE == "demo" and st.button("Cargar un email de ejemplo"):
        st.session_state.email = EXAMPLE
    text = st.text_area("Email o petición (español o inglés)", key="email", height=180,
                        placeholder="p. ej. Set completo Aria 60 y 80 roble claro, -40 -24")
    if st.button("Interpretar", type="primary", disabled=not text.strip()):
        with st.spinner("Leyendo la petición…"):
            req, used = extract(text, engine.cat)
        st.session_state.update(req=req, used=used, ver=st.session_state.get("ver", 0) + 1, files=None,
                                t0=st.session_state.get("t0") or time.time())


def step2(engine: QuoteEngine):
    req: QuoteRequest = st.session_state.req
    st.subheader("2 · Revisa lo que he entendido")
    st.caption(f"Interpretado con: **{st.session_state.get('used', '—')}**. "
               "Corrige cualquier celda; el precio se recalcula solo.")
    if req.clarification_question:
        st.info(f"❓ {req.clarification_question}")

    c1, c2, c3, c4 = st.columns([2, 2, 2, 1.5])
    client = c1.text_input("Cliente", req.client_name or "")
    country = c2.text_input("País", req.country or "")
    disc_txt = c3.text_input("Descuentos en cascada (%)", " ".join(f"{d:g}" for d in req.discounts),
                             help="Ej.: 40 24  ·  40 20 10")
    mode = c4.selectbox("Tipo", ["folleto", "catalogo", "tarifa"],
                        index=["folleto", "catalogo", "tarifa"].index(req.mode))

    title = st.text_input("Título de la oferta (opcional)", req.title or "",
                          placeholder="p. ej. PROMO ARIA + WORKTOP · si se deja vacío, salen las series")
    edited = st.data_editor(
        lines_to_df(req.lines), num_rows="dynamic", width="stretch",
        key=f"lines_{st.session_state.get('ver', 0)}",  # nueva versión = tabla nueva
        column_config={
            "code": st.column_config.TextColumn("Código", help="Si lo pones, manda sobre el resto"),
            "series": st.column_config.TextColumn("Serie", help="Se admiten erratas: ARIA, aria, Ariaa…"),
            "item_type": st.column_config.SelectboxColumn("Tipo", options=ITEM_TYPES, default="set"),
            "set_type": st.column_config.TextColumn("Tipo de set", help=", ".join(engine.cat.set_types)),
            "size_cm": st.column_config.NumberColumn("Medida", min_value=20, max_value=300, step=1),
            "finish": st.column_config.TextColumn("Acabado", help="Nombre en español o inglés, o código"),
            "details": st.column_config.TextColumn("Detalles", help="Palabras que distinguen la variante: 2C, modelo de lavabo…"),
            "qty": st.column_config.NumberColumn("Cant.", min_value=1, step=1, default=1),
            "group": st.column_config.TextColumn(
                "Composición", help="Mismo valor = piezas que van juntas (salen con su TOTAL)"),
            "line_discounts": st.column_config.TextColumn(
                "Dto. línea", help="Solo si esta línea lleva otro descuento. Ej.: 40 30"),
            "net_price": st.column_config.NumberColumn(
                "Neto fijo €", min_value=0.0, format="%.2f", help="Precio especial: manda sobre el descuento"),
            "description": st.column_config.TextColumn(
                "Descripción manual", help="Solo para piezas que no están en la tarifa (con Neto fijo)"),
        })

    try:
        new_req = QuoteRequest(client_name=client, country=country, mode=mode, title=title or None,
                               discounts=parse_discounts(disc_txt), lines=df_to_lines(edited))
        quote, issues = engine.build(new_req)
    except (DiscountError, ValueError) as exc:
        st.error(f"Revisa los datos: {exc}")
        return None

    # Dudas: el comercial elige, la herramienta nunca adivina
    for issue in issues:
        with st.container(border=True):
            st.warning(f"Línea {issue.index + 1}: {issue.message}")
            if issue.candidates and mode != "tarifa":
                labels = {c.label: c.code for c in issue.candidates}
                pick = st.radio("Elige", list(labels), index=None, key=f"pick_{issue.index}",
                                label_visibility="collapsed")
                if pick:  # el código elegido se escribe en la tabla, a la vista
                    new_req.lines[issue.index].code = labels[pick]
                    st.session_state.req = new_req
                    st.session_state.ver = st.session_state.get("ver", 0) + 1
                    st.rerun()
    return quote, issues


def eur(v) -> str:
    """Importe para la tabla; las líneas de componente van sin precio (celda vacía, no "None")."""
    return "" if v is None else f"{v:,.2f} €"


def step3(engine: QuoteEngine, quote, issues) -> None:
    st.subheader("3 · Cotización")
    for w in quote.warnings:
        st.warning(w)
    if not quote.lines:
        st.info("Todavía no hay líneas válidas.")
        return

    rows = []
    for l in quote.lines:
        rows.append({"Foto": thumb_uri(l.image), "Código": l.code, "Descripción": l.description,
                     "Acabado": l.finish, "Cant.": l.qty, "PVP": eur(l.rrp), "Neto ud.": eur(l.net_unit),
                     "Neto total": eur(l.net_total)})
        rows += [{"Foto": thumb_uri(c.image), "Código": c.code, "Descripción": f"   · {c.description}",
                  "Acabado": "", "Cant.": c.qty * l.qty, "PVP": "", "Neto ud.": "", "Neto total": ""}
                 for c in l.components]
    config_cols = {k: st.column_config.TextColumn(k, width="small") for k in ("PVP", "Neto ud.", "Neto total")}
    config_cols["Foto"] = st.column_config.ImageColumn("Foto", width="small")
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", row_height=56,
                 column_config=config_cols)
    m1, m2, m3 = st.columns(3)
    m1.metric("Total PVP", f"{quote.total_rrp:,.2f} €")
    m2.metric("Total neto", f"{quote.total_net:,.2f} €")
    m3.metric("Descuento", format_discounts(quote.discounts))

    if issues:
        st.caption(f"⚠️ Hay {len(issues)} línea(s) sin resolver: no saldrán en el fichero.")
    # Huella de la cotización: si cambia algo tras generar, los ficheros viejos se ocultan
    fingerprint = quote.model_dump_json(exclude={"quote_no", "warnings"})
    # Nº editable: en la nube el historial puede reiniciarse, así siempre se puede corregir
    quote_no = st.number_input("Nº de cotización", min_value=1, step=1,
                               value=history.next_quote_no(), key="quote_no")
    if st.button("Generar Excel y PDF", type="primary"):
        quote.quote_no = str(int(quote_no))
        seconds = time.time() - st.session_state.get("t0", time.time())
        st.session_state.files = (fingerprint, history.filename(quote),
                                  render_xlsx(quote, engine.cat), render_pdf(quote, engine.cat))
        history.save(quote, seconds)
        st.session_state.t0 = None
    files = st.session_state.get("files")
    if files and files[0] != fingerprint:
        st.info("Has cambiado la cotización: vuelve a generar los ficheros.")
    elif files:
        _, name, xlsx, pdf = files
        st.success(f"✅ {name}")
        d1, d2 = st.columns(2)
        d1.download_button("⬇️ Excel", xlsx, f"{name}.xlsx", width="stretch",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        d2.download_button("⬇️ PDF", pdf, f"{name}.pdf", mime="application/pdf",
                           width="stretch")


def main() -> None:
    if not check_password():
        return
    try:
        with st.spinner("Preparando las tarifas…"):
            datapack.ensure(config.DATA_DIR)
    except datapack.DataPackError as exc:
        st.error(f"No se pudieron cargar las tarifas: {exc}")
        st.stop()
    try:
        engine = load_engine()
    except CatalogError as exc:
        st.error(f"No se pudo cargar el catálogo: {exc}")
        st.stop()
    sidebar(engine)
    step1(engine)
    if "req" in st.session_state:
        result = step2(engine)
        if result:
            step3(engine, *result)


if __name__ == "__main__":
    main()
