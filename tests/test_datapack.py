"""Tarifas cifradas: se descifran con la clave correcta y fallan con mensaje claro."""
import io
import zipfile

import pytest

from core import datapack


def _zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_roundtrip(tmp_path):
    blob, key = datapack.encrypt(_zip({"products.csv": "code\n", "images/a.jpg": "x"}))
    datapack.extract(datapack.decrypt(blob, key), tmp_path)
    assert (tmp_path / "products.csv").read_text() == "code\n" and (tmp_path / "images/a.jpg").exists()


def test_wrong_key():
    blob, _ = datapack.encrypt(b"zip")
    _, other = datapack.encrypt(b"zip")
    with pytest.raises(datapack.DataPackError, match="clave"):
        datapack.decrypt(blob, other)


def test_no_paths_outside_data_dir(tmp_path):
    with pytest.raises(datapack.DataPackError, match="ruta"):
        datapack.extract(_zip({"../evil.txt": "x"}), tmp_path / "data")


def test_drive_share_link_to_direct():
    url = "https://drive.google.com/file/d/AbC-123_x/view?usp=sharing"
    assert datapack.direct_url(url) == ("https://drive.usercontent.google.com/download?id=AbC-123_x"
                                      "&export=download&confirm=t")


def test_demo_mode_never_downloads(tmp_path):
    assert datapack.ensure(tmp_path) is False  # los tests corren en modo demo


def test_ensure_downloads_and_extracts_once(tmp_path, monkeypatch):
    blob, key = datapack.encrypt(_zip({"products.csv": "code\n"}))
    calls = []
    monkeypatch.setattr(datapack.config, "DATA_MODE", "real")
    monkeypatch.setattr(datapack.config, "DATA_URL", "https://example.invalid/tarifas.enc")
    monkeypatch.setattr(datapack.config, "DATA_KEY", key)
    monkeypatch.setattr(datapack, "download", lambda url: calls.append(url) or blob)
    assert datapack.ensure(tmp_path) is True and (tmp_path / "products.csv").exists()
    assert datapack.ensure(tmp_path) is False and len(calls) == 1  # ya está en disco


def test_ensure_without_secrets_explains(tmp_path, monkeypatch):
    monkeypatch.setattr(datapack.config, "DATA_MODE", "real")
    monkeypatch.setattr(datapack.config, "DATA_URL", "")
    with pytest.raises(datapack.DataPackError, match="DATA_URL"):
        datapack.ensure(tmp_path)
