"""Generate placeholder app icons (PNG, macOS .icns, Windows .ico).

Replace desktop/assets/icon.png with the official Sogility artwork (1024x1024
PNG) and re-run this script to regenerate the .icns/.ico from it.
"""
from pathlib import Path

from PIL import Image, ImageDraw

ASSETS = Path(__file__).resolve().parent / "assets"
GREEN, WHITE, BLACK = (48, 190, 32, 255), (255, 255, 255, 255), (0, 0, 0, 255)


def draw_placeholder(size: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pad, radius = size * 0.08, size * 0.2
    d.rounded_rectangle([pad, pad, size - pad, size - pad], radius=radius, fill=GREEN)
    # Calendar glyph: page, header bar, rings and a 3x3 grid of half-hour blocks.
    left, top, right, bottom = size * 0.25, size * 0.27, size * 0.75, size * 0.75
    d.rounded_rectangle([left, top, right, bottom], radius=size * 0.04, fill=WHITE)
    d.rounded_rectangle([left, top, right, top + size * 0.11], radius=size * 0.04, fill=BLACK)
    d.rectangle([left, top + size * 0.07, right, top + size * 0.11], fill=BLACK)
    for x in (0.36, 0.64):
        d.rounded_rectangle([size * (x - 0.02), size * 0.22, size * (x + 0.02), size * 0.32],
                            radius=size * 0.02, fill=BLACK)
    cell, gap = size * 0.1, size * 0.035
    x0, y0 = left + size * 0.045, top + size * 0.15
    for row in range(3):
        for col in range(3):
            x, y = x0 + col * (cell + gap), y0 + row * (cell * 0.8 + gap * 0.7)
            fill = GREEN if (row + col) % 2 == 0 else (215, 220, 214, 255)
            d.rounded_rectangle([x, y, x + cell, y + cell * 0.8], radius=size * 0.015, fill=fill)
    return img


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    png = ASSETS / "icon.png"
    if not png.exists():
        draw_placeholder().save(png)
    base = Image.open(png).convert("RGBA").resize((1024, 1024), Image.LANCZOS)
    base.save(ASSETS / "icon.icns")
    base.save(ASSETS / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("Icons written to", ASSETS)


if __name__ == "__main__":
    main()
