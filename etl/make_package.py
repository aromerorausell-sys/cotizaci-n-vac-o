"""Crea el paquete para instalar el cotizador en el portátil del comercial.

El zip lleva el código (lo que está en Git), los datos reales de `data/real`
(que NUNCA van a Git) y un `.env` listo en modo real. Se copia al portátil,
se descomprime y se abre con doble clic en `iniciar_windows.bat` o `iniciar_mac.command`.

Uso:  python -m etl.make_package salida/Cotizador.zip
El zip contiene datos privados: no lo subas a GitHub ni lo compartas.
"""
from __future__ import annotations

import argparse
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DATA = {"golden_cases.json", "history.db", "catalog.tmp"}  # tests privados e historial local
EXECUTABLE = {"iniciar_mac.command"}

ENV = """# Configuración del cotizador. Este archivo es privado.
DATA_MODE=real

# Clave de Claude (console.anthropic.com > API Keys). Vacío = funciona con el lector de respaldo.
ANTHROPIC_API_KEY={key}

# Contraseña al abrir la app. En el portátil no hace falta (solo se abre en este ordenador).
APP_PASSWORD=

# Cabecera y pie de la cotización
COMPANY_NAME=
COMPANY_FOOTER=
"""

LEEME = """COTIZADOR · instrucciones

1. Si no tienes Python: instálalo desde https://www.python.org/downloads/
   (en Windows marca la casilla "Add python.exe to PATH").
2. Doble clic en:
     - Windows: iniciar_windows.bat
     - Mac: iniciar_mac.command (la primera vez: clic derecho > Abrir > Abrir)
   La primera vez tarda unos minutos en instalar. Después abre en segundos.
3. Se abre el navegador con el cotizador. No cierres la ventana negra mientras lo uses.

Las tarifas y fotos están en la carpeta data/real y no salen de este ordenador.
El historial de cotizaciones se guarda en data/real/history.db.
"""


def git_files() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True)
    return [f for f in out.stdout.splitlines() if not f.startswith(("tests/", "data/demo/"))]


def build(dest: Path, data_dir: Path, api_key: str = "") -> int:
    if not (data_dir / "products.csv").exists():
        raise SystemExit(f"No hay datos reales en {data_dir}. Ejecuta antes etl.load_tarifas.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        def add(path: Path, arc: str):
            nonlocal n
            info = zipfile.ZipInfo.from_file(path, f"Cotizador/{arc}")
            info.compress_type = zipfile.ZIP_DEFLATED
            mode = 0o755 if Path(arc).name in EXECUTABLE else 0o644
            info.external_attr = (0o100000 | mode) << 16  # el .command se puede abrir con doble clic
            z.writestr(info, path.read_bytes())
            n += 1

        for f in git_files():
            add(ROOT / f, f)
        for p in sorted(data_dir.rglob("*")):
            if p.is_file() and p.name not in SKIP_DATA:
                add(p, f"data/real/{p.relative_to(data_dir).as_posix()}")
        z.writestr("Cotizador/.env", ENV.format(key=api_key))
        z.writestr("Cotizador/LEEME.txt", LEEME)
    return n


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dest", type=Path)
    ap.add_argument("--data", type=Path, default=ROOT / "data" / "real")
    args = ap.parse_args(argv)
    n = build(args.dest, args.data)
    print(f"Paquete creado: {args.dest} ({n} archivos, {args.dest.stat().st_size / 1e6:.1f} MB). "
          "Contiene datos privados: no lo subas a GitHub.")


if __name__ == "__main__":
    main()
