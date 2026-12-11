"""One-off local prep for the Roman first images (not run in CI).

Downscales the STScI originals in raw/roman/ to web copies (long side 8000 px)
that are uploaded as GitHub Release assets, and draws a contact sheet with a
10x10 grid plus auto-suggested points of interest, used to choose the camera
targets in roman.py.

  py -I spacepipe/roman_prep.py            # all images
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

Image.MAX_IMAGE_PIXELS = None
ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw" / "roman"
WEB = RAW / "web"
LONG = 8000


def suggest(img, n=6):
    """Rank grid cells by local detail x brightness; return (fx, fy) centres."""
    g = img.convert("L").resize((400, int(400 * img.height / img.width)))
    a = np.asarray(g, dtype=np.float32) / 255
    edges = np.asarray(g.filter(ImageFilter.FIND_EDGES), dtype=np.float32) / 255
    h, w = a.shape
    cells = []
    k = 20
    for y in range(0, h - k, k // 2):
        for x in range(0, w - k, k // 2):
            d = edges[y:y + k, x:x + k].mean()
            b = a[y:y + k, x:x + k].mean()
            cells.append((d * (0.3 + b), (x + k / 2) / w, (y + k / 2) / h))
    cells.sort(reverse=True)
    out = []
    for s, fx, fy in cells:
        if all(abs(fx - ox) > 0.12 or abs(fy - oy) > 0.12 for ox, oy in out):
            out.append((round(fx, 3), round(fy, 3)))
        if len(out) >= n:
            break
    return out


def main(names):
    WEB.mkdir(exist_ok=True)
    sheets = []
    for src in sorted(RAW.glob("*.jpg")):
        if names and src.stem not in names:
            continue
        img = Image.open(src).convert("RGB")
        s = min(1.0, LONG / max(img.size))
        web = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS) if s < 1 else img
        dst = WEB / f"roman_{src.stem}.jpg"
        web.save(dst, quality=90, optimize=True)
        pts = suggest(web)
        print(f"{src.stem}: {img.size} -> {web.size} {dst.stat().st_size / 1e6:.1f} MB  poi={pts}")
        th = web.copy()
        th.thumbnail((900, 900))
        d = ImageDraw.Draw(th)
        for i in range(1, 10):
            d.line([(th.width * i / 10, 0), (th.width * i / 10, th.height)], fill=(80, 80, 80))
            d.line([(0, th.height * i / 10), (th.width, th.height * i / 10)], fill=(80, 80, 80))
        for j, (fx, fy) in enumerate(pts):
            x, y = fx * th.width, fy * th.height
            d.ellipse([x - 9, y - 9, x + 9, y + 9], outline=(0, 255, 0), width=2)
            d.text((x + 11, y - 7), str(j), fill=(0, 255, 0))
        d.text((6, 6), src.stem, fill=(255, 255, 0))
        sheets.append(th)
        th.save(WEB / f"sheet_{src.stem}.png")


if __name__ == "__main__":
    main(set(sys.argv[1:]))
