"""Logo und Programmsymbol: ein Dokument, dessen private Stellen geschwärzt sind.

    python -m data_black.icon ZIEL.icns          Symbol für die Mac-App
    python -m data_black.icon --assets ORDNER    Logo, Banner und Symbol für das Repo
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

INK = (20, 20, 22)          # Schwärzungsbalken
PAPER = (250, 249, 245)
LINE = (178, 178, 172)      # normaler Text
MARKER = (255, 200, 40)     # gefunden
BG_TOP, BG_BOTTOM = (46, 46, 52), (14, 14, 16)

# Zeilen auf dem Blatt (x0, x1, Art) im 1024er-Raster; t = Text, b = geschwärzt, m = markiert
ROWS = [
    (352, 610, "t"),
    (352, 500, "b"), (522, 672, "t"),
    (352, 672, "t"),
    (352, 444, "t"), (466, 672, "m"),
    (352, 672, "b"),
    (352, 560, "t"),
    (352, 470, "b"), (492, 640, "t"),
]
ROW_Y = [330, 408, 408, 486, 564, 564, 642, 720, 798, 798]


def _scaled(k: float):
    """Koordinaten im 1024er-Raster auf die Zeichengröße umrechnen."""
    return lambda *v: [round(c * k) for c in v]


def _vertical_gradient(size: tuple[int, int], top, bottom) -> Image.Image:
    w, h = size
    grad = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        grad.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    return grad.resize((w, h))


def _page(k: float) -> Image.Image:
    """Das Blatt mit Zeilen, ungedreht, auf transparentem 1024er-Feld."""
    layer = Image.new("RGBA", (round(1024 * k),) * 2, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x0, y0, x1, y1, fold = 300, 232, 724, 872, 92
    s = _scaled(k)
    d.polygon(s(x0, y0, x1 - fold, y0, x1, y0 + fold, x1, y1, x0, y1), fill=PAPER)
    d.polygon(s(x1 - fold, y0, x1 - fold, y0 + fold, x1, y0 + fold), fill=(214, 212, 204))
    for (a, b, kind), y in zip(ROWS, ROW_Y):
        if kind == "b":
            d.rounded_rectangle(s(a, y - 20, b, y + 26), radius=round(8 * k), fill=INK)
        elif kind == "m":
            d.rounded_rectangle(s(a - 6, y - 18, b + 6, y + 24), radius=round(6 * k), fill=MARKER)
            d.rounded_rectangle(s(a, y - 6, b, y + 12), radius=round(9 * k), fill=(120, 96, 20))
        else:
            d.rounded_rectangle(s(a, y - 6, b, y + 12), radius=round(9 * k), fill=LINE)
    return layer


def make_icon(size: int = 1024, background: bool = True) -> Image.Image:
    k = 4 * size / 1024  # in vierfacher Größe zeichnen, dann glätten
    full = round(1024 * k)
    img = Image.new("RGBA", (full, full), (0, 0, 0, 0))
    s = _scaled(k)

    if background:
        # macOS-Raster: 824er Fläche mit Radius 185 und Schatten
        shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle(s(100, 116, 924, 940), radius=round(185 * k), fill=(0, 0, 0, 110))
        img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(18 * k)))
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle(s(100, 100, 924, 924), radius=round(185 * k), fill=255)
        img.paste(_vertical_gradient(img.size, BG_TOP, BG_BOTTOM), (0, 0), mask)

    page = _page(k).rotate(6, resample=Image.BICUBIC, center=(512 * k, 552 * k))
    page_shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    page_shadow.paste((0, 0, 0, 140 if background else 60), (0, 0), page.split()[3])
    img.alpha_composite(page_shadow.filter(ImageFilter.GaussianBlur(14 * k)), (0, round(14 * k)))
    img.alpha_composite(page)
    return img.resize((size, size), Image.LANCZOS)


def _font(weight: str, px: int) -> ImageFont.FreeTypeFont:
    index = {"heavy": 8, "medium": 5}[weight]
    for path in ("/System/Library/Fonts/Avenir Next.ttc",):
        try:
            return ImageFont.truetype(path, px, index=index)
        except OSError:
            pass
    return ImageFont.load_default(size=px)


def make_banner(width: int = 1600, height: int = 420) -> Image.Image:
    """Schriftzug: 'data' + 'black' im Schwärzungsbalken, darunter der Zweck."""
    k = 2
    W, H = width * k, height * k
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=36 * k, fill=PAPER + (255,))

    icon = make_icon(300 * k)
    img.alpha_composite(icon, (40 * k, (H - icon.height) // 2))

    x = 360 * k
    word = _font("heavy", 150 * k)
    d.text((x, 70 * k), "data", font=word, fill=INK)
    x += d.textlength("data", font=word) + 14 * k
    bar_w = d.textlength("black", font=word) + 44 * k
    d.rounded_rectangle([x, 92 * k, x + bar_w, 250 * k], radius=16 * k, fill=INK)
    d.text((x + 22 * k, 70 * k), "black", font=word, fill=PAPER)
    marker_x = x + bar_w + 26 * k
    d.rounded_rectangle([marker_x, 222 * k, marker_x + 70 * k, 250 * k], radius=8 * k, fill=MARKER)

    tag = _font("medium", 44 * k)
    d.text((364 * k, 286 * k), "Private Daten schwärzen – lokal, bevor die KI sie sieht.", font=tag,
           fill=(90, 90, 86))
    return img.resize((width, height), Image.LANCZOS)


def icon_svg() -> str:
    """Vektorversion des Symbols (gleiche Geometrie wie make_icon)."""
    rows = []
    for (a, b, kind), y in zip(ROWS, ROW_Y):
        if kind == "b":
            rows.append(f'<rect x="{a}" y="{y - 20}" width="{b - a}" height="46" rx="8" fill="#141416"/>')
        elif kind == "m":
            rows.append(f'<rect x="{a - 6}" y="{y - 18}" width="{b - a + 12}" height="42" rx="6" fill="#ffc828"/>')
            rows.append(f'<rect x="{a}" y="{y - 6}" width="{b - a}" height="18" rx="9" fill="#786014"/>')
        else:
            rows.append(f'<rect x="{a}" y="{y - 6}" width="{b - a}" height="18" rx="9" fill="#b2b2ac"/>')
    body = "\n      ".join(rows)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#2e2e34"/><stop offset="1" stop-color="#0e0e10"/>
    </linearGradient>
    <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="14" stdDeviation="14" flood-opacity="0.55"/>
    </filter>
  </defs>
  <rect x="100" y="100" width="824" height="824" rx="185" fill="url(#bg)"/>
  <g transform="rotate(-6 512 552)" filter="url(#shadow)">
    <path d="M300 232 H632 L724 324 V872 H300 Z" fill="#faf9f5"/>
    <path d="M632 232 V324 H724 Z" fill="#d6d4cc"/>
    <g>
      {body}
    </g>
  </g>
</svg>
"""


def write_icns(target: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "AppIcon.iconset"
        iconset.mkdir()
        base = make_icon(1024)
        for px in (16, 32, 128, 256, 512):
            base.resize((px, px), Image.LANCZOS).save(iconset / f"icon_{px}x{px}.png")
            base.resize((px * 2, px * 2), Image.LANCZOS).save(iconset / f"icon_{px}x{px}@2x.png")
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(target)], check=True)


def write_assets(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    make_icon(512).save(folder / "logo.png")
    make_banner().save(folder / "banner.png")
    (folder / "logo.svg").write_text(icon_svg(), encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--assets"]:
        write_assets(Path(sys.argv[2]))
    else:
        write_icns(Path(sys.argv[1]))
