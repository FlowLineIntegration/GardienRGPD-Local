"""Icône Windows de l'application, la marque « crochets » de GDPRGuardian / app icon, GDPRGuardian's bracket mark.

Géométrie de `site/static/favicon.svg` (grille de 32 : crochets d'épaisseur 2,5, barre orange 10 × 4). Chaque taille
est dessinée sur sa propre grille de pixels, bords calés sur des pixels entiers et épaisseur identique partout, au lieu
de réduire l'image de 256 px : les petites tailles (16, 20, 24 px de la barre des tâches) restent nettes, sans gris
intermédiaire. Écrit `gardien.ico` (16 à 256 px) et `mark-preview-256.png`.
Geometry of `site/static/favicon.svg` (32 grid: 2.5-thick brackets, 10 × 4 orange bar). Each size is drawn on its own
pixel grid, edges snapped to whole pixels with one stroke width throughout, instead of downscaling the 256 px image:
small sizes (16, 20, 24 px in the taskbar) stay sharp, without grey in-between pixels.

Usage : `.venv\\Scripts\\python.exe packaging\\make_icon.py`
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent
BG, FG, BAR = "#0e1116", "#f3f4f6", "#ff6a1f"  # couleurs du favicon / favicon colours
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)

# Grille de 32 (favicon) / 32 grid (favicon): M11 8H7.5v16H11 M21 8h3.5v16H21, stroke 2.5, bar (11,14)-(21,18).
OUTER_X = 6.25  # bord extérieur gauche des crochets / brackets' outer left edge
OUTER_Y = 6.75  # bord extérieur haut / outer top edge
STROKE = 2.5
ARM_END = 11.0  # fin des branches du crochet gauche / end of the left bracket's arms
BAR_H = 4.0


def _round(x: float) -> int:
    """Arrondi au plus proche, moitié vers le haut / round half up."""
    return math.floor(x + 0.5)


def geometry(size: int) -> dict[str, list[tuple[int, int, int, int]]]:
    """Rectangles (x0, y0, x1, y1), bornes x1/y1 exclues, calés sur les pixels / pixel-snapped rectangles."""
    k = size / 32
    t = max(1, _round(STROKE * k))
    x0 = _round(OUTER_X * k)
    y0 = _round(OUTER_Y * k)
    y1 = size - y0
    arm = max(x0 + t + 1, _round(ARM_END * k))  # au moins un pixel de branche / at least one pixel of arm
    left = [(x0, y0, x0 + t, y1), (x0, y0, arm, y0 + t), (x0, y1 - t, arm, y1)]
    right = [(size - x1, ya, size - xa, yb) for (xa, ya, x1, yb) in left]  # symétrie / mirror
    # Barre centrée : hauteur de même parité que la taille, la plus proche de la valeur exacte (égalité : la plus
    # grande). Centred bar: height with the size's parity, closest to the exact value (tie: the larger one).
    exact = BAR_H * k
    bh = max(2, _round(exact))
    if (size - bh) % 2:
        bh = min((bh - 1, bh + 1), key=lambda h: (abs(h - exact), -h))
    by = (size - bh) // 2
    bar = [(arm, by, size - arm, by + bh)]
    return {"brackets": left + right, "bar": bar}


def render(size: int) -> Image.Image:
    """Image d'une taille, sans anticrénelage (tout est entier) / one size, no anti-aliasing (all integral)."""
    im = Image.new("RGBA", (size, size), BG)
    draw = ImageDraw.Draw(im)
    g = geometry(size)
    for x0, y0, x1, y1 in g["brackets"]:
        draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=FG)
    for x0, y0, x1, y1 in g["bar"]:
        draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=BAR)
    return im


def main() -> int:
    images = [render(s) for s in SIZES]
    largest = images[-1]
    largest.save(OUT / "gardien.ico", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    largest.save(OUT / "mark-preview-256.png")
    print("écrit / written:", OUT / "gardien.ico", OUT / "mark-preview-256.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
