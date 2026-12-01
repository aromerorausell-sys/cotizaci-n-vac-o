"""Los ficheros de salida se generan, abren y cuadran con el motor."""
from io import BytesIO

from openpyxl import load_workbook

from core import history
from core.models import QuoteRequest, RequestedLine
from core.render_pdf import render_pdf
from core.render_xlsx import render_xlsx


def _quote(engine):
    req = QuoteRequest(client_name="Test Client", country="Italy", discounts=[40, 24], lines=[
        RequestedLine(series="ARIA", item_type="set", set_type="COMPLETO", size_cm=80, finish="LO1", qty=2),
        RequestedLine(series="AURA", item_type="espejo", size_cm=60)])
    q, issues = engine.build(req)
    assert not issues
    q.quote_no = "51"
    return q


def test_xlsx(engine, catalog):
    q = _quote(engine)
    wb = load_workbook(BytesIO(render_xlsx(q, catalog)))
    ws = wb.active
    values = [c.value for row in ws.iter_rows() for c in row if c.value is not None]
    assert "QUOTE Nº 51" in values and q.total_net in values
    assert len(ws._images) == 2 + 4  # 2 líneas + 4 componentes del set


def test_pdf(engine, catalog):
    pdf = render_pdf(_quote(engine), catalog)
    assert pdf.startswith(b"%PDF") and len(pdf) > 5000


def test_numbering_and_filename(engine, tmp_path):
    db = tmp_path / "h.db"
    assert history.next_quote_no(db) == 1
    q = _quote(engine)
    q.quote_no = "1"
    history.save(q, 300, db)
    assert history.next_quote_no(db) == 2
    assert history.filename(q).startswith("Quote 1 Test Client ARIA-AURA ")
