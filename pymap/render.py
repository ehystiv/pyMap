"""Generazione dell'SVG a partire dai dati proiettati."""

from __future__ import annotations

from dataclasses import dataclass
from xml.sax.saxutils import escape as _esc
from xml.sax.saxutils import quoteattr as _qattr

from pymap.parsing import (
    ParsedData,
    RAILWAY_CATEGORY_ORDER,
    ROAD_CATEGORY_ORDER,
    WATERWAY_CATEGORY_ORDER,
)
from pymap.marker import Marker, marker_svg, vicolo_svg
from pymap.projection import Projector

# Spessori di default (in px, prima dello scale factor) per ciascuna categoria.
DEFAULT_ROAD_WIDTHS = {
    "motorway": 3.5,
    "primary": 2.8,
    "secondary": 2.2,
    "tertiary": 1.6,
    "residential": 1.0,
    "path": 0.5,
}

DEFAULT_WATERWAY_WIDTHS = {
    "river": 2.5,
    "canal": 2.0,
    "stream": 1.1,
}

DEFAULT_RAILWAY_WIDTHS = {
    "rail": 1.4,
    "subway": 1.2,
    "tram": 1.0,
}


@dataclass
class StyleConfig:
    width: int = 1920
    height: int = 1080
    padding: float = 30.0
    background_color: str = "#ffffff"
    road_color: str = "#4a4a4a"
    road_width_scale: float = 1.0
    water_color: str = "#7fb3d5"
    water_width_scale: float = 1.0
    rail_color: str = "#555555"
    rail_dasharray: str = "6,3"
    rail_width_scale: float = 1.0
    decimals: int = 2


def _fmt(value: float, decimals: int) -> str:
    return f"{round(value, decimals):g}"


def _path_d_from_line(coords: list[tuple[float, float]], decimals: int) -> str:
    if not coords:
        return ""
    parts = [f"M{_fmt(coords[0][0], decimals)},{_fmt(coords[0][1], decimals)}"]
    for x, y in coords[1:]:
        parts.append(f"L{_fmt(x, decimals)},{_fmt(y, decimals)}")
    return " ".join(parts)


def _path_d_from_polygon(rings: list[list[tuple[float, float]]], decimals: int) -> str:
    subpaths = []
    for ring in rings:
        if len(ring) < 3:
            continue
        d = _path_d_from_line(ring, decimals)
        subpaths.append(f"{d} Z")
    return " ".join(subpaths)


def render_svg(
    parsed: ParsedData,
    projector: Projector,
    style: StyleConfig,
    markers: list[Marker] | None = None,
    vicolo: list[tuple[float, float]] | None = None,
) -> str:
    """Costruisce il documento SVG completo come stringa."""
    lines: list[str] = []
    lines.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{style.width}" '
        f'height="{style.height}" viewBox="0 0 {style.width} {style.height}">'
    )
    lines.append(
        f'<rect x="0" y="0" width="{style.width}" height="{style.height}" '
        f'fill={_qattr(style.background_color)} />'
    )

    # --- Laghi / bacini (poligoni riempiti, disegnati per primi = sotto tutto) ---
    if parsed.water_areas:
        lines.append('<g id="water-areas" class="water-areas">')
        for rings in parsed.water_areas:
            projected_rings = projector.project_polygon(rings)
            d = _path_d_from_polygon(projected_rings, style.decimals)
            if d:
                lines.append(
                    f'<path d={_qattr(d)} fill={_qattr(style.water_color)} '
                    f'stroke="none" fill-rule="evenodd" />'
                )
        lines.append("</g>")

    # --- Corsi d'acqua (linee) ---
    if parsed.waterways:
        lines.append('<g id="waterways" class="waterways">')
        for category in reversed(WATERWAY_CATEGORY_ORDER):
            segments = parsed.waterways.get(category)
            if not segments:
                continue
            width = DEFAULT_WATERWAY_WIDTHS.get(category, 1.0) * style.water_width_scale
            lines.append(
                f'<g class="waterway waterway-{_esc(category)}" '
                f'stroke={_qattr(style.water_color)} stroke-width="{_fmt(width, style.decimals)}" '
                f'fill="none" stroke-linecap="round" stroke-linejoin="round">'
            )
            for coords in segments:
                projected = projector.project_linestring(coords)
                d = _path_d_from_line(projected, style.decimals)
                if d:
                    lines.append(f'<path d={_qattr(d)} />')
            lines.append("</g>")
        lines.append("</g>")

    # --- Ferrovie ---
    if parsed.railways:
        lines.append('<g id="railways" class="railways">')
        for category in reversed(RAILWAY_CATEGORY_ORDER):
            segments = parsed.railways.get(category)
            if not segments:
                continue
            width = DEFAULT_RAILWAY_WIDTHS.get(category, 1.2) * style.rail_width_scale
            lines.append(
                f'<g class="railway railway-{_esc(category)}" '
                f'stroke={_qattr(style.rail_color)} stroke-width="{_fmt(width, style.decimals)}" '
                f'stroke-dasharray={_qattr(style.rail_dasharray)} fill="none" '
                f'stroke-linecap="butt" stroke-linejoin="round">'
            )
            for coords in segments:
                projected = projector.project_linestring(coords)
                d = _path_d_from_line(projected, style.decimals)
                if d:
                    lines.append(f'<path d={_qattr(d)} />')
            lines.append("</g>")
        lines.append("</g>")

    # --- Strade (disegnate per ultime = sopra tutto; ordine dal meno al più importante) ---
    if parsed.roads:
        lines.append('<g id="roads" class="roads">')
        for category in reversed(ROAD_CATEGORY_ORDER):
            segments = parsed.roads.get(category)
            if not segments:
                continue
            width = DEFAULT_ROAD_WIDTHS.get(category, 1.0) * style.road_width_scale
            lines.append(
                f'<g class="road road-{_esc(category)}" '
                f'stroke={_qattr(style.road_color)} stroke-width="{_fmt(width, style.decimals)}" '
                f'fill="none" stroke-linecap="round" stroke-linejoin="round">'
            )
            for coords in segments:
                projected = projector.project_linestring(coords)
                d = _path_d_from_line(projected, style.decimals)
                if d:
                    lines.append(f'<path d={_qattr(d)} />')
            lines.append("</g>")
        lines.append("</g>")

    # --- Simboli (sopra a tutto) ---
    if vicolo:
        pts = projector.project_linestring(vicolo)
        lines.append(vicolo_svg(pts, width=style.width * 0.0025, r=style.width * 0.007, decimals=style.decimals))
    for m in markers or []:
        x, y = projector.project(m.lat, m.lon)
        lines.append(marker_svg(x, y, size=style.width * 0.022, decimals=style.decimals))

    lines.append("</svg>")
    return "\n".join(lines)
