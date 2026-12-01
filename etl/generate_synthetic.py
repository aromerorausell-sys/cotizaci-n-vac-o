"""Genera el catálogo SINTÉTICO de la demo (data/demo).

Todo es inventado: marca, series, códigos (DM-/DS-), precios e imágenes.
Mismo esquema que la versión real, así la demo pública usa el mismo código.

Uso:  python -m etl.generate_synthetic
"""
from __future__ import annotations

import csv
import random
from pathlib import Path

from PIL import Image, ImageDraw

from core.catalog import build_db

OUT = Path(__file__).resolve().parent.parent / "data" / "demo"
random.seed(18)  # reproducible: mismos precios en cada ejecución

FINISHES = [  # code, EN, ES, color
    ("LO1", "Light Oak", "Roble Claro", "#C8A27A"),
    ("WN2", "Walnut", "Nogal", "#6B4A33"),
    ("MW3", "Matt White", "Blanco Mate", "#F2F2EE"),
    ("SG4", "Stone Grey", "Gris Piedra", "#8F8D88"),
    ("SV5", "Sage Green", "Verde Salvia", "#9CAF88"),
    ("MB6", "Matt Black", "Negro Mate", "#2B2B2B"),
]
FIN = {f[0]: f for f in FINISHES}

# serie: (medidas, cajones, multiplicador de precio, acabados, lavabo por defecto, texto comercial)
SERIES = {
    "ARIA": ([60, 80, 100], 2, 1.00, ["LO1", "WN2", "MW3", "SG4"], "LUMO",
             "Wall-hung unit with 2 soft-close drawers. 16 mm moisture-resistant board, matt lacquer finish."),
    "NUBE": ([60, 80, 100, 120], 1, 1.15, ["MW3", "SG4", "SV5", "LO1"], "VELA",
             "Minimalist unit with 1 large drawer and push-to-open system. Rounded edges."),
    "DUNA": ([60, 70, 80, 100], 2, 1.30, ["WN2", "LO1", "MB6", "SG4"], "ONDA",
             "Real wood-texture veneer, 2 full-extension drawers with integrated handle."),
    "BRISA": ([60, 80, 100], 3, 0.90, ["MW3", "LO1", "SV5", "MB6"], "LUMO",
              "Compact 3-drawer unit, ideal for small bathrooms. Anti-fingerprint finish."),
    "CORAL": ([60, 80, 100], 2, 1.45, ["SV5", "MB6", "WN2", "MW3"], "PLATA",
              "Premium fluted front with 2 drawers and aluminium profile. Floor or wall installation."),
}
UNIT_BASE = {60: 240, 70: 262, 80: 285, 100: 330, 120: 395}

WASHBASINS = {  # modelo: (medidas, precio base 60, material)
    "LUMO": ([60, 80, 100], 92, "ceramic"),
    "VELA": ([60, 80, 100, 120], 105, "ceramic"),
    "ONDA": ([60, 70, 80, 100], 128, "solid surface"),
    "PLATA": ([60, 80, 100], 149, "ceramic, thin edge"),
}
MIRRORS = {"AURA": (True, 150), "LINEA": (False, 70), "ORBE": (False, 95)}
LIGHTS = {"ARC": 85, "SPOT": 120}

SET_TYPES = {  # tipo: (incluye espejo, incluye luminaria, descuento promo vs suma)
    "MLV+LAV": (False, False, 0.88),
    "BASIC": (True, False, 0.86),
    "COMPLETO": (True, True, 0.84),
}
SET_MIRROR = {"ARIA": "LINEA", "NUBE": "AURA", "DUNA": "ORBE", "BRISA": "LINEA", "CORAL": "AURA"}


# ── dibujos sencillos (sin fotos reales) ─────────────────────────────────────
def _canvas():
    return Image.new("RGB", (240, 240), "#FFFFFF")


def _unit(d: ImageDraw.ImageDraw, color: str, drawers: int, x0=40, y0=120, w=160, h=80):
    d.rectangle([x0, y0, x0 + w, y0 + h], fill=color, outline="#444444", width=2)
    for i in range(1, drawers):
        y = y0 + h * i / drawers
        d.line([x0 + 4, y, x0 + w - 4, y], fill="#444444", width=2)
    for i in range(drawers):
        y = y0 + h * (i + 0.5) / drawers
        d.line([x0 + w / 2 - 15, y, x0 + w / 2 + 15, y], fill="#BBBBBB", width=3)


def _basin(d, x0=34, y0=104, w=172):
    d.rounded_rectangle([x0, y0, x0 + w, y0 + 16], radius=6, fill="#FAFAFA", outline="#888888", width=2)
    d.rectangle([x0 + w / 2 - 3, y0 - 14, x0 + w / 2 + 3, y0], fill="#9A9A9A")


def _mirror(d, model, x0=60, y0=20, w=120, h=72):
    if model == "ORBE":
        d.ellipse([x0 + 20, y0, x0 + w - 20, y0 + h + 6], fill="#DCEBF2", outline="#777777", width=2)
    else:
        d.rectangle([x0, y0, x0 + w, y0 + h], fill="#DCEBF2", outline="#777777", width=2)
        if model == "AURA":
            d.rectangle([x0 + 6, y0 + 6, x0 + w - 6, y0 + h - 6], outline="#FFE9A8", width=3)


def _light(d, x0=80, y0=10):
    d.rectangle([x0, y0, x0 + 80, y0 + 6], fill="#333333")
    d.rectangle([x0 + 10, y0 + 6, x0 + 70, y0 + 9], fill="#FFE9A8")


def draw_image(path: Path, kind: str, **kw) -> None:
    img = _canvas()
    d = ImageDraw.Draw(img)
    if kind == "unit":
        _unit(d, kw["color"], kw["drawers"], y0=90, h=100)
    elif kind == "basin":
        d.ellipse([50, 90, 190, 150], fill="#FAFAFA", outline="#888888", width=3)
        d.ellipse([90, 105, 150, 135], fill="#E8E8E8", outline="#AAAAAA", width=2)
    elif kind == "mirror":
        _mirror(d, kw["model"], x0=50, y0=40, w=140, h=150)
    elif kind == "light":
        _light(d, x0=50, y0=110)
    elif kind == "set":
        _unit(d, kw["color"], kw["drawers"])
        _basin(d)
        if kw.get("mirror"):
            _mirror(d, kw["mirror"])
        if kw.get("light"):
            _light(d)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, optimize=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    products, sets, items = [], [], []
    seq = iter(range(10001, 99999))
    ean = iter(range(2000000000001, 2999999999999, 7))  # rango ficticio
    by_key: dict[tuple, dict] = {}

    def add_product(series, family, size, finish, desc_en, desc_es, rrp, img_kind, **img_kw):
        code = f"DM-{next(seq)}"
        rel = f"images/{code}.png"
        draw_image(OUT / rel, img_kind, **img_kw)
        p = dict(code=code, catalog="general", series=series, family=family,
                 size_cm=size or "", finish_code=finish, desc_es=desc_es, desc_en=desc_en,
                 rrp=rrp, ean=str(next(ean)), image=rel)
        products.append(p)
        by_key[(series, family, size, finish)] = p
        return p

    # Muebles
    for s, (sizes, drw, mult, fins, _, _) in SERIES.items():
        for size in sizes:
            for f in fins:
                rrp = round(UNIT_BASE[size] * mult + random.choice([0, 4, 9]))
                add_product(s, "mueble", size, f,
                            f"UNIT {size} {s} {drw}DR {FIN[f][1].upper()}",
                            f"MUEBLE {size} {s} {drw}C {FIN[f][2].upper()}",
                            rrp, "unit", color=FIN[f][3], drawers=drw)
    # Lavabos (blanco brillo, sin acabado)
    for m, (sizes, base, mat) in WASHBASINS.items():
        for size in sizes:
            rrp = round(base * (1 + (size - 60) / 120))
            add_product(m, "lavabo", size, "", f"WASHBASIN {size + 1} {m} {mat.upper()} WHITE",
                        f"LAVABO {size + 1} {m} BLANCO", rrp, "basin")
    # Espejos
    for m, (led, base) in MIRRORS.items():
        for size in [60, 80, 100]:
            rrp = round(base * (1 + (size - 60) / 100))
            led_txt = " LED" if led else ""
            add_product(m, "espejo", size, "", f"MIRROR {size} {m}{led_txt}",
                        f"ESPEJO {size} {m}{led_txt}", rrp, "mirror", model=m)
    # Luminarias
    for m, rrp in LIGHTS.items():
        add_product(m, "luminaria", None, "", f"LED LIGHT {m} 30 CHROME",
                    f"APLIQUE LED {m} 30 CROMO", rrp, "light")

    # Sets de folleto: 2 primeros acabados de cada serie × medidas × 3 tipos
    set_seq = iter(range(5001, 9999))
    for s, (sizes, drw, _, fins, basin, _) in SERIES.items():
        for size in sizes:
            for f in fins[:2]:
                for st, (with_mirror, with_light, k) in SET_TYPES.items():
                    parts = [by_key[(s, "mueble", size, f)], by_key[(basin, "lavabo", size, "")]]
                    mirror = SET_MIRROR[s] if with_mirror else None
                    if mirror:
                        parts.append(by_key[(mirror, "espejo", max(m for m in (60, 80, 100) if m <= size), "")])
                    if with_light:
                        parts.append(by_key[("ARC", "luminaria", None, "")])
                    code = f"DS-{next(set_seq)}"
                    rel = f"images/{code}.png"
                    draw_image(OUT / rel, "set", color=FIN[f][3], drawers=drw,
                               mirror=mirror, light=with_light)
                    rrp = round(sum(p["rrp"] for p in parts) * k)
                    sets.append(dict(
                        set_code=code, set_type=st, series=s, size_cm=size, finish_code=f,
                        desc_es=f"SET {st} {size} {s} {FIN[f][2].upper()}",
                        desc_en=f"SET {st.replace('COMPLETO', 'COMPLETE')} {size} {s} {FIN[f][1].upper()}",
                        rrp=rrp, image=rel))
                    for p in parts:
                        items.append(dict(set_code=code, product_code=p["code"], qty=1,
                                          description=p["desc_en"]))

    series_rows = [dict(series=s, features_en=v[5]) for s, v in SERIES.items()]
    finishes_rows = [dict(finish_code=c, name_en=en, name_es=es, hex=h) for c, en, es, h in FINISHES]
    for name, rows in [("products", products), ("sets", sets), ("set_items", items),
                       ("series", series_rows), ("finishes", finishes_rows)]:
        with (OUT / f"{name}.csv").open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    build_db(OUT)
    print(f"Demo generada en {OUT}: {len(products)} productos, {len(sets)} sets")


if __name__ == "__main__":
    main()
