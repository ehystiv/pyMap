"""Rendering raster (JPG) della mappa in formato di stampa A2.

Non si appoggia a un rasterizzatore SVG esterno (rsvg-convert/cairosvg non
sono dipendenze "minime" e richiedono librerie di sistema): disegna
direttamente la stessa geometria già proiettata usando Pillow.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

from PIL import Image, ImageDraw

from pymap.parsing import (
    ParsedData,
    RAILWAY_CATEGORY_ORDER,
    ROAD_CATEGORY_ORDER,
    WATERWAY_CATEGORY_ORDER,
)
from pymap.marker import Marker, draw_marker, draw_vicolo
from pymap.projection import Projector, ProjectionMode

Orientation = Literal["portrait", "landscape"]

# Formato ISO 216 A2, lato corto x lato lungo, in millimetri.
A2_SHORT_MM = 420.0
A2_LONG_MM = 594.0

# Spessori di default in millimetri: a differenza dell'SVG (pensato per uno
# schermo, in px arbitrari) qui i valori sono legati alla dimensione fisica
# della stampa, quindi restano proporzionati a qualunque DPI si scelga.
ROAD_WIDTHS_MM = {
    "motorway": 1.0,
    "primary": 0.8,
    "secondary": 0.6,
    "tertiary": 0.45,
    "residential": 0.3,
    "path": 0.15,
}

WATERWAY_WIDTHS_MM = {
    "river": 0.7,
    "canal": 0.55,
    "stream": 0.3,
}

RAILWAY_WIDTHS_MM = {
    "rail": 0.4,
    "subway": 0.35,
    "tram": 0.3,
}

# Tratteggio ferrovie in mm: (lunghezza tratto pieno, lunghezza spazio vuoto).
RAIL_DASH_MM = (1.6, 0.9)


@dataclass
class RasterStyle:
    dpi: int = 300
    orientation: Orientation = "portrait"
    padding_mm: float = 12.0
    background_color: str = "#ffffff"
    road_color: str = "#4a4a4a"
    road_width_scale: float = 1.0
    water_color: str = "#7fb3d5"
    water_width_scale: float = 1.0
    rail_color: str = "#555555"
    rail_width_scale: float = 1.0
    jpeg_quality: int = 90
    projection: ProjectionMode = "equirectangular"


def a2_pixel_size(dpi: int, orientation: Orientation = "portrait") -> tuple[int, int]:
    """Dimensioni in pixel di un foglio A2 al DPI indicato."""
    short_px = round(A2_SHORT_MM / 25.4 * dpi)
    long_px = round(A2_LONG_MM / 25.4 * dpi)
    if orientation == "portrait":
        return short_px, long_px
    return long_px, short_px


def ground_size_for_scale(
    scale: float, orientation: Orientation = "portrait", padding_mm: float = 12.0
) -> tuple[float, float]:
    """Larghezza e altezza a terra (in metri) dell'area stampabile del foglio A2.

    A scala 1:`scale`, 1 mm sul foglio vale `scale` mm a terra. L'area
    stampabile è il foglio meno il margine `padding_mm` su ogni lato.
    """
    if scale <= 0:
        raise ValueError("La scala deve essere positiva")
    if orientation == "portrait":
        paper_w, paper_h = A2_SHORT_MM, A2_LONG_MM
    else:
        paper_w, paper_h = A2_LONG_MM, A2_SHORT_MM
    usable_w = paper_w - 2 * padding_mm
    usable_h = paper_h - 2 * padding_mm
    return usable_w * scale / 1000.0, usable_h * scale / 1000.0


def _mm_to_px(mm: float, dpi: int) -> float:
    return mm / 25.4 * dpi


def _dash_segments(
    points: list[tuple[float, float]], dash_on: float, dash_off: float
) -> list[list[tuple[float, float]]]:
    """Spezza una polilinea in sotto-segmenti "pieni" secondo un pattern dash on/off."""
    if len(points) < 2 or dash_on <= 0:
        return [points] if len(points) >= 2 else []

    segments: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = [points[0]]
    on = True
    remaining = dash_on

    p0 = points[0]
    for p1 in points[1:]:
        seg_len = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        cursor = p0
        left = seg_len
        while left > 0:
            if remaining >= left:
                remaining -= left
                if on:
                    current.append(p1)
                cursor = p1
                left = 0
            else:
                t = remaining / left if left else 0
                split = (
                    cursor[0] + (p1[0] - cursor[0]) * t,
                    cursor[1] + (p1[1] - cursor[1]) * t,
                )
                if on:
                    current.append(split)
                    if len(current) >= 2:
                        segments.append(current)
                    current = []
                else:
                    current = [split]
                left -= remaining
                cursor = split
                on = not on
                remaining = dash_on if on else dash_off
        p0 = p1

    if on and len(current) >= 2:
        segments.append(current)
    return segments


def _draw_polygon_with_holes(
    draw: ImageDraw.ImageDraw,
    rings: list[list[tuple[float, float]]],
    fill_color: str,
    background_color: str,
) -> None:
    if not rings:
        return
    outer, *holes = rings
    if len(outer) >= 3:
        draw.polygon(outer, fill=fill_color)
    for hole in holes:
        if len(hole) >= 3:
            # Approssima il buco "ritagliandolo" con il colore di sfondo: non
            # gestisce correttamente sovrapposizioni con altri elementi già
            # disegnati sotto, ma per laghi/isole è visivamente corretto.
            draw.polygon(hole, fill=background_color)


MARKER_SIZE_MM = 12.0
VICOLO_WIDTH_MM = 1.2
VICOLO_BADGE_R_MM = 3.5


def render_raster(
    parsed: ParsedData,
    bbox,
    style: RasterStyle,
    markers: list[Marker] | None = None,
    vicolo: list[tuple[float, float]] | None = None,
) -> Image.Image:
    """Disegna la mappa direttamente in pixel e restituisce un'immagine Pillow RGB."""
    width_px, height_px = a2_pixel_size(style.dpi, style.orientation)
    padding_px = _mm_to_px(style.padding_mm, style.dpi)

    projector = Projector(
        bbox, width=width_px, height=height_px, padding=padding_px, mode=style.projection
    )

    image = Image.new("RGB", (width_px, height_px), style.background_color)
    draw = ImageDraw.Draw(image)

    for rings in parsed.water_areas:
        projected_rings = projector.project_polygon(rings)
        _draw_polygon_with_holes(draw, projected_rings, style.water_color, style.background_color)

    for category in reversed(WATERWAY_CATEGORY_ORDER):
        segments = parsed.waterways.get(category)
        if not segments:
            continue
        width_px_line = max(1, round(_mm_to_px(WATERWAY_WIDTHS_MM[category], style.dpi) * style.water_width_scale))
        for coords in segments:
            points = projector.project_linestring(coords)
            if len(points) >= 2:
                draw.line(points, fill=style.water_color, width=width_px_line, joint="curve")

    for category in reversed(RAILWAY_CATEGORY_ORDER):
        segments = parsed.railways.get(category)
        if not segments:
            continue
        width_px_line = max(1, round(_mm_to_px(RAILWAY_WIDTHS_MM[category], style.dpi) * style.rail_width_scale))
        dash_on_px = _mm_to_px(RAIL_DASH_MM[0], style.dpi)
        dash_off_px = _mm_to_px(RAIL_DASH_MM[1], style.dpi)
        for coords in segments:
            points = projector.project_linestring(coords)
            for dash_segment in _dash_segments(points, dash_on_px, dash_off_px):
                draw.line(dash_segment, fill=style.rail_color, width=width_px_line, joint="curve")

    for category in reversed(ROAD_CATEGORY_ORDER):
        segments = parsed.roads.get(category)
        if not segments:
            continue
        width_px_line = max(1, round(_mm_to_px(ROAD_WIDTHS_MM[category], style.dpi) * style.road_width_scale))
        for coords in segments:
            points = projector.project_linestring(coords)
            if len(points) >= 2:
                draw.line(points, fill=style.road_color, width=width_px_line, joint="curve")

    if vicolo:
        draw_vicolo(draw, projector.project_linestring(vicolo),
                    _mm_to_px(VICOLO_WIDTH_MM, style.dpi), _mm_to_px(VICOLO_BADGE_R_MM, style.dpi))
    for m in markers or []:
        x, y = projector.project(m.lat, m.lon)
        draw_marker(draw, x, y, _mm_to_px(MARKER_SIZE_MM, style.dpi))

    return image


def save_jpeg(image: Image.Image, path: str, quality: int = 90) -> None:
    image.save(path, "JPEG", quality=quality)
