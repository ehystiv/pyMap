"""Proiezione delle coordinate geografiche (lat, lon) su un canvas SVG piano."""

from __future__ import annotations

import math
from typing import Literal

from pymap.region import BoundingBox

ProjectionMode = Literal["equirectangular", "mercator"]

# Oltre questa latitudine la proiezione di Mercator diverge; i dati stradali
# reali non arrivano quasi mai così vicini ai poli, ma teniamo un limite di
# sicurezza per evitare y infiniti.
_MERCATOR_MAX_LAT = 85.05


def _raw_equirectangular(lat: float, lon: float, cos_mean_lat: float) -> tuple[float, float]:
    return lon * cos_mean_lat, lat


def _raw_mercator(lat: float, lon: float) -> tuple[float, float]:
    clamped_lat = max(min(lat, _MERCATOR_MAX_LAT), -_MERCATOR_MAX_LAT)
    lat_rad = math.radians(clamped_lat)
    y = math.degrees(math.log(math.tan(math.pi / 4 + lat_rad / 2)))
    return lon, y


class Projector:
    """Proietta coordinate (lat, lon) in coordinate (x, y) su un canvas SVG.

    La proiezione preserva le proporzioni dell'area geografica (nessuna
    distorsione orizzontale/verticale relativa) e centra il contenuto nel
    canvas, lasciando almeno `padding` pixel di margine su ogni lato.
    """

    def __init__(
        self,
        bbox: BoundingBox,
        width: int,
        height: int,
        padding: float = 20.0,
        mode: ProjectionMode = "equirectangular",
    ) -> None:
        self.mode = mode
        self.width = width
        self.height = height

        if mode == "equirectangular":
            mean_lat_rad = math.radians((bbox.min_lat + bbox.max_lat) / 2)
            cos_mean_lat = math.cos(mean_lat_rad)
            self._raw = lambda lat, lon: _raw_equirectangular(lat, lon, cos_mean_lat)
        elif mode == "mercator":
            self._raw = _raw_mercator
        else:
            raise ValueError(f"Modalità di proiezione sconosciuta: {mode}")

        raw_min_x, raw_min_y = self._raw(bbox.min_lat, bbox.min_lon)
        raw_max_x, raw_max_y = self._raw(bbox.max_lat, bbox.max_lon)

        span_x = raw_max_x - raw_min_x
        span_y = raw_max_y - raw_min_y
        if span_x <= 0 or span_y <= 0:
            raise ValueError("Bounding box degenere: estensione nulla dopo la proiezione")

        available_w = max(width - 2 * padding, 1.0)
        available_h = max(height - 2 * padding, 1.0)
        scale = min(available_w / span_x, available_h / span_y)

        projected_w = span_x * scale
        projected_h = span_y * scale
        offset_x = (width - projected_w) / 2
        offset_y = (height - projected_h) / 2

        self._raw_min_x = raw_min_x
        self._raw_max_y = raw_max_y
        self._scale = scale
        self._offset_x = offset_x
        self._offset_y = offset_y

    def project(self, lat: float, lon: float) -> tuple[float, float]:
        raw_x, raw_y = self._raw(lat, lon)
        x = (raw_x - self._raw_min_x) * self._scale + self._offset_x
        # Asse Y del SVG cresce verso il basso, la latitudine cresce verso
        # nord: invertiamo rispetto al massimo per orientare correttamente la mappa.
        y = (self._raw_max_y - raw_y) * self._scale + self._offset_y
        return x, y

    def project_linestring(self, coords: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return [self.project(lat, lon) for lat, lon in coords]

    def project_polygon(
        self, rings: list[list[tuple[float, float]]]
    ) -> list[list[tuple[float, float]]]:
        return [self.project_linestring(ring) for ring in rings]
