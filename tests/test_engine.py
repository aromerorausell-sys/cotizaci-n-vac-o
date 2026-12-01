"""Resolver + motor sobre el catálogo sintético de la demo."""
import pytest

from core.models import QuoteRequest, RequestedLine


def req(*lines, discounts=(40, 24), mode="folleto"):
    return QuoteRequest(mode=mode, discounts=list(discounts), lines=list(lines))


def test_set_resolves_with_spanish_finish(engine):
    q, issues = engine.build(req(RequestedLine(series="aria", item_type="set", set_type="completo",
                                               size_cm=80, finish="roble claro")))
    assert not issues
    line = q.lines[0]
    assert line.is_set and line.series == "ARIA" and line.finish == "Light Oak"
    assert len(line.components) == 4             # mueble + lavabo + espejo + luz
    assert line.image and line.components[0].image


def test_typo_in_series_is_tolerated(engine):
    q, issues = engine.build(req(RequestedLine(series="Nubee", item_type="mueble", size_cm=80,
                                               finish="Matt White")))
    assert not issues and q.lines[0].series == "NUBE"


def test_ambiguous_returns_options_not_guess(engine):
    q, issues = engine.build(req(RequestedLine(series="DUNA", item_type="set", size_cm=60)))
    assert not q.lines
    assert len(issues) == 1 and len(issues[0].candidates) > 1


def test_choice_resolves_ambiguity(engine):
    r = req(RequestedLine(series="DUNA", item_type="set", size_cm=60))
    _, issues = engine.build(r)
    chosen = issues[0].candidates[0].code
    q, issues = engine.build(r, choices={0: chosen})
    assert not issues and q.lines[0].code == chosen


def test_unknown_code_is_clear_error(engine):
    q, issues = engine.build(req(RequestedLine(code="DS-0000")))
    assert not q.lines and "no existe" in issues[0].message


def test_unknown_finish_is_not_guessed(engine):
    _, issues = engine.build(req(RequestedLine(series="ARIA", item_type="mueble", size_cm=60,
                                               finish="fucsia")))
    assert issues and "acabado" in issues[0].message


def test_totals_use_rounded_nets(engine, catalog):
    s = catalog.q("SELECT set_code, rrp FROM sets LIMIT 1")[0]
    q, _ = engine.build(req(RequestedLine(code=s["set_code"], qty=3)))
    l = q.lines[0]
    assert l.net_unit == round(s["rrp"] * 0.6 * 0.76 + 1e-9, 2)
    assert l.net_total == round(l.net_unit * 3, 2)
    assert q.total_net == l.net_total


def test_incompatible_pieces_warn(engine):
    q, _ = engine.build(req(
        RequestedLine(series="ARIA", item_type="mueble", size_cm=60, finish="LO1"),
        RequestedLine(series="VELA", item_type="lavabo", size_cm=100), mode="catalogo"))
    assert any("compatible" in w for w in q.warnings)


def test_compatible_pieces_no_warning(engine):
    q, _ = engine.build(req(
        RequestedLine(series="ARIA", item_type="mueble", size_cm=80, finish="LO1"),
        RequestedLine(series="LUMO", item_type="lavabo", size_cm=80), mode="catalogo"))
    assert not any("compatible" in w or "encaja" in w for w in q.warnings)


def test_tarifa_mode_lists_whole_series(engine, catalog):
    q, issues = engine.build(req(RequestedLine(series="BRISA"), mode="tarifa"))
    n = catalog.q("SELECT COUNT(*) FROM sets WHERE series='BRISA'")[0][0]
    assert not issues and len(q.lines) == n


def test_high_discount_warns(engine):
    q, _ = engine.build(req(RequestedLine(code="DS-5001"), discounts=(40, 35)))
    assert any("supera" in w for w in q.warnings)
