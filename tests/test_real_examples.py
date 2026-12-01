"""Casos 'golden' sacados de las cotizaciones REALES del comercial.

Los datos (códigos y precios reales) NO están en el repositorio: viven en
data/real/golden_cases.json, que está en .gitignore. Sin ese fichero, el test se salta.
"""
import json

import pytest

from core.config import ROOT
from core.models import QuoteRequest, RequestedLine

REAL = ROOT / "data" / "real"
CASES = REAL / "golden_cases.json"
pytestmark = pytest.mark.skipif(not (CASES.exists() and (REAL / "products.csv").exists()),
                                reason="Datos reales no disponibles (privados)")


@pytest.fixture(scope="module")
def real_engine():
    from core.catalog import Catalog
    from core.engine import QuoteEngine
    return QuoteEngine(Catalog(REAL))


def _cases():
    return json.loads(CASES.read_text(encoding="utf-8")) if CASES.exists() else []


@pytest.mark.parametrize("case", _cases(), ids=lambda c: c["name"])
def test_real_quote(real_engine, case):
    req = QuoteRequest(discounts=case["discounts"], lines=[RequestedLine(**l) for l in case["lines"]])
    q, issues = real_engine.build(req)
    assert not issues, [i.message for i in issues]
    assert [l.net_total for l in q.lines] == case["expect_net_total"]
    for g, total in case.get("expect_group_totals", {}).items():
        assert q.group_totals()[g] == total
    for code, comps in case.get("expect_components", {}).items():
        line = next(l for l in q.lines if l.code == code)
        assert [c.code for c in line.components][:len(comps)] == comps
    for l in q.lines:  # toda línea del catálogo trae descripción en inglés
        assert l.description
