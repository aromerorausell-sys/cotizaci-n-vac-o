"""Motor de cotización: QuoteRequest → Quote (con precios, componentes y avisos).

Une resolver + pricing + compatibilidad. Es la única puerta de entrada que usan
la app y los tests, así el cálculo es siempre el mismo.
"""
from __future__ import annotations

from core import pricing
from core.catalog import Catalog
from core.models import Component, LineIssue, Quote, QuoteLine, QuoteRequest, RequestedLine
from core.resolver import SIZE_TOLERANCE_CM, Resolver

FAMILY_ORDER = {"mueble": 0, "lavabo": 1, "espejo": 2, "luminaria": 3, "otro": 4}


class QuoteEngine:
    def __init__(self, catalog: Catalog):
        self.cat = catalog
        self.resolver = Resolver(catalog)

    # ── API principal ─────────────────────────────────────────────────────
    def build(self, req: QuoteRequest, choices: dict[int, str] | None = None
              ) -> tuple[Quote, list[LineIssue]]:
        """Calcula la cotización. `choices` = {índice de línea: código elegido a mano}."""
        choices = choices or {}
        discounts = list(req.discounts)
        pricing.validate_discounts(discounts)  # falla pronto y con mensaje claro

        lines: list[QuoteLine] = []
        issues: list[LineIssue] = []
        requested = self._expand_tarifa(req) if req.mode == "tarifa" else req.lines

        line_warnings: list[str] = []
        for i, rl in enumerate(requested):
            if i in choices:
                rl = rl.model_copy(update={"code": choices[i]})
            if rl.line_discounts is not None:
                pricing.validate_discounts(rl.line_discounts)
            code, is_set, issue = self.resolver.resolve(i, rl)
            if issue and self._is_manual(rl):
                line = self._manual_line(rl)
                line_warnings.append(f"✍️ {line.code or line.description}: línea manual (no está en la "
                                     "tarifa). Revisa descripción y precio.")
            elif issue:
                issues.append(issue)
                continue
            else:
                line = self._price_line(code, is_set, rl.qty, self._discounts_for(rl, discounts),
                                        rl.net_price)
            line.group = (rl.group or "").strip()
            lines.append(line)
            if rl.line_discounts is not None:
                line_warnings += [f"{line.code}: {w}" for w in pricing.discount_warnings(rl.line_discounts)]

        quote = Quote(client_name=req.client_name or "", country=req.country or "",
                      title=req.title or "", mode=req.mode, discounts=discounts, lines=lines,
                      show_rrp=req.mode == "tarifa")
        quote.warnings = (pricing.discount_warnings(discounts) + line_warnings
                          + self._compat_warnings(lines))
        return quote, issues

    @staticmethod
    def _discounts_for(rl: RequestedLine, default: list[float]) -> list[float]:
        return list(rl.line_discounts) if rl.line_discounts is not None else default

    @staticmethod
    def _is_manual(rl: RequestedLine) -> bool:
        """Una línea que no está en la tarifa solo se acepta si trae descripción Y neto."""
        return bool(rl.description and rl.net_price is not None and rl.net_price >= 0)

    def _manual_line(self, rl: RequestedLine) -> QuoteLine:
        net = pricing.net_unit(rl.net_price, [])
        return QuoteLine(code=(rl.code or "").strip().upper(), catalog="manual",
                         series=(rl.series or "").upper(), description=rl.description.strip(),
                         finish=rl.finish or "", qty=rl.qty, rrp=0.0, discounts=[],
                         net_unit=float(net), net_total=float(pricing.line_total(net, rl.qty)),
                         manual=True, net_override=True)

    # ── piezas ────────────────────────────────────────────────────────────
    def _price_line(self, code: str, is_set: bool, qty: int, discounts: list[float],
                    net_price: float | None = None) -> QuoteLine:
        if is_set:
            r = self.cat.get_set(code)
            comps = [
                Component(code=it["product_code"], qty=it["qty"],
                          description=self._component_desc(it),
                          image=self._product_image(it["product_code"]))
                for it in self.cat.set_items(code)
            ]
            comps.sort(key=self._component_rank)  # mueble, lavabo, espejo, luz…
            desc, catalog = r["desc_en"], "folleto"
        else:
            r = self.cat.get_product(code)
            comps, desc, catalog = [], r["desc_en"], r["catalog"]

        if net_price is not None:  # precio especial fijado por el comercial
            net, discounts = pricing.net_unit(net_price, []), []
        else:
            net = pricing.net_unit(r["rrp"], discounts)
        return QuoteLine(
            code=code, catalog=catalog, series=r["series"], description=desc,
            finish=self.cat.finish_name(r["finish_code"]), qty=qty, rrp=float(r["rrp"]),
            discounts=discounts, net_unit=float(net),
            net_total=float(pricing.line_total(net, qty)), is_set=is_set, components=comps,
            image=self.cat.image_path(r["image"]) or (comps[0].image if comps else None),
            net_override=net_price is not None, features=self.cat.series_features(r["series"]),
        )

    def _component_rank(self, comp: Component) -> int:
        p = self.cat.get_product(comp.code)
        return FAMILY_ORDER.get(p["family"], 9) if p else 9

    def _component_desc(self, item) -> str:
        p = self.cat.get_product(item["product_code"])
        return p["desc_en"] if p else (item["description"] or item["product_code"])

    def _product_image(self, code: str) -> str | None:
        p = self.cat.get_product(code)
        return self.cat.image_path(p["image"]) if p else None

    # ── modo tarifa: una serie entera a neto ──────────────────────────────
    def _expand_tarifa(self, req: QuoteRequest) -> list[RequestedLine]:
        out: list[RequestedLine] = []
        for rl in req.lines:
            series = self.resolver.match_series(rl.series)
            if rl.code or not series:
                out.append(rl)
                continue
            finish = self.resolver.match_finish(rl.finish)
            sql, args = "SELECT set_code FROM sets WHERE series = ?", [series]
            if finish:
                sql += " AND finish_code = ?"; args.append(finish)
            codes = [r[0] for r in self.cat.q(sql + " ORDER BY size_cm, set_type", *args)]
            if not codes:  # serie sin sets: todas sus piezas
                sql = sql.replace("set_code FROM sets", "DISTINCT code FROM products")
                codes = [r[0] for r in self.cat.q(sql + " ORDER BY family, size_cm", *args)]
            out += [RequestedLine(code=c, qty=1) for c in codes] or [rl]
        return out

    # ── compatibilidad mueble ↔ lavabo ────────────────────────────────────
    def _compat_warnings(self, lines: list[QuoteLine]) -> list[str]:
        """Solo para piezas sueltas: los sets del folleto ya son compatibles."""
        units, basins = [], []
        for l in lines:
            if l.is_set:
                continue
            p = self.cat.get_product(l.code)
            if p and p["family"] == "mueble":
                units.append(p)
            elif p and p["family"] == "lavabo":
                basins.append(p)
        if not units or not basins:
            return []
        warnings = []
        for u in units:
            if not any(self.compatible(u, b) for b in basins):
                warnings.append(
                    f"⚠️ El mueble {u['code']} ({u['desc_en']}) no tiene un lavabo compatible en la "
                    "cotización (medida distinta y nunca aparecen juntos en un set).")
        for b in basins:
            if not any(self.compatible(u, b) for u in units):
                warnings.append(f"⚠️ El lavabo {b['code']} ({b['desc_en']}) no encaja con ningún mueble.")
        return warnings

    def compatible(self, unit, basin) -> bool:
        if self._paired_in_set(unit["code"], basin["code"]):
            return True
        if unit["size_cm"] and basin["size_cm"]:
            return abs(int(unit["size_cm"]) - int(basin["size_cm"])) <= SIZE_TOLERANCE_CM
        return False

    def _paired_in_set(self, a: str, b: str) -> bool:
        return bool(self.cat.q(
            "SELECT 1 FROM set_items x JOIN set_items y ON x.set_code = y.set_code "
            "WHERE x.product_code = ? AND y.product_code = ? LIMIT 1", a, b))

