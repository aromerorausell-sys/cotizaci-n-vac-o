"""Prueba de humo de la app completa (sin navegador) con el email de ejemplo."""
import pytest

from core.config import ROOT

st_testing = pytest.importorskip("streamlit.testing.v1")


def test_full_flow(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_MODE", "demo")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setattr("core.config.HISTORY_PATH", tmp_path / "h.db")  # no ensucia data/demo
    at = st_testing.AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.run()
    at.button[0].click().run()                      # cargar ejemplo
    interp = next(b for b in at.button if b.label == "Interpretar")
    interp.click().run()
    assert not at.exception
    labels = [b.label for b in at.button]
    assert "Generar Excel y PDF" in labels
    assert any("Total neto" == m.label for m in at.metric)
    next(b for b in at.button if b.label == "Generar Excel y PDF").click().run()
    assert not at.exception
    assert any("Quote 1 Bagno Uno" in s.value for s in at.success)
    assert (tmp_path / "h.db").exists()
