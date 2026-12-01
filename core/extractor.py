"""Extractor: texto del email → QuoteRequest.

- Con ANTHROPIC_API_KEY: Claude con salida estructurada (JSON validado por Pydantic).
- Sin clave, o si la API falla: parser de reglas (regex + búsqueda difusa).

A la IA solo se le envía el texto del email y los NOMBRES de series y acabados.
Nunca precios ni la tarifa.
"""
from __future__ import annotations

import logging
import re

from core import config
from core.catalog import Catalog
from core.models import QuoteRequest, RequestedLine
from core.resolver import Resolver, norm

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You turn a customer's email (or a salesperson's short note, often in Spanish) \
into a structured quote request for a bathroom furniture manufacturer.

Rules:
- Only extract what the text says. Never invent prices, codes or products.
- series: use the exact name from SERIES when the text clearly refers to one; otherwise copy the text.
- finish: use the exact English name from FINISHES when it matches (e.g. "roble claro" → "Light Oak").
- item_type: "set" for sets/conjuntos/promo packs (unit + washbasin…); otherwise the single piece \
type (mueble = vanity unit, lavabo = washbasin, espejo = mirror, luminaria = light).
- set_type: one of SET_TYPES if stated (e.g. "completo", "basic", "mueble+lavabo" → "MLV+LAV").
- details: other words that pick the exact variant (washbasin model, "2C"/"2 drawers", depth). \
A washbasin or mirror named inside a set request goes here, not as a separate line.
- group: when the customer wants several loose pieces together as one composition (unit + \
washbasin + mirror…), give them the same group number ("1", "2"…). Folleto sets need no group.
- line_discounts / net_price: only if the text gives a different discount or a fixed special \
price for that specific line. Otherwise null.
- title: a short offer title if obvious (e.g. "PROMO ARIA + WORKTOP"), else null.
- One line per size: "Aria 60 and 80" → two lines.
- discounts: cascade steps in percent, e.g. "-40 -24" → [40, 24]. Empty list if not given.
- mode: "tarifa" if they ask for a price list of a whole series; "catalogo" if they ask for \
loose pieces; otherwise "folleto".
- clarification_question: ONE short question in Spanish only if something essential is missing \
(e.g. no series at all). Otherwise null. Do not ask about missing finish or size: the app lists options."""

DEFAULT_DISCOUNTS = [40.0]


# ── Claude ───────────────────────────────────────────────────────────────────
def extract_with_claude(text: str, catalog: Catalog) -> QuoteRequest:
    import anthropic  # import perezoso: la demo funciona sin el paquete configurado

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    finishes = ", ".join(f"{r['name_en']} ({c})" for c, r in catalog.finishes.items())
    context = (
        f"SERIES: {', '.join(catalog.series_names)}\n"
        f"FINISHES: {finishes}\n"
        f"SET_TYPES: {', '.join(catalog.set_types)}"
    )
    response = client.messages.parse(
        model=config.CLAUDE_MODEL,
        max_tokens=4000,
        output_config={"effort": "low"},  # extracción sencilla: poco razonamiento basta
        # El catálogo de nombres va en system y es estable → se puede cachear
        system=[{"type": "text", "text": SYSTEM_PROMPT},
                {"type": "text", "text": context, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": f"<email>\n{text}\n</email>"}],
        output_format=QuoteRequest,
    )
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise RuntimeError(f"Claude no devolvió una petición válida ({response.stop_reason})")
    return response.parsed_output


# ── Parser de respaldo (sin IA) ──────────────────────────────────────────────
CODE_RE = re.compile(r"\b(D[MS]-\d{4,5}|C\d{7}|\d{6})\b", re.I)
NUM = r"(\d{1,2}(?:[.,]\d+)?)(?:\s?%|(?![\w,]|\.\d))"   # 40 · 40% · 22,5  (pero no "2x")
DISC_KEYWORDS = re.compile(r"\b(dto|dtos|desc|descuento|discount|rebate|sconto|remise)\b", re.I)
# "-40 -24" / "-40% -24% -10%": exige 2+ escalones para no confundir viñetas ("- 60 cm")
# (el guion no puede ir pegado a una letra o cifra: DM-10001 no es un descuento)
DISC_DASH_RE = re.compile(rf"(?<![A-Za-z0-9])-\s?{NUM}\s*-\s?{NUM}(?:\s*-\s?{NUM})?")
# "40+24" / "40/24/10"
DISC_PLUS_RE = re.compile(rf"(?<![\d.,])\b{NUM}\s*[+/]\s*{NUM}(?:\s*[+/]\s*{NUM})?")
DISC_ANY_NUM = re.compile(NUM)
QTY_RE = re.compile(r"\b(\d{1,3})\s?(?:x|uds?\.?|units?|pcs?|pieces|unidades)\b|\bx\s?(\d{1,3})\b"
                    # "2 conjuntos", "3 lavabos": número AL PRINCIPIO y justo delante del tipo de pieza
                    # (en medio de la frase, "Duna 80 vanity" es una medida, no una cantidad)
                    r"|^\W*(\d{1,3})\s+(?=(?:conjuntos?|sets?|packs?|muebles?|lavabos?|espejos?|luminarias?"
                    r"|apliques?|composiciones?|vanity|vanities|cabinets?|basins?|washbasins?|mirrors?)\b)", re.I | re.M)
SIZE_RE = re.compile(r"\b(\d{2,3})\b")
CLIENT_RE = re.compile(r"(?:client[ea]?|customer|empresa|company)\s*[:\-]\s*(.+)", re.I)
COUNTRY_RE = re.compile(r"(?:pa[ií]s|country)\s*[:\-]\s*(.+)", re.I)

TYPE_WORDS = {
    "espejo": ["espejo", "mirror"],
    "luminaria": ["luminaria", "aplique", "light", "lamp"],
    "lavabo": ["lavabo", "washbasin", "basin", "sink"],
    "mueble": ["mueble", "vanity", "cabinet", "unit"],
}
SET_WORDS = ["set", "conjunto", "pack", "promo", "basic", "completo", "complete", "premium", "mlv"]


def _discounts(text: str) -> list[float]:
    t = text.replace("−", "-")
    m = DISC_DASH_RE.search(t) or DISC_PLUS_RE.search(t)
    if m:
        return [float(g.replace(",", ".")) for g in m.groups() if g]
    # Una línea con la palabra "descuento"/"discount": se cogen sus números (máx. 3)
    for line in t.splitlines():
        kw = DISC_KEYWORDS.search(line)
        if kw:
            nums = [float(n.replace(",", ".")) for n in DISC_ANY_NUM.findall(line[kw.end():])]
            return [n for n in nums if 0 < n < 100][:3]
    return []


def _strip_discounts(text: str) -> str:
    t = text.replace("−", "-")
    return DISC_PLUS_RE.sub(" ", DISC_DASH_RE.sub(" ", t))


def extract_with_rules(text: str, catalog: Catalog) -> QuoteRequest:
    res = Resolver(catalog)
    discounts = _discounts(text)
    client = CLIENT_RE.search(text)
    country = COUNTRY_RE.search(text)
    finish_names = {r["name_en"]: c for c, r in catalog.finishes.items()}
    finish_names.update({r["name_es"]: c for c, r in catalog.finishes.items() if r["name_es"]})

    lines: list[RequestedLine] = []
    group = 0
    for raw in re.split(r"[\n;]+", text):
        seg = norm(_strip_discounts(raw))
        if not seg or CLIENT_RE.search(raw) or COUNTRY_RE.search(raw):
            continue
        # 1) Códigos explícitos
        for code in CODE_RE.findall(raw):
            lines.append(RequestedLine(code=code.upper(), qty=_qty(raw)))
        if CODE_RE.search(raw):
            continue
        # 2) Trocea el segmento en cada mención de serie: "Nube 100 and Lumo 100" → 2 trozos
        found = [l for chunk, series in _split_by_series(seg, res)
                 for l in _parse_chunk(chunk, series, catalog, finish_names)]
        # Varias piezas sueltas en la misma frase = una composición ("mueble + lavabo + espejo")
        if len(found) > 1 and all(l.item_type != "set" for l in found):
            group += 1
            qty = max(l.qty for l in found)  # "2x mueble con lavabo" = 2 composiciones completas
            for l in found:
                l.group, l.qty = str(group), qty
        lines += found

    mode = "tarifa" if re.search(r"\b(tarifa|price ?list)\b", text, re.I) else (
        "catalogo" if lines and all(l.item_type != "set" for l in lines if not l.code) else "folleto")
    question = None if lines else "No he encontrado ninguna serie ni código. ¿Qué serie quiere el cliente?"
    return QuoteRequest(
        client_name=client.group(1).strip() if client else None,
        country=country.group(1).strip() if country else None,
        mode=mode, discounts=discounts, lines=lines, clarification_question=question)


WORD_SERIES_THRESHOLD = 85  # más estricto palabra a palabra ("tarifa" ≠ "aria")


def _split_by_series(seg: str, res: Resolver) -> list[tuple[str, str]]:
    hits = [(m.start(), res.match_series(m.group(), WORD_SERIES_THRESHOLD))
            for m in re.finditer(r"[a-z]{3,}", seg)]
    hits = [(_with_type_word(seg, pos), s) for pos, s in hits if s]
    # Dentro de un set, otra "serie" es el modelo de lavabo o espejo ("Nube set … Vela basin"):
    # no abre línea nueva, se queda como detalle del set
    kept = []
    for pos, series in hits:
        prev = seg[kept[-1][0]:pos] if kept else ""
        if kept and re.search(r"\b(?:" + "|".join(SET_WORDS) + r")", prev):
            continue
        kept.append((pos, series))
    hits = kept
    out = []
    for i, (pos, series) in enumerate(hits):
        start = 0 if i == 0 else pos
        end = hits[i + 1][0] if i + 1 < len(hits) else len(seg)
        out.append((seg[start:end], series))
    return out


def _with_type_word(seg: str, pos: int) -> int:
    """"mirror Orbe 80": la palabra de tipo justo antes de la serie va con esa serie."""
    m = re.search(r"([a-z]+)\s+$", seg[:pos])
    if m and any(m.group(1).startswith(w) for ws in TYPE_WORDS.values() for w in ws):
        return m.start(1)
    return pos


def _parse_chunk(chunk: str, series: str, catalog: Catalog, finish_names: dict) -> list[RequestedLine]:
    """Un trozo con una serie. Si nombra varias piezas ("mueble 60 + lavabo 60 + espejo"),
    sale una línea por pieza. El acabado va con la pieza que lo nombra (el lavabo
    no tiene el acabado del mueble) y la cantidad es común a todo el trozo."""
    pieces = _split_pieces(chunk, _find_finish(chunk, catalog, finish_names))
    if len(pieces) > 1:
        out, last_size = [], None
        for piece in pieces:
            lines = _parse_chunk(piece, series, catalog, finish_names)
            for l in lines:
                l.qty = _qty(chunk) if l.qty == 1 else l.qty
                l.size_cm = l.size_cm or last_size  # "espejo" sin medida = la del mueble
                last_size = l.size_cm or last_size
            out += lines
        return out
    finish = _find_finish(chunk, catalog, finish_names)
    masked = _mask_finish(chunk, finish)
    if re.search(r"\b(?:" + "|".join(SET_WORDS) + r")", masked):
        item_type = "set"
    else:
        item_type = next((t for t, ws in TYPE_WORDS.items()
                          if any(re.search(rf"\b{w}", masked) for w in ws)), "set")
    set_type = next((w for w in ("completo", "complete", "basic", "premium", "mlv") if re.search(rf"\b{w}", chunk)), None)
    sizes = list(dict.fromkeys(int(x) for x in SIZE_RE.findall(_strip_qty(chunk)) if 30 <= int(x) <= 240))
    dims = re.findall(r"\b\d(?:c|p|dr)\b", chunk)  # nº de cajones/puertas
    details = " ".join(dims + _model_words(chunk, series, finish, catalog)) or None
    return [RequestedLine(series=series, item_type=item_type, set_type=set_type, size_cm=size,
                          finish=finish, details=details, qty=_qty(chunk)) for size in sizes or [None]]


GENERIC_WORDS = {"set", "sets", "unit", "units", "vanity", "washbasin", "basin", "mirror", "light",
                 "complete", "completo", "basic", "premium", "with", "and", "for", "the", "led"}


def _model_words(chunk: str, series: str, finish: str | None, catalog: Catalog) -> list[str]:
    """Palabras del email que salen en las descripciones de esa serie (modelo de lavabo "Vela",
    "door"…). Sirven para elegir entre variantes sin preguntar; si no encajan, se ignoran."""
    vocab = _series_vocab(catalog, series)
    skip = GENERIC_WORDS | set(norm(series).split()) | set(norm(finish or "").split())
    return [w for w in dict.fromkeys(re.findall(r"[a-z]{3,}", chunk)) if w in vocab and w not in skip]


def _series_vocab(catalog: Catalog, series: str) -> set[str]:
    cache = catalog.__dict__.setdefault("_vocab", {})
    if series not in cache:
        rows = catalog.q("SELECT desc_en FROM sets WHERE series = ? UNION ALL "
                         "SELECT desc_en FROM products WHERE series = ?", series, series)
        cache[series] = {w for r in rows for w in re.findall(r"[a-z]{3,}", norm(r[0] or ""))}
    return cache[series]


def _find_finish(chunk: str, catalog: Catalog, finish_names: dict) -> str | None:
    finish = next((name for name in sorted(finish_names, key=len, reverse=True)
                   if norm(name) and norm(name) in chunk), None)
    return finish or next((c for c in catalog.finishes if re.search(rf"\b{c.lower()}\b", chunk)), None)


def _mask_finish(chunk: str, finish: str | None) -> str:
    """Tapa el acabado para que "Light Oak" no cuente como luminaria (mismas posiciones)."""
    f = norm(finish or "")
    return chunk.replace(f, " " * len(f)) if f else chunk


def _split_pieces(chunk: str, finish: str | None = None) -> list[str]:
    """Corta el trozo en cada palabra de tipo de pieza si hay al menos dos tipos distintos.
    Un set ("conjunto", "pack"…) no se trocea: ya incluye sus piezas."""
    if re.search(r"\b(?:" + "|".join(SET_WORDS) + r")", chunk):
        return [chunk]
    masked = _mask_finish(chunk, finish)
    hits = sorted((m.start(), t) for t, ws in TYPE_WORDS.items() for w in ws
                  for m in re.finditer(rf"\b{w}", masked))
    if len({t for _, t in hits}) < 2:
        return [chunk]
    starts = [pos for i, (pos, t) in enumerate(hits) if i == 0 or t != hits[i - 1][1]]
    starts[0] = 0
    return [chunk[a:b] for a, b in zip(starts, starts[1:] + [len(chunk)])]


def _qty(text: str) -> int:
    m = QTY_RE.search(text)
    return int(next(g for g in m.groups() if g)) if m else 1


def _strip_qty(text: str) -> str:
    return QTY_RE.sub(" ", text)


# ── Punto de entrada ─────────────────────────────────────────────────────────
def extract(text: str, catalog: Catalog) -> tuple[QuoteRequest, str]:
    """Devuelve (petición, motor usado: 'claude' | 'reglas')."""
    if config.ANTHROPIC_API_KEY:
        try:
            req = extract_with_claude(text, catalog)
            engine = "claude"
        except Exception as exc:  # red, cuota, clave inválida… nunca bloquea al usuario
            log.warning("Claude falló, uso el parser de reglas: %s", exc)
            req, engine = extract_with_rules(text, catalog), "reglas"
    else:
        req, engine = extract_with_rules(text, catalog), "reglas"
    if not req.discounts:
        req.discounts = list(DEFAULT_DISCOUNTS)
    return normalize(req, catalog), engine


def normalize(req: QuoteRequest, catalog: Catalog) -> QuoteRequest:
    """Pasa serie, acabado y tipo de set a su nombre oficial, para que el comercial vea
    en la tabla exactamente lo que se va a buscar. Lo que no se reconoce se deja tal cual."""
    res = Resolver(catalog)
    for line in req.lines:
        line.series = res.match_series(line.series) or line.series
        code = res.match_finish(line.finish)
        line.finish = catalog.finish_name(code) if code else line.finish
        line.set_type = res.match_set_type(line.set_type) or line.set_type
    return req
