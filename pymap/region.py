"""Definizione dell'area geografica di interesse e conversioni correlate."""

from __future__ import annotations

import math
from dataclasses import dataclass

# Raggio medio della Terra in metri, usato per le conversioni raggio -> gradi.
EARTH_RADIUS_M = 6_371_000.0


@dataclass
class BoundingBox:
    min_lat: float
    min_lon: float
    max_lat: float
    max_lon: float

    def __post_init__(self) -> None:
        if self.min_lat >= self.max_lat or self.min_lon >= self.max_lon:
            raise ValueError(
                "Bounding box non valido: min_lat/min_lon devono essere "
                "minori di max_lat/max_lon"
            )
        if not (-90.0 <= self.min_lat <= 90.0 and -90.0 <= self.max_lat <= 90.0):
            raise ValueError("Latitudine fuori range [-90, 90]")
        if not (-180.0 <= self.min_lon <= 180.0 and -180.0 <= self.max_lon <= 180.0):
            raise ValueError("Longitudine fuori range [-180, 180]")

    def pad(self, factor: float = 0.0) -> "BoundingBox":
        """Espande il bbox di una frazione della sua estensione (margine visivo)."""
        if factor <= 0:
            return self
        d_lat = (self.max_lat - self.min_lat) * factor
        d_lon = (self.max_lon - self.min_lon) * factor
        return BoundingBox(
            min_lat=max(self.min_lat - d_lat, -90.0),
            min_lon=max(self.min_lon - d_lon, -180.0),
            max_lat=min(self.max_lat + d_lat, 90.0),
            max_lon=min(self.max_lon + d_lon, 180.0),
        )

    def area_km2(self) -> float:
        """Stima approssimativa dell'area in km^2 (per i controlli di sicurezza)."""
        lat_mid = math.radians((self.min_lat + self.max_lat) / 2)
        height_km = (self.max_lat - self.min_lat) * 111.32
        width_km = (self.max_lon - self.min_lon) * 111.32 * math.cos(lat_mid)
        return abs(height_km * width_km)

    def as_overpass_bbox(self) -> str:
        """Formato richiesto da Overpass: (south,west,north,east)."""
        return f"{self.min_lat:.6f},{self.min_lon:.6f},{self.max_lat:.6f},{self.max_lon:.6f}"


def bbox_from_center(lat: float, lon: float, radius_m: float) -> BoundingBox:
    """Calcola un bounding box quadrato centrato su (lat, lon) con il raggio dato in metri."""
    if radius_m <= 0:
        raise ValueError("Il raggio deve essere positivo")

    d_lat = math.degrees(radius_m / EARTH_RADIUS_M)
    lat_rad = math.radians(lat)
    # cos(lat) -> ai poli la correzione esploderebbe; teniamo un minimo di sicurezza.
    d_lon = math.degrees(radius_m / (EARTH_RADIUS_M * max(math.cos(lat_rad), 1e-6)))

    return BoundingBox(
        min_lat=lat - d_lat,
        min_lon=lon - d_lon,
        max_lat=lat + d_lat,
        max_lon=lon + d_lon,
    )


def bbox_from_center_rect(lat: float, lon: float, half_width_m: float, half_height_m: float) -> BoundingBox:
    """Bounding box rettangolare centrato su (lat, lon), con semi-lati in metri.

    Usa la stessa correzione cos(lat) della proiezione equirettangolare, così
    l'area proiettata mantiene esattamente le proporzioni richieste.
    """
    if half_width_m <= 0 or half_height_m <= 0:
        raise ValueError("I semi-lati devono essere positivi")

    d_lat = math.degrees(half_height_m / EARTH_RADIUS_M)
    lat_rad = math.radians(lat)
    d_lon = math.degrees(half_width_m / (EARTH_RADIUS_M * max(math.cos(lat_rad), 1e-6)))

    return BoundingBox(
        min_lat=lat - d_lat,
        min_lon=lon - d_lon,
        max_lat=lat + d_lat,
        max_lon=lon + d_lon,
    )
