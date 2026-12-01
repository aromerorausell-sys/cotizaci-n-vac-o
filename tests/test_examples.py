"""Regenera, con el catálogo de la demo, cotizaciones con la MISMA ESTRUCTURA que las
cotizaciones reales del comercial
y comprueba que no falta nada: códigos, componentes, fotos, textos, totales y netos.

Los mismos casos con datos reales están en tests/test_real_examples.py (datos privados).
"""
from decimal import Decimal

import pytest

from core.models import QuoteRequest, RequestedLine as L
from core.pricing import net_unit
from core.render_pdf import render_pdf
from core.render_xlsx import render_xlsx
from tests.helpers import header, sheet, values

CUSTOMER_COLS = ["Nº", "PICTURE", "CODE", "SERIES", "DESCRIPTION", "FINISH", "UNITS",
                 "NET PRICE", "NET TOTAL", "FEATURES"]


def build(engine, catalog, **req):
    q, issues = engine.build(QuoteRequest(client_name="Test", country="Portugal", **req))
    assert not issues, [i.message for i in issues]
    q.quote_no = "99"
    xlsx = render_xlsx(q, catalog)
    assert render_pdf(q, catalog).startswith(b"%PDF")
    return q, sheet(xlsx)


def expected_net(rrp, discounts, qty=1):
    return float(net_unit(rrp, discounts) * qty)


def test_example_a_sets_with_components_and_special_prices(engine, catalog):
    """Ejemplo A: título de promo, sets con sus componentes debajo y lavabos a precio especial."""
    sets = catalog.q("SELECT set_code FROM sets WHERE series='ARIA' AND set_type='MLV+LAV' "
                     "AND finish_code='LO1' ORDER BY size_cm")
    lines = [L(code=r[0]) for r in sets] + [L(code="DM-10069", net_price=33.34),
                                            L(code="DM-10070", net_price=17.4)]
    q, ws = build(engine, catalog, title="PROMO ARIA + WASHBASINS", discounts=[40, 24], lines=lines)
    vals = values(ws)
    assert "PROMO ARIA + WASHBASINS" in vals
    assert header(ws) == CUSTOMER_COLS
    for line in q.lines[:3]:  # cada set con sus componentes (código + descripción) debajo
        assert line.is_set and len(line.components) == 2
        for c in line.components:
            assert c.code in vals and c.description.strip() in [str(v).strip() for v in vals]
    assert [l.net_unit for l in q.lines[3:]] == [33.34, 17.4]       # precio especial respetado
    assert len(ws._images) == 3 * 3 + 2                              # foto en sets, componentes y piezas


def test_compositions_with_totals(engine, catalog):
    """Composiciones: mueble + lavabo + espejo por medida, con TOTAL por composición."""
    lines = []
    for g, size in enumerate((60, 80, 100), start=1):
        lines += [L(series="ARIA", item_type="mueble", size_cm=size, finish="MW3", group=str(g)),
                  L(series="LUMO", item_type="lavabo", size_cm=size, group=str(g)),
                  L(series="LINEA", item_type="espejo", size_cm=size, group=str(g))]
    q, ws = build(engine, catalog, discounts=[40, 20, 10], lines=lines)
    totals = q.group_totals()
    assert list(totals) == ["1", "2", "3"]
    for g, total in totals.items():
        assert total == round(sum(l.net_total for l in q.lines if l.group == g), 2)
        assert total in values(ws)
    assert "TOTAL COMPOSITION 1" in values(ws)
    assert not any("compatible" in w for w in q.warnings)  # mismas medidas: encajan
    for l in q.lines:
        assert l.net_unit == expected_net(l.rrp, [40, 20, 10])


def test_example_b_complete_sets_and_features(engine, catalog):
    """Ejemplo B: sets completos de dos series con el texto comercial de cada serie."""
    lines = [L(series=s, item_type="set", set_type="COMPLETO", size_cm=size, finish=f)
             for s, f in (("ARIA", "LO1"), ("BRISA", "MW3")) for size in (60, 80)]
    q, ws = build(engine, catalog, discounts=[40, 22], lines=lines)
    vals = values(ws)
    for s in ("ARIA", "BRISA"):
        assert catalog.series_features(s) in vals                      # FEATURES por serie
    assert all(len(l.components) == 4 for l in q.lines)              # mueble+lavabo+espejo+luz


def test_example_c_line_discounts_manual_lines_and_totals(engine, catalog):
    """Ejemplo C: dto. distinto por línea, cantidades, pieza fuera de tarifa y TOTAL por bloque."""
    lines = [L(code="XX-001", description="UNIT 80 SPECIAL CONFIG", net_price=138.18, group="1"),
             L(code="DM-10070", net_price=47, group="1"),
             L(code="DM-10083", net_price=95, group="1"),
             L(code="DM-10005", qty=2, group="2"),
             L(code="DM-10092", qty=2, group="2", line_discounts=[40, 30])]
    q, ws = build(engine, catalog, discounts=[40, 25], lines=lines)
    assert q.lines[0].manual and any("manual" in w for w in q.warnings)
    assert q.group_totals()["1"] == 280.18
    unit, light = q.lines[3], q.lines[4]
    assert unit.net_total == expected_net(unit.rrp, [40, 25], 2)
    assert light.net_total == expected_net(light.rrp, [40, 30], 2)
    assert "UNIT 80 SPECIAL CONFIG" in values(ws)


def test_unknown_code_without_price_is_rejected(engine):
    """Una pieza fuera de tarifa sin descripción ni precio NO entra: nunca se inventa."""
    _, issues = engine.build(QuoteRequest(discounts=[40], lines=[L(code="XX-002")]))
    assert issues and "Neto fijo" in issues[0].message


def test_export_price_list_like_tarifa(engine, catalog):
    """Tarifa de exportación: PVP, −40 %, Dto. y Neto, sin totales."""
    q, ws = build(engine, catalog, mode="tarifa", discounts=[40, 32], lines=[L(series="ARIA")])
    cols = header(ws)
    assert cols[6:10] == ["RRP", "PRICE −40%", "DISC.", "NET PRICE"]
    assert "TOTAL NET" not in values(ws)
    n = catalog.q("SELECT COUNT(*) FROM sets WHERE series='ARIA'")[0][0]
    assert len(q.lines) == n
    for l in q.lines:
        assert Decimal(str(l.net_unit)) == net_unit(l.rrp, [40, 32])


def test_customer_quote_never_shows_rrp(engine, catalog):
    """Al cliente solo se le enseña el neto (como en todas las cotizaciones reales)."""
    q, ws = build(engine, catalog, discounts=[40, 24], lines=[L(code="DS-5001")])
    assert "RRP" not in header(ws) and "DISC." not in header(ws)
    assert q.lines[0].rrp not in values(ws)


def test_features_style_full_quote(engine, catalog):
    """Cotización completa: foto, serie, descripción, unidades, neto y texto comercial en cada fila."""
    lines = [L(code=r[0], qty=2) for r in catalog.q(
        "SELECT set_code FROM sets WHERE set_type='BASIC' GROUP BY series ORDER BY series")]
    q, ws = build(engine, catalog, discounts=[40, 20, 10], lines=lines)
    vals = values(ws)
    assert len({l.series for l in q.lines}) == 5
    for l in q.lines:
        assert l.image and l.features and l.features in vals
        assert l.net_total == expected_net(l.rrp, [40, 20, 10], 2)
    assert q.total_net in vals
