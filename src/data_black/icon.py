"""Logo und Programmsymbol „DiB – Data in Black“: zwei Agenten in Anzug und Sonnenbrille.

    python -m data_black.icon ZIEL.icns          Symbol für die Mac-App
    python -m data_black.icon --assets ORDNER    Logo, Banner und Symbol für das Repo

Die Figuren bestehen aus einfachen Formen (``_agent``), die sowohl mit Pillow als auch als
SVG gezeichnet werden – so sehen PNG, App-Symbol und SVG garantiert gleich aus.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

INK = (20, 20, 22)              # Schwärzungsbalken, Schrift
PAPER = (250, 249, 245)
SUIT = (24, 24, 28)
LAPEL = (44, 44, 50)
TIE = (6, 6, 8)
SHIRT = (250, 250, 247)
FACE = (238, 232, 222)
HAIR = (34, 30, 30)
GLASSES = (4, 4, 6)
GLINT = (150, 160, 175)
BG_TOP, BG_BOTTOM = (255, 214, 64), (245, 176, 0)   # Gelb – die Akzentfarbe für „gefunden“

# Fläche des Symbols im 1024er-Raster (macOS: 824er Fläche, Radius 185)
BODY = (100, 100, 924, 924)
RADIUS = 185


def _agent(cx: float, top: float, s: float) -> list[tuple]:
    """Formen eines Agenten: (Art, Koordinaten im 1024er-Raster, Farbe[, Radius])."""
    def box(x0, y0, x1, y1):
        return (cx + x0 * s, top + y0 * s, cx + x1 * s, top + y1 * s)

    def pts(*xy):
        return [(cx + x * s, top + y * s) for x, y in zip(xy[::2], xy[1::2])]

    return [
        ("rect", box(-240, 300, 240, 1200), SUIT, 150 * s),           # Anzug – reicht über den Rand hinaus
        ("poly", pts(-95, 300, 95, 300, 0, 470), SHIRT),              # Hemd
        ("poly", pts(-95, 300, 0, 470, -48, 520, -150, 330), LAPEL),  # Revers links
        ("poly", pts(95, 300, 0, 470, 48, 520, 150, 330), LAPEL),     # Revers rechts
        ("poly", pts(-24, 318, 24, 318, 36, 450, 0, 500, -36, 450), TIE),  # Krawatte
        ("rect", box(-48, 230, 48, 315), FACE, 0),                    # Hals
        ("ellipse", box(-114, 8, 114, 176), HAIR),                    # Haare
        ("ellipse", box(-106, 52, 106, 276), FACE),                   # Gesicht
        ("rect", box(-104, 118, -6, 182), GLASSES, 26 * s),           # Brille links
        ("rect", box(6, 118, 104, 182), GLASSES, 26 * s),             # Brille rechts
        ("rect", box(-14, 132, 14, 146), GLASSES, 0),                 # Steg
        ("poly", pts(-86, 130, -66, 130, -88, 170, -96, 160), GLINT), # Lichtreflex
        ("poly", pts(22, 130, 42, 130, 20, 170, 12, 160), GLINT),
        ("rect", box(-28, 222, 28, 230), (150, 130, 120), 4 * s),     # Mund
    ]


# Hinterer Agent links, vorderer rechts (überlappend)
AGENTS = [(392, 268, 0.80), (618, 236, 0.92)]


def _shapes() -> list[tuple]:
    return [shape for cx, top, s in AGENTS for shape in _agent(cx, top, s)]


def _vertical_gradient(size: tuple[int, int], top, bottom) -> Image.Image:
    w, h = size
    grad = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        grad.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    return grad.resize((w, h))


def make_icon(size: int = 1024) -> Image.Image:
    k = 4 * size / 1024  # in vierfacher Größe zeichnen, dann glätten
    full = round(1024 * k)

    def sc(values):
        return [round(v * k) for v in values]

    img = Image.new("RGBA", (full, full), (0, 0, 0, 0))
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(sc((100, 116, 924, 940)), radius=round(RADIUS * k),
                                             fill=(0, 0, 0, 110))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(18 * k)))

    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(sc(BODY), radius=round(RADIUS * k), fill=255)
    scene = _vertical_gradient(img.size, BG_TOP, BG_BOTTOM).convert("RGBA")
    d = ImageDraw.Draw(scene)
    for kind, coords, color, *extra in _shapes():
        if kind == "rect":
            d.rounded_rectangle(sc(coords), radius=round(extra[0] * k), fill=color)
        elif kind == "ellipse":
            d.ellipse(sc(coords), fill=color)
        else:
            d.polygon([(x * k, y * k) for x, y in coords], fill=color)
    img.paste(scene, (0, 0), mask)  # Figuren werden an der Symbolfläche abgeschnitten
    return img.resize((size, size), Image.LANCZOS)


def _font(weight: str, px: int) -> ImageFont.FreeTypeFont:
    index = {"heavy": 8, "medium": 5, "bold": 0}[weight]
    try:
        return ImageFont.truetype("/System/Library/Fonts/Avenir Next.ttc", px, index=index)
    except OSError:
        return ImageFont.load_default(size=px)


def make_banner(width: int = 1600, height: int = 420) -> Image.Image:
    """Schriftzug: „DiB“ groß, darunter „Data in“ + „Black“ im Schwärzungsbalken, dann der Zweck."""
    k = 2
    W, H = width * k, height * k
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=36 * k, fill=PAPER + (255,))

    icon = make_icon(320 * k)
    img.alpha_composite(icon, (40 * k, (H - icon.height) // 2))

    x = 390 * k
    d.text((x, 40 * k), "DiB", font=_font("heavy", 150 * k), fill=INK)
    sub = _font("bold", 64 * k)
    y = 222 * k
    d.text((x + 4 * k, y), "Data in", font=sub, fill=INK)
    bx = x + 4 * k + d.textlength("Data in ", font=sub)
    bw = d.textlength("Black", font=sub) + 32 * k
    d.rounded_rectangle([bx, y + 8 * k, bx + bw, y + 84 * k], radius=10 * k, fill=INK)
    d.text((bx + 16 * k, y), "Black", font=sub, fill=PAPER)

    d.text((x + 6 * k, 324 * k), "Private Daten schwärzen – lokal, bevor die KI sie sieht.",
           font=_font("medium", 40 * k), fill=(90, 90, 86))
    return img.resize((width, height), Image.LANCZOS)


def icon_svg() -> str:
    """Vektorversion des Symbols (gleiche Formen wie make_icon)."""
    def hexcolor(c):
        return "#%02x%02x%02x" % c

    parts = []
    for kind, coords, color, *extra in _shapes():
        fill = hexcolor(color)
        if kind == "rect":
            x0, y0, x1, y1 = coords
            parts.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{x1 - x0:.1f}" height="{y1 - y0:.1f}" '
                         f'rx="{extra[0]:.1f}" fill="{fill}"/>')
        elif kind == "ellipse":
            x0, y0, x1, y1 = coords
            parts.append(f'<ellipse cx="{(x0 + x1) / 2:.1f}" cy="{(y0 + y1) / 2:.1f}" rx="{(x1 - x0) / 2:.1f}" '
                         f'ry="{(y1 - y0) / 2:.1f}" fill="{fill}"/>')
        else:
            points = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
            parts.append(f'<polygon points="{points}" fill="{fill}"/>')
    body = "\n      ".join(parts)
    x0, y0, x1, y1 = BODY
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="{hexcolor(BG_TOP)}"/><stop offset="1" stop-color="{hexcolor(BG_BOTTOM)}"/>
    </linearGradient>
    <clipPath id="body"><rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" rx="{RADIUS}"/></clipPath>
  </defs>
  <rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" rx="{RADIUS}" fill="url(#bg)"/>
  <g clip-path="url(#body)">
      {body}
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
