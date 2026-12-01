"""Asocia una imagen a cada código a partir de los catálogos PDF públicos.

Heurística (primera versión, se revisa a mano):
  1. En cada página se buscan las fotos grandes y los códigos (códigos de set y de producto).
  2. Cada código se asigna a la foto con la que más se solapa en horizontal
     (las tablas de códigos van debajo de su foto) y, a igualdad, a la más cercana.
  3. Se escribe images_review.csv para revisarlo y images_manual.csv (si existe)
     manda siempre sobre lo automático.

Las fotos se guardan a la resolución original del PDF: cuanto mejor el PDF
(versión "alta" en vez de "baja"), mejores las fotos.

Uso:  python -m etl.extract_images --data data/real catalogo1.pdf folleto.pdf
"""
from __future__ import annotations

import argparse
import csv
import re
from io import BytesIO
from pathlib import Path

from PIL import Image

from core.catalog import build_db

CODE_RE = re.compile(r"^(C\d{7}|\d{6})$")
MIN_SIDE_PT = 120   # descarta iconos de acabado y logos


def _overlap(a0, a1, b0, b1) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def extract(pdf: Path, data_dir: Path, known: set[str]) -> dict[str, tuple[str, int]]:
    import pymupdf

    out_dir = data_dir / "images" / "pdf"
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(pdf)
    mapping: dict[str, tuple[str, int]] = {}
    saved: dict[int, str] = {}
    for pno, page in enumerate(doc, start=1):
        photos = [i for i in page.get_image_info(xrefs=True)
                  if i["xref"] and (i["bbox"][2] - i["bbox"][0]) >= MIN_SIDE_PT
                  and (i["bbox"][3] - i["bbox"][1]) >= MIN_SIDE_PT]
        codes = [w for w in page.get_text("words") if CODE_RE.match(w[4]) and w[4] in known]
        if not photos or not codes:
            continue
        for w in codes:
            x0, y0, x1, y1, code = w[0], w[1], w[2], w[3], w[4]
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2

            def score(img):
                bx0, by0, bx1, by1 = img["bbox"]
                ov = _overlap(x0, x1, bx0, bx1) / max(x1 - x0, 1)
                dist = abs(cx - (bx0 + bx1) / 2) + abs(cy - (by0 + by1) / 2)
                return (ov, -dist)

            best = max(photos, key=score)
            xref = best["xref"]
            if xref not in saved:
                rel = _save_original(doc, xref, data_dir, f"images/pdf/{pdf.stem[:20]}_p{pno}_{xref}")
                if not rel:
                    continue
                saved[xref] = rel
            mapping.setdefault(code, (saved[xref], pno))  # primera aparición = la principal
    return mapping


def _save_original(doc, xref: int, data_dir: Path, stem: str) -> str | None:
    """Guarda la imagen TAL CUAL está dentro del PDF (máxima calidad posible, sin reescalar).
    Solo se recodifica si viene en CMYK o con transparencia, para que Excel la muestre bien."""
    try:
        info = doc.extract_image(xref)
    except Exception:  # imagen rara en el PDF: se salta, no rompe el proceso
        return None
    raw, ext = info["image"], info["ext"].lower()
    if ext in ("jpg", "jpeg", "png") and info.get("colorspace", 3) == 3 and not info.get("smask"):
        rel = f"{stem}.{'jpg' if ext == 'jpeg' else ext}"
        (data_dir / rel).write_bytes(raw)
        return rel
    try:
        img = Image.open(BytesIO(raw))
        if info.get("smask"):  # transparencia → fondo blanco
            import pymupdf
            pix = pymupdf.Pixmap(doc, xref)
            img = Image.open(BytesIO(pix.tobytes("png")))
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            bg = Image.new("RGB", img.size, "white")
            bg.paste(img, mask=img.split()[-1])
            img = bg
        img = img.convert("RGB")  # CMYK → RGB
    except Exception:
        return None
    rel = f"{stem}.jpg"
    img.save(data_dir / rel, quality=95, subsampling=0)
    return rel


def _update_csv(path: Path, key: str, images: dict[str, str]) -> int:
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    n = 0
    for r in rows:
        if r[key] in images:
            r["image"] = images[r[key]]
            n += 1
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return n


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=Path("data/real"))
    ap.add_argument("pdfs", type=Path, nargs="+")
    args = ap.parse_args(argv)
    d = args.data

    with (d / "products.csv").open(encoding="utf-8") as fh:
        products = {r["code"] for r in csv.DictReader(fh)}
    with (d / "sets.csv").open(encoding="utf-8") as fh:
        sets = {r["set_code"] for r in csv.DictReader(fh)}

    found: dict[str, tuple[str, str, int]] = {}
    for pdf in args.pdfs:
        for code, (rel, page) in extract(pdf, d, products | sets).items():
            found.setdefault(code, (rel, pdf.name, page))

    images = {c: v[0] for c, v in found.items()}
    manual = d / "images_manual.csv"  # columnas: code,image  (ruta relativa a la carpeta de datos)
    if manual.exists():
        with manual.open(encoding="utf-8") as fh:
            images.update({r["code"]: r["image"] for r in csv.DictReader(fh) if r.get("image")})

    with (d / "images_review.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["code", "image", "pdf", "page"])
        w.writerows([c, *v] for c, v in sorted(found.items()))

    n_p = _update_csv(d / "products.csv", "code", images)
    n_s = _update_csv(d / "sets.csv", "set_code", images)
    build_db(d)
    print(f"Imágenes: {n_s}/{len(sets)} sets y {n_p}/{len(products)} productos con foto. "
          f"Revisa {d / 'images_review.csv'}")


if __name__ == "__main__":
    main()
