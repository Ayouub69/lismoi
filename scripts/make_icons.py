"""Genere les icones PNG de l'application (fond bleu nuit, page blanche, ondes sonores orange)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "app" / "static" / "icons"
BG = (20, 33, 61)
PAGE = (244, 241, 234)
LINE = (170, 178, 196)
ACCENT = (251, 146, 60)


def draw_icon(size: int, maskable: bool = False) -> Image.Image:
    img = Image.new("RGB", (size, size), BG)
    d = ImageDraw.Draw(img)
    s = size / 512
    inset = 0.14 if maskable else 0.0
    # page
    x0, y0, x1, y1 = (120 + inset * 200) * s, (96 + inset * 200) * s, (300 - inset * 40) * s, (416 - inset * 200) * s
    d.rounded_rectangle((x0, y0, x1, y1), radius=28 * s, fill=PAGE)
    for i, width in enumerate((0.72, 0.58, 0.72, 0.5, 0.65)):
        ly = y0 + (46 + i * 56) * s * (1 - inset)
        d.rounded_rectangle((x0 + 26 * s, ly, x0 + 26 * s + (x1 - x0 - 52 * s) * width, ly + 16 * s * (1 - inset)), radius=8 * s, fill=LINE)
    # ondes sonores
    cx, cy = (x1 - 10 * s), (y0 + y1) / 2
    for r in (70, 118, 166):
        rr = r * s * (1 - inset * 0.8)
        d.arc((cx - rr, cy - rr, cx + rr, cy + rr), start=-42, end=42, fill=ACCENT, width=int(26 * s * (1 - inset * 0.5)))
    return img


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, size, maskable in (("icon-192.png", 192, False), ("icon-512.png", 512, False),
                                 ("apple-touch-icon-180.png", 180, False), ("maskable-512.png", 512, True)):
        draw_icon(size, maskable).save(OUT / name, optimize=True)
        print("ecrit", OUT / name)


if __name__ == "__main__":
    main()
