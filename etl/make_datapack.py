"""Empaqueta y cifra las tarifas reales para la app en la nube.

Uso:  python -m etl.make_datapack salida/
Crea `tarifas.enc` (cifrado: se puede subir a Google Drive) y `CLAVE.txt`
(la clave para DATA_KEY en los Secrets de Streamlit). La clave NUNCA va a GitHub
ni junto al fichero cifrado.
"""
from __future__ import annotations

import argparse
import io
import zipfile
from pathlib import Path

from core.datapack import encrypt

ROOT = Path(__file__).resolve().parent.parent
SKIP = {"golden_cases.json", "history.db", "catalog.db", "catalog.tmp", "images_review.csv"}


def build(data_dir: Path) -> bytes:
    if not (data_dir / "products.csv").exists():
        raise SystemExit(f"No hay datos en {data_dir}. Ejecuta antes etl.load_tarifas.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(data_dir.rglob("*")):
            if p.is_file() and p.name not in SKIP:
                z.write(p, p.relative_to(data_dir).as_posix())
    return buf.getvalue()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--data", type=Path, default=ROOT / "data" / "real")
    args = ap.parse_args(argv)
    blob, key = encrypt(build(args.data))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "tarifas.enc").write_bytes(blob)
    (args.out / "CLAVE.txt").write_text(key + "\n", encoding="utf-8")
    print(f"Creado {args.out / 'tarifas.enc'} ({len(blob) / 1e6:.1f} MB) y {args.out / 'CLAVE.txt'}.")


if __name__ == "__main__":
    main()
