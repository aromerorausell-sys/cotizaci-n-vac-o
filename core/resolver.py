"""Resolver: pasa de "lo que pide el cliente" a códigos reales del catálogo.

Regla de oro: nunca inventa un código. Si hay 0 o varias coincidencias,
devuelve un LineIssue con opciones para que el comercial elija.
"""
from __future__ import annotations

import re
import unicodedata

from rapidfuzz import fuzz, process

from core.catalog import Catalog
from core.models import Candidate, LineIssue, RequestedLine

MATCH_THRESHOLD = 80  # % de similitud mínima para aceptar una serie o acabado
SIZE_TOLERANCE_CM = 2  # lavabo de 61 cm encaja en mueble de 60 cm
MAX_OPTIONS = 8

# Palabras en español → inglés para casar acabados con los nombres de la tarifa
ES_EN = {
    "blanco": "white", "negro": "black", "gris": "grey", "nogal": "walnut",
    "roble": "oak", "verde": "green", "arena": "sand", "azul": "blue",
    "mate": "matt", "brillo": "gloss", "claro": "light", "piedra": "stone",
    "salvia": "sage", "natural": "nature", "cemento": "cement", "marmol": "marble",
}

# Sinónimos de tipo de set (cliente → nombre interno)
SET_TYPE_ALIASES = {
    "mlv": "MLV+LAV", "mlv+lav": "MLV+LAV", "unit+washbasin": "MLV+LAV", "mueble+lavabo": "MLV+LAV",
    "vanity": "MLV+LAV", "unit": "MLV+LAV",
    "basic": "BASIC", "basico": "BASIC",
    "completo": "COMPLETO", "complete": "COMPLETO", "full": "COMPLETO",
    "premium": "PREMIUM",
}


def norm(text: str | None) -> str:
    """minúsculas, sin tildes, espacios simples."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t.lower()).strip()


def translate_es(text: str) -> str:
    return " ".join(ES_EN.get(w, w) for w in norm(text).split())


class Resolver:
    def __init__(self, catalog: Catalog):
        self.cat = catalog
        # alias de acabado → código (código, nombre EN, nombre ES)
        self._finish_alias: dict[str, str] = {}
        for code, row in catalog.finishes.items():
            for alias in (code, row["name_en"], row["name_es"]):
                if alias:
                    self._finish_alias[norm(alias)] = code
                    self._finish_alias[translate_es(alias)] = code

    # ── normalización de campos ───────────────────────────────────────────
    def match_series(self, text: str | None, threshold: int = MATCH_THRESHOLD) -> str | None:
        if not text:
            return None
        names = self.cat.series_names
        exact = [s for s in names if norm(s) == norm(text)]
        if exact:
            return exact[0]
        hit = process.extractOne(norm(text), {s: norm(s) for s in names}, scorer=fuzz.ratio)
        return hit[2] if hit and hit[1] >= threshold else None

    def match_finish(self, text: str | None) -> str | None:
        if not text:
            return None
        key = norm(text)
        if key in self._finish_alias:
            return self._finish_alias[key]
        if key.upper() in self.cat.finishes:
            return key.upper()
        hit = process.extractOne(translate_es(text), list(self._finish_alias), scorer=fuzz.token_sort_ratio)
        return self._finish_alias[hit[0]] if hit and hit[1] >= MATCH_THRESHOLD else None

    def match_set_type(self, text: str | None) -> str | None:
        if not text:
            return None
        key = norm(text).replace(" ", "")
        if key in SET_TYPE_ALIASES:
            return SET_TYPE_ALIASES[key]
        for t in self.cat.set_types:
            if norm(t).replace(" ", "") in key or key in norm(t).replace(" ", ""):
                return t
        return None

    # ── resolución ────────────────────────────────────────────────────────
    def resolve(self, idx: int, line: RequestedLine) -> tuple[str | None, bool, LineIssue | None]:
        """Devuelve (código, es_set, problema). Si hay problema, código = None."""
        if line.code:
            code = line.code.strip().upper()
            if self.cat.get_set(code):
                return code, True, None
            if self.cat.get_product(code):
                return code, False, None
            return None, False, LineIssue(index=idx, requested=line,
                                          message=f"El código {code} no existe en la tarifa. Si es correcto, "
                                                  "rellena «Descripción manual» y «Neto fijo €».")

        series = self.match_series(line.series)
        if line.series and not series:
            return None, False, LineIssue(
                index=idx, requested=line,
                message=f"No encuentro la serie «{line.series}». ¿Quizá {self._suggest_series(line.series)}?")
        if not series:
            return None, False, LineIssue(index=idx, requested=line, message="Falta la serie.")

        finish = self.match_finish(line.finish)
        if line.finish and not finish:
            return None, False, LineIssue(
                index=idx, requested=line,
                message=f"No reconozco el acabado «{line.finish}». Elige uno de la lista o corrígelo.")

        is_set = line.item_type == "set"
        set_type = self.match_set_type(line.set_type)
        if is_set:
            find = lambda size, fin, st: self._find_sets(series, size, fin, st)
            make = lambda r: Candidate(code=r["set_code"], label=self._set_label(r))
            key = "set_code"
        else:
            find = lambda size, fin, st: self._find_products(series, line.item_type, size, fin)
            make = lambda r: Candidate(code=r["code"], label=self._product_label(r))
            key = "code"

        rows = self._narrow(find(line.size_cm, finish, set_type), line.details)
        what = self._describe(line, series, finish)
        if len(rows) == 1:
            return rows[0][key], is_set, None
        if rows:
            return None, is_set, self._issue(
                idx, line, f"Hay {len(rows)} opciones para {what}. Elige una:",
                [make(r) for r in rows[:MAX_OPTIONS]])

        # 0 resultados: se relaja un filtro cada vez y se ofrecen opciones parecidas (nunca se elige solo)
        for size, fin, st, why in ((line.size_cm, finish, None, "otro tipo de set"),
                                   (line.size_cm, None, set_type, "otro acabado"),
                                   (None, finish, set_type, "otra medida")):
            rows = self._narrow(find(size, fin, st), line.details)
            if rows:
                return None, is_set, self._issue(
                    idx, line, f"No existe {what}. Opciones parecidas ({why}):",
                    [make(r) for r in rows[:MAX_OPTIONS]])
        return None, is_set, LineIssue(index=idx, requested=line,
                                       message=f"No hay ningún producto con esa combinación ({what}).")

    @staticmethod
    def _narrow(rows, details: str | None):
        """Filtra por palabras extra (p. ej. "2C" o el modelo de lavabo "Vela"), una a una,
        y solo aplica cada palabra si deja algún resultado (una palabra que no aparece no estorba)."""
        words = [w for w in norm(details).split() if len(w) >= 2] if details else []
        for w in words:
            # palabra completa: "2C" no debe coger "2C1P"
            hit = [r for r in rows
                   if re.search(rf"\b{re.escape(w)}\b", norm(f"{r['desc_es']} {r['desc_en']}"))]
            rows = hit or rows
        return rows

    def _find_sets(self, series, size, finish, set_type):
        sql, args = "SELECT * FROM sets WHERE series = ?", [series]
        if size:
            sql += " AND size_cm = ?"; args.append(size)
        if finish:
            sql += " AND finish_code = ?"; args.append(finish)
        if set_type:
            sql += " AND set_type = ?"; args.append(set_type)
        return self.cat.q(sql + " ORDER BY size_cm, set_type, finish_code", *args)

    def _find_products(self, series, family, size, finish):
        """Piezas de la serie. Si no hay (lavabos y espejos suelen ser de series comunes),
        las que acompañan a esa serie en sus sets del folleto."""
        in_sets = ("code IN (SELECT i.product_code FROM set_items i JOIN sets s "
                   "ON s.set_code = i.set_code WHERE s.series = ?)")
        for where in ("series = ?", in_sets):
            for tol in (0, SIZE_TOLERANCE_CM):  # medida exacta y, si no hay, ±2 cm (lavabo 61 ≈ 60)
                rows = self._query_products(where, [series], family, size, finish, tol)
                if rows or not size:
                    break
            if rows:
                return rows
        return []

    def _query_products(self, where, args, family, size, finish, tol=0):
        sql, args = f"SELECT * FROM products WHERE {where}", list(args)
        if family and family != "otro":
            sql += " AND family = ?"; args.append(family)
        if size:
            sql += " AND ABS(size_cm - ?) <= ?"; args += [size, tol]
        if finish:
            sql += " AND finish_code = ?"; args.append(finish)
        # mismo código en general y folleto: nos quedamos con general
        return self.cat.q(sql + " GROUP BY code ORDER BY size_cm, finish_code", *args)

    # ── textos de ayuda ───────────────────────────────────────────────────
    def _set_label(self, r) -> str:
        return f"{r['set_code']} · {r['desc_en']} · RRP {r['rrp']:.2f}"

    def _product_label(self, r) -> str:
        return f"{r['code']} · {r['desc_en']} · RRP {r['rrp']:.2f}"

    def _suggest_series(self, text: str) -> str:
        hits = process.extract(norm(text), {s: norm(s) for s in self.cat.series_names},
                               scorer=fuzz.ratio, limit=3)
        return ", ".join(h[2] for h in hits)

    @staticmethod
    def _describe(line: RequestedLine, series, finish) -> str:
        parts = [line.item_type, series]
        if line.set_type:
            parts.append(line.set_type)
        if line.size_cm:
            parts.append(f"{line.size_cm} cm")
        if finish:
            parts.append(finish)
        return " ".join(str(p) for p in parts)

    @staticmethod
    def _issue(idx, line, msg, candidates) -> LineIssue:
        return LineIssue(index=idx, requested=line, message=msg, candidates=candidates)
