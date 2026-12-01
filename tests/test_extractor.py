"""Parser de respaldo (sin IA): debe cubrir los formatos habituales del comercial."""
import pytest

from core.extractor import extract, extract_with_rules


def test_spanish_note_two_sizes(catalog):
    r = extract_with_rules("Set completo Aria 60 y 80 roble claro, -40 -24\nCliente: Bagno Uno", catalog)
    assert r.discounts == [40, 24] and r.client_name == "Bagno Uno"
    assert [(l.series, l.size_cm, l.set_type) for l in r.lines] == [("ARIA", 60, "completo"), ("ARIA", 80, "completo")]


def test_english_email_two_items(catalog):
    r = extract_with_rules("Please quote 2x Nube vanity 100 matt white and LUMO washbasin 100. "
                           "Discount 40+20", catalog)
    assert r.discounts == [40, 20] and r.mode == "catalogo"
    assert [(l.series, l.item_type, l.qty) for l in r.lines] == [("NUBE", "mueble", 2), ("LUMO", "lavabo", 2)]  # misma composición


def test_codes_are_not_discounts(catalog):
    r = extract_with_rules("DS-5001 x3; DM-10002 2 units", catalog)
    assert r.discounts == []
    assert [(l.code, l.qty) for l in r.lines] == [("DS-5001", 3), ("DM-10002", 2)]


def test_price_list_mode(catalog):
    r = extract_with_rules("Necesito la tarifa de la serie Brisa a -40 -22", catalog)
    assert r.mode == "tarifa" and r.lines[0].series == "BRISA"


def test_nothing_found_asks_question(catalog):
    r = extract_with_rules("Hola, ¿qué tal?", catalog)
    assert not r.lines and r.clarification_question


def test_default_discount_is_40(catalog, monkeypatch):
    monkeypatch.setattr("core.config.ANTHROPIC_API_KEY", "")
    req, used = extract("Aria 60 nogal set", catalog)
    assert used == "reglas" and req.discounts == [40.0]


@pytest.mark.parametrize("text, expected", [
    ("-40 -24", [40, 24]), ("−40% −20% −10%", [40, 20, 10]),
    ("40/24", [40, 24]), ("dto 40+22,5", [40, 22.5]),
])
def test_discount_formats(catalog, text, expected):
    assert extract_with_rules(f"Aria 60 {text}", catalog).discounts == expected


def test_end_to_end_with_engine(catalog, engine):
    r = extract_with_rules("Set completo Aria 80 roble claro -40 -24", catalog)
    q, issues = engine.build(r)
    assert not issues and q.lines[0].net_unit == round(q.lines[0].rrp * 0.456 + 1e-9, 2)


@pytest.mark.parametrize("text, expected", [
    ("- 2x Nube vanity 100\n- Aria 60", []),           # viñetas y cantidades no son descuentos
    ("- Aria 60 cm\n- Aria 80 cm", []),
    ("Aria 60. Discount: 40%", [40]),
    ("Aria 60\ndescuento 40 y 22", [40, 22]),
    ("- 2x Nube 100\nUsual discount -40 -24.", [40, 24]),
])
def test_discounts_not_confused(catalog, text, expected):
    assert extract_with_rules(text, catalog).discounts == expected


def test_loose_pieces_in_one_sentence_form_a_composition(catalog):
    r = extract_with_rules("Nube vanity 100 matt white + Vela washbasin 100 + Aura mirror 100\n"
                           "Aria vanity 60 light oak", catalog)
    assert [l.group for l in r.lines] == ["1", "1", "1", None]


def test_composition_quantity_applies_to_all_pieces(catalog):
    r = extract_with_rules("2x Nube vanity 100 matt white with Vela washbasin 100", catalog)
    assert [(l.series, l.qty, l.group) for l in r.lines] == [("NUBE", 2, "1"), ("VELA", 2, "1")]


def test_qty_before_piece_word(catalog):
    req = extract_with_rules("2 conjuntos Aria 80\n3 lavabos Nube 60", catalog)
    assert [l.qty for l in req.lines] == [2, 3]
    assert req.lines[0].item_type == "set" and req.lines[1].item_type == "lavabo"


def test_pieces_in_one_line_become_one_composition(catalog):
    req = extract_with_rules("2x Nube mueble 60 + lavabo 60 + espejo", catalog)
    assert [l.item_type for l in req.lines] == ["mueble", "lavabo", "espejo"]
    assert {l.size_cm for l in req.lines} == {60}  # el espejo hereda la medida
    assert {l.qty for l in req.lines} == {2} and len({l.group for l in req.lines}) == 1


def test_light_oak_finish_is_not_a_light(catalog):
    req = extract_with_rules("Aria mueble 80 light oak", catalog)
    assert req.lines[0].item_type == "mueble" and req.lines[0].finish == "Light Oak"


def test_common_basin_and_mirror_found_through_series_sets(engine, catalog):
    """Lavabo y espejo de series comunes: se encuentran por los sets de la serie, con ±2 cm."""
    req = extract_with_rules("Nube mueble 60 light oak + lavabo 60 + espejo", catalog)
    quote, issues = engine.build(req)
    assert not issues and [l.code[:3] for l in quote.lines] == ["DM-"] * 3
    assert quote.lines[0].finish == "Light Oak" and not quote.warnings[1:]


def test_size_before_vanity_is_not_a_quantity(catalog):
    req = extract_with_rules("2x Nube 60 vanity unit + washbasin 60", catalog)
    assert req.lines[0].size_cm == 60 and {l.qty for l in req.lines} == {2}


def test_type_word_before_other_series_goes_with_it(catalog):
    req = extract_with_rules("Nube mueble 60 + mirror Aura 60", catalog)
    assert [(l.series, l.item_type) for l in req.lines] == [("NUBE", "mueble"), ("AURA", "espejo")]


def test_basin_model_inside_a_set_is_a_detail_not_a_line(catalog):
    req = extract_with_rules("3 sets Aria complete 80 with Lumo basin", catalog)
    assert len(req.lines) == 1 and req.lines[0].series == "ARIA" and req.lines[0].item_type == "set"
