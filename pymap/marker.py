"""Simbolo del Municipio da sovrapporre alla mappa, in SVG e nel JPG.

Il simbolo è un quadrato blu scuro con un edificio a colonne bianco: lo stesso
disegno viene costruito con primitive SVG e con primitive Pillow, così le due
uscite restano coerenti.
"""

from __future__ import annotations

from dataclasses import dataclass

from PIL import ImageDraw

MARKER_FILL = "#1f3b66"
MARKER_INK = "#ffffff"


@dataclass
class Marker:
    lat: float
    lon: float
    label: str = "Municipio"


def _shapes(cx: float, cy: float, size: float) -> dict:
    """Geometria del simbolo centrata in (cx, cy), lato `size`."""
    s = size
    h = s / 2
    return {
        "box": (cx - h, cy - h, cx + h, cy + h),
        "radius": s * 0.12,
        "roof": [(cx - s * 0.34, cy - s * 0.12), (cx, cy - s * 0.34), (cx + s * 0.34, cy - s * 0.12)],
        "beam": (cx - s * 0.32, cy - s * 0.10, cx + s * 0.32, cy - s * 0.05),
        "columns": [(cx + dx * s - s * 0.035, cy - s * 0.03, cx + dx * s + s * 0.035, cy + s * 0.22)
                    for dx in (-0.24, -0.08, 0.08, 0.24)],
        "base": (cx - s * 0.36, cy + s * 0.24, cx + s * 0.36, cy + s * 0.31),
    }


def marker_svg(x: float, y: float, size: float, decimals: int = 2) -> str:
    g = _shapes(x, y, size)
    f = lambda v: f"{round(v, decimals):g}"
    x0, y0, x1, y1 = g["box"]
    halo = size * 0.08
    parts = [
        '<g id="municipio" class="marker marker-municipio">',
        f'<rect x="{f(x0 - halo)}" y="{f(y0 - halo)}" width="{f(x1 - x0 + 2 * halo)}" height="{f(y1 - y0 + 2 * halo)}" '
        f'rx="{f(g["radius"] + halo)}" fill="{MARKER_INK}" />',
        f'<rect x="{f(x0)}" y="{f(y0)}" width="{f(x1 - x0)}" height="{f(y1 - y0)}" rx="{f(g["radius"])}" fill="{MARKER_FILL}" />',
        f'<polygon points="{" ".join(f"{f(a)},{f(b)}" for a, b in g["roof"])}" fill="{MARKER_INK}" />',
    ]
    for r in [g["beam"], *g["columns"], g["base"]]:
        parts.append(f'<rect x="{f(r[0])}" y="{f(r[1])}" width="{f(r[2] - r[0])}" height="{f(r[3] - r[1])}" fill="{MARKER_INK}" />')
    parts.append("</g>")
    return "\n".join(parts)


def draw_marker(draw: ImageDraw.ImageDraw, x: float, y: float, size: float) -> None:
    g = _shapes(x, y, size)
    halo = size * 0.08
    x0, y0, x1, y1 = g["box"]
    draw.rounded_rectangle((x0 - halo, y0 - halo, x1 + halo, y1 + halo), radius=g["radius"] + halo, fill=MARKER_INK)
    draw.rounded_rectangle(g["box"], radius=g["radius"], fill=MARKER_FILL)
    draw.polygon(g["roof"], fill=MARKER_INK)
    for r in [g["beam"], *g["columns"], g["base"]]:
        draw.rectangle(r, fill=MARKER_INK)


VICOLO_COLOR = "#7a3fb0"


def _v_glyph(x: float, y: float, r: float) -> list[tuple[float, float]]:
    """Lettera V come spezzata, dentro un cerchio di raggio r."""
    return [(x - r * 0.42, y - r * 0.45), (x, y + r * 0.48), (x + r * 0.42, y - r * 0.45)]


def _badge_pos(points: list[tuple[float, float]], r: float) -> tuple[float, float]:
    """Posizione del cerchio «V»: oltre l'estremità chiusa, nella direzione del vicolo."""
    (x0, y0), (x1, y1) = points[-2], points[-1]
    dx, dy = x1 - x0, y1 - y0
    length = (dx * dx + dy * dy) ** 0.5 or 1.0
    return x1 + dx / length * r * 1.6, y1 + dy / length * r * 1.6


def vicolo_svg(points: list[tuple[float, float]], width: float, r: float, decimals: int = 2) -> str:
    f = lambda v: f"{round(v, decimals):g}"
    d = "M" + " L".join(f"{f(x)},{f(y)}" for x, y in points)
    bx, by = _badge_pos(points, r)
    v = " ".join(f"{f(a)},{f(b)}" for a, b in _v_glyph(bx, by, r))
    return "\n".join([
        '<g id="vicolo" class="marker marker-vicolo">',
        f'<path d="{d}" stroke="{VICOLO_COLOR}" stroke-width="{f(width)}" fill="none" stroke-linecap="round" stroke-linejoin="round" />',
        f'<circle cx="{f(bx)}" cy="{f(by)}" r="{f(r * 1.12)}" fill="{MARKER_INK}" />',
        f'<circle cx="{f(bx)}" cy="{f(by)}" r="{f(r)}" fill="{VICOLO_COLOR}" />',
        f'<polyline points="{v}" stroke="{MARKER_INK}" stroke-width="{f(r * 0.24)}" fill="none" stroke-linecap="round" stroke-linejoin="round" />',
        "</g>",
    ])


def draw_vicolo(draw: ImageDraw.ImageDraw, points: list[tuple[float, float]], width: float, r: float) -> None:
    draw.line(points, fill=VICOLO_COLOR, width=max(1, round(width)), joint="curve")
    bx, by = _badge_pos(points, r)
    draw.ellipse((bx - r * 1.12, by - r * 1.12, bx + r * 1.12, by + r * 1.12), fill=MARKER_INK)
    draw.ellipse((bx - r, by - r, bx + r, by + r), fill=VICOLO_COLOR)
    draw.line(_v_glyph(bx, by, r), fill=MARKER_INK, width=max(1, round(r * 0.24)), joint="curve")
