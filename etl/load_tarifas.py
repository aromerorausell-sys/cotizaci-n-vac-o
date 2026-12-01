"""ETL de las tarifas REALES → CSV normalizados + catalog.db en data/real/.

⚠️  data/real/ está en .gitignore. Este script lee ficheros privados y su salida
    NUNCA debe subirse a GitHub.

Uso:
    python -m etl.load_tarifas --general "A1 General Export Price list.xlsx" \\
                               --folleto "C PVP Folleto Promociones.xlsx"

- General (A1): una fila por producto, con descripción en inglés y PVP.
- Folleto (C): bloques "fila del set con PVP" + "filas de componentes con cantidad".
"""
from __future__ import annotations

import argparse
import csv
import re
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl

from core.catalog import build_db

OUT = Path(__file__).resolve().parent.parent / "data" / "real"

# Código de familia de la tarifa → familia normalizada
FAMILY_MAP = {
    "MLV": "mueble", "LAV": "lavabo", "ESP": "espejo", "CAM": "espejo", "LUM": "luminaria",
    "ALT": "otro", "COL": "otro", "CEN": "otro", "ENC": "otro", "TIR": "otro", "ACC": "otro",
    "CMU": "mueble", "BAN": "otro", "PAT": "otro", "BAJ": "otro", "SIF": "otro",
}
FOLLETO_FAMILY = {"LAVABO": "lavabo", "ESPEJO": "espejo", "CAMERINO": "espejo", "LUMINARIA": "luminaria"}
# Traducción de abreviaturas internas para descripciones legibles en inglés
EN_WORDS = [(r"\b(\d)C(\d)P\b", r"\1DR \2DOOR"), (r"\b(\d)C\b", r"\1DR"), (r"\b(\d)P\b", r"\1DOOR"), (r"\bMLV\b", "UNIT"),
            (r"\bLAV\b", "WASHBASIN"), (r"\bCOMPLETO\b", "COMPLETE"), (r"\bMUEBLE\b", "UNIT"),
            (r"\bLAVABO\b", "WASHBASIN"), (r"\bESPEJO\b", "MIRROR"), (r"\bENCIMERA\b", "WORKTOP"),
            (r"\bENC\b", "WORKTOP")]


def _s(v) -> str:
    return "" if v is None else str(v).replace("\xa0", " ").strip()


def _size(desc: str) -> str:
    m = re.match(r"^\S+\s+(\d{2,3})\b", desc)
    return m.group(1) if m else ""


def _find_header(ws, must_have: str, max_rows: int = 30):
    for i, row in enumerate(ws.iter_rows(max_row=max_rows, values_only=True), start=1):
        if any(_s(c).upper() == must_have.upper() for c in row):
            return i, [_s(c) for c in row]
    raise ValueError(f"No encuentro la cabecera '{must_have}' en la hoja {ws.title}")


GENERIC_WORDS = {"UNIT", "MIRROR", "WASHBASIN", "WASHB", "LED", "LIGHT", "WORKTOP", "LAVABO", "ESPEJO",
                 "MUEBLE", "ENCIMERA", "CERAMIC", "WHITE", "BLACK", "MATT", "GLOSS", "CABINET", "COLUMN",
                 "HANDLE", "CHROME", "SIPHON", "COMUN"}


def _clean_series(raw: str, desc: str) -> str:
    """"MODELO (LAVABOS)" → "MODELO". "COMUN (LUMINARIAS)" no es una serie: se usa el modelo
    que aparece en la descripción ("LUM-001 300MM MODELO 8W" → "MODELO")."""
    s = re.sub(r"\s*\(.*?\)\s*", " ", raw.upper()).strip()
    if s in ("COMUN", ""):
        words = [w for w in re.findall(r"[A-Z]{4,}", desc.upper()) if w not in GENERIC_WORDS]
        return words[0] if words else s
    return s


# ── Catálogo General ─────────────────────────────────────────────────────────
def load_general(path: Path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    hdr_row, hdr = _find_header(ws, "CODE")
    col = {name.upper(): i for i, name in enumerate(hdr) if name}
    rrp_col = next(i for n, i in col.items() if n.startswith("RRP"))
    rows = [r for r in ws.iter_rows(min_row=hdr_row + 1, values_only=True) if _s(r[col["CODE"]])]

    # la columna de familia (MLV, LAV…) no tiene título: es la que más códigos conocidos contiene
    fam_col = max(range(len(hdr)), key=lambda i: sum(_s(r[i]) in FAMILY_MAP for r in rows))

    products, finish_names = [], defaultdict(Counter)
    for r in rows:
        code, rrp = _s(r[col["CODE"]]), r[rrp_col]
        try:
            rrp = round(float(rrp), 2)
        except (TypeError, ValueError):
            continue  # filas de título o sin precio
        if rrp <= 0:
            continue
        es, en = _s(r[col["SPANISH DESCRIPTION"]]), _s(r[col["ENGLISH DESCRIPTION"]])
        en_code = _s(r[col.get("NEW ENGLISH DESCRIPTION", col["ENGLISH DESCRIPTION"])])
        finish = _s(r[col["ACABADO"]])
        # "UNIT 60 SERIE 1DR XX1M" vs "UNIT 60 SERIE 1DR MATT WHITE" → XX1M = MATT WHITE
        # solo muebles: en lavabos/espejos el texto final no siempre es el acabado
        if finish and en_code.endswith(finish) and _s(r[fam_col]) == "MLV":
            prefix = en_code[: -len(finish)].strip()
            name = en[len(prefix):].strip()
            if en.startswith(prefix) and name and name.upper() != finish.upper():
                finish_names[finish][name.title()] += 1
        products.append(dict(
            code=code, catalog="general",
            series=_clean_series(_s(r[col["SERIE"]]) or _s(r[col["RANGE"]]), en or es),
            family=FAMILY_MAP.get(_s(r[fam_col]), "otro"), size_cm=_size(es), finish_code=finish,
            desc_es=es, desc_en=en or es, rrp=rrp, ean=_s(r[col.get("EAN CODE", 0)]), image=""))
    finishes = {c: names.most_common(1)[0][0] for c, names in finish_names.items()}
    for p in products:  # acabados sin nombre deducible: se deja el código
        if p["finish_code"] and p["finish_code"] not in finishes:
            finishes[p["finish_code"]] = p["finish_code"]
    return products, finishes


# ── Catálogo Modular (encimeras, lavabos sobre encimera, muebles modulares) ──
MODULAR_FAMILY = [("WASHBASIN", "lavabo"), ("LAVABO", "lavabo"), ("MIRROR", "espejo"),
                  ("UNIT", "mueble"), ("MUEBLE", "mueble"), ("LIGHT", "luminaria"), ("LUM", "luminaria")]


def load_modular(path: Path, finishes: dict[str, str]) -> list[dict]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    hdr_row, hdr = _find_header(ws, "CODE")
    col = {n.strip().upper(): i for i, n in enumerate(hdr) if n}
    c_rrp = next(i for n, i in col.items() if n.startswith(("PVP", "RRP")))
    c_desc = next(i for n, i in col.items() if "DESCRIPTION" in n)
    out, seen = [], set()
    fin_codes = sorted(finishes, key=len, reverse=True)
    for r in ws.iter_rows(min_row=hdr_row + 1, values_only=True):
        code, desc = _s(r[col["CODE"]]), _s(r[c_desc])
        try:
            rrp = round(float(r[c_rrp]), 2)
        except (TypeError, ValueError):
            continue
        if not code or code in seen or rrp <= 0:  # el mismo código se repite en cada serie
            continue
        seen.add(code)
        family = next((f for k, f in MODULAR_FAMILY if desc.upper().startswith(k)), "otro")
        rng = _s(r[col["RANGE"]]).upper()
        # "LAVABOS SOBRE ENCIMERA (…)" no es una serie: se usa el nombre del modelo ("WASHBASIN 51 MODELO")
        m = re.match(r"^\S+\s+\d{2,3}\s+([A-Z][A-Z0-9]+)", desc.upper())
        series = m.group(1) if (m and (" " in rng or not rng)) else rng
        fin = next((f for f in fin_codes if re.search(rf"\b{re.escape(f)}\b", desc)), "")
        out.append(dict(code=code, catalog="modular", series=series, family=family,
                        size_cm=_size(desc), finish_code=fin, desc_es="", desc_en=desc, rrp=rrp,
                        ean=_s(r[col.get("EAN CODE", 0)]), image=""))
    return out


# ── Folleto de Promociones ───────────────────────────────────────────────────
def load_folleto(path: Path, general: dict[str, dict], finishes: dict[str, str]):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = next((w for w in wb.worksheets if "comercial" in w.title.lower()), wb.worksheets[0])
    hdr_row, hdr = _find_header(ws, "Código")
    col = {n.strip().lower(): i for i, n in enumerate(hdr) if n}
    c_code, c_desc, c_qty = col["código"], col["descripción"], col["cantidad"]
    c_gama, c_serie = col["gama"], col["serie"]
    c_pvp = next(i for n, i in col.items() if n.startswith("pvp"))

    groups, current = [], None
    for r in ws.iter_rows(min_row=hdr_row + 1, values_only=True):
        code, pvp = _s(r[c_code]), r[c_pvp]
        if not code:
            current = None
            continue
        if isinstance(pvp, (int, float)) and pvp > 0:  # fila cabecera (set o pieza con PVP)
            current = dict(code=code, desc=_s(r[c_desc]), gama=_s(r[c_gama]), serie=_s(r[c_serie]),
                           rrp=round(float(pvp), 2), items=[])
            groups.append(current)
        elif current is not None:  # componente del set actual
            try:
                qty = int(float(_s(r[c_qty]) or 1))
            except ValueError:
                qty = 1
            current["items"].append((code, qty, _s(r[c_desc])))

    sets, items, products, seen = [], [], [], set()
    known_series = sorted({p["series"] for p in general.values()}, key=len, reverse=True)
    fin_codes = sorted(finishes, key=len, reverse=True)
    for g in groups:
        if g["code"] in seen:  # la tarifa repite bloques: nos quedamos con el primero
            continue
        seen.add(g["code"])
        fin = _set_finish(g, general, fin_codes)
        series = _set_series(g, general, known_series)
        desc_en = g["desc"]
        for pat, rep in EN_WORDS:
            desc_en = re.sub(pat, rep, desc_en)
        for f in fin_codes:  # todos los acabados de la descripción, por su nombre
            if finishes[f] != f:
                desc_en = re.sub(rf"\b{re.escape(f)}\b", finishes[f].upper(), desc_en)
        if g["items"]:
            m = re.search(r"\bSET\s+(\d{2,3})\b", g["desc"])
            sets.append(dict(set_code=g["code"], set_type=re.sub(r"^SETS?\s*/?\s*", "", g["gama"]) or "SET",
                             series=series, size_cm=m.group(1) if m else "", finish_code=fin,
                             desc_es=g["desc"], desc_en=desc_en, rrp=g["rrp"], image=""))
            items += [dict(set_code=g["code"], product_code=c, qty=q, description=d) for c, q, d in g["items"]]
        else:
            gen = general.get(g["code"])
            family = next((v for k, v in FOLLETO_FAMILY.items() if k in g["gama"].upper()), "otro")
            products.append(dict(
                code=g["code"], catalog="folleto", series=gen["series"] if gen else series,
                family=gen["family"] if gen else family, size_cm=_size(g["desc"]), finish_code=fin,
                desc_es=g["desc"], desc_en=gen["desc_en"] if gen else desc_en, rrp=g["rrp"],
                ean=gen["ean"] if gen else "", image=gen["image"] if gen else ""))
    return sets, items, products


def _set_finish(g: dict, general: dict[str, dict], fin_codes: list[str]) -> str:
    """Acabado del set = el del mueble; si no, el primer código de acabado de la descripción
    ("SET 60 SERIE 2C AA1 +ENC BB2" → AA1, no BB2 de la encimera)."""
    for code, _, _ in g["items"]:
        p = general.get(code)
        if p and p["family"] == "mueble" and p["finish_code"]:
            return p["finish_code"]
    found = [(m.start(), f) for f in fin_codes for m in re.finditer(rf"\b{re.escape(f)}\b", g["desc"])]
    return min(found)[1] if found else ""


def _set_series(g: dict, general: dict[str, dict], known: list[str]) -> str:
    """Serie del set: la del mueble que contiene; si no, la columna "Serie" de la tarifa."""
    for code, _, _ in g["items"]:
        p = general.get(code)
        if p and p["family"] == "mueble":
            return p["series"]
    col = g["serie"].upper()
    hit = next((s for s in known if col == s or col.startswith(s + " ")), None)
    return hit or (col.split() or [""])[0]


def features_from_quote(path: Path) -> dict[str, str]:
    """Reaprovecha los textos comerciales en inglés ya escritos en cotizaciones antiguas:
    en cada fila, la serie (columna SERIE) y la celda de texto más larga (> 80 caracteres)."""
    found: dict[str, Counter] = defaultdict(Counter)
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    for ws in wb.worksheets:
        try:
            hdr_row, hdr = _find_header(ws, "SERIE", max_rows=10)
        except ValueError:
            continue
        c_serie = [h.upper() for h in hdr].index("SERIE")
        for r in ws.iter_rows(min_row=hdr_row + 1, values_only=True):
            series = _s(r[c_serie]).upper() if c_serie < len(r) else ""
            texts = [_s(v) for v in r if isinstance(v, str) and len(v.strip()) > 80]
            if series and texts:
                found[series][re.sub(r"\s+", " ", max(texts, key=len))] += 1
    return {k: v.most_common(1)[0][0] for k, v in found.items()}  # el texto más repetido


FIN_CODE = r"([A-Z]{2}\d{1,2}[A-Z]?)"
FIN_NAME = r"([A-ZÁÉÍÓÚ][A-Za-zÁÉÍÓÚáéíóúñÑ.]+(?: [A-Za-zÁÉÍÓÚáéíóúñÑ.]+){0,2})"


def finish_names_from_pdf(path: Path) -> dict[str, str]:
    """Nombres de acabado del catálogo PDF público: "Light Oak · AA1" o "BB2: Matt White"."""
    import pymupdf

    names: dict[str, Counter] = defaultdict(Counter)
    for page in pymupdf.open(path):
        t = page.get_text()
        for n, c in re.findall(FIN_NAME + r" · " + FIN_CODE + r"\b", t):
            names[c][n.strip()] += 1
        for c, n in re.findall(r"\b" + FIN_CODE + r": " + FIN_NAME, t):
            names[c][n.strip()] += 1
    return {c: v.most_common(1)[0][0] for c, v in names.items()}


def _write(name: str, rows: list[dict], fields: list[str]) -> None:
    with (OUT / f"{name}.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--general", type=Path, required=True)
    ap.add_argument("--folleto", type=Path, required=True)
    ap.add_argument("--modular", type=Path, help="Tarifa del Catálogo Modular (B1, descripción EN)")
    ap.add_argument("--features", type=Path, nargs="*",
                    help="Cotizaciones antiguas con texto comercial por serie (columna SERIE + texto largo)")
    ap.add_argument("--pdf-en", type=Path, help="Catálogo PDF en inglés (nombres de acabado EN)")
    ap.add_argument("--pdf-es", type=Path, help="Folleto PDF en español (nombres de acabado ES)")
    args = ap.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)

    general, finishes = load_general(args.general)
    pdf_en = finish_names_from_pdf(args.pdf_en) if args.pdf_en else {}
    pdf_es = finish_names_from_pdf(args.pdf_es) if args.pdf_es else {}
    finishes.update({c: n for c, n in pdf_en.items() if c in finishes})  # el PDF manda: nombre completo
    by_code = {p["code"]: p for p in general}
    sets, items, folleto_products = load_folleto(args.folleto, by_code, finishes)

    # Conserva textos comerciales ya escritos a mano en series.csv
    old = {}
    if (OUT / "series.csv").exists():
        with (OUT / "series.csv").open(encoding="utf-8") as fh:
            old = {r["series"]: r["features_en"] for r in csv.DictReader(fh)}

    p_fields = ["code", "catalog", "series", "family", "size_cm", "finish_code", "desc_es", "desc_en",
                "rrp", "ean", "image"]
    general_codes = set(by_code)
    modular = [p for p in load_modular(args.modular, finishes) if p["code"] not in general_codes] \
        if args.modular else []
    _write("products", general + folleto_products + modular, p_fields)
    _write("sets", sets, ["set_code", "set_type", "series", "size_cm", "finish_code", "desc_es",
                          "desc_en", "rrp", "image"])
    _write("set_items", items, ["set_code", "product_code", "qty", "description"])
    # Conserva nombres de acabado corregidos a mano en finishes.csv
    old_fin = {}
    if (OUT / "finishes.csv").exists():
        with (OUT / "finishes.csv").open(encoding="utf-8") as fh:
            old_fin = {r["finish_code"]: r for r in csv.DictReader(fh)}
    fin_rows = []
    for c, n in sorted(finishes.items()):
        prev = old_fin.get(c, {})
        manual_en = prev.get("name_en") if prev.get("name_en") not in (None, "", c) else None
        fin_rows.append(dict(finish_code=c, name_en=manual_en or n,
                             name_es=prev.get("name_es") or pdf_es.get(c, ""), hex=prev.get("hex", "")))
    _write("finishes", fin_rows, ["finish_code", "name_en", "name_es", "hex"])
    all_series = sorted({p["series"] for p in general + modular} | {s["series"] for s in sets})
    feats = {}
    for f in args.features or []:
        feats.update({k: v for k, v in features_from_quote(f).items() if k not in feats})
    _write("series", [dict(series=s, features_en=old.get(s) or feats.get(s, "")) for s in all_series],
           ["series", "features_en"])
    build_db(OUT)
    missing = sum(1 for it in items if it["product_code"] not in by_code)
    print(f"OK → {OUT}\n  General: {len(general)} productos · {len(finishes)} acabados\n"
          f"  Folleto: {len(sets)} sets ({len(items)} componentes, {missing} sin ficha en General) · "
          f"{len(folleto_products)} piezas sueltas\n  Modular: {len(modular)} productos")


if __name__ == "__main__":
    main()
