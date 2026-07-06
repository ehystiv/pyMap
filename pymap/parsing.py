"""Conversione della risposta JSON di Overpass in geometrie utilizzabili.

Risolve i riferimenti way -> nodi in liste di coordinate (lat, lon) e
categorizza ogni elemento per tipo, in modo da poterlo stilizzare
diversamente in fase di rendering.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

Coordinate = tuple[float, float]  # (lat, lon)
LineString = list[Coordinate]
Ring = list[Coordinate]
Polygon = list[Ring]  # primo anello = esterno, successivi = buchi

# Raggruppamento dei sottotipi OSM in categorie di stile.
ROAD_CATEGORIES: dict[str, set[str]] = {
    "motorway": {"motorway", "motorway_link", "trunk", "trunk_link"},
    "primary": {"primary", "primary_link"},
    "secondary": {"secondary", "secondary_link"},
    "tertiary": {"tertiary", "tertiary_link"},
    "residential": {"residential", "living_street", "unclassified", "service"},
    "path": {"pedestrian", "path", "footway", "cycleway", "track"},
}

WATERWAY_CATEGORIES: dict[str, set[str]] = {
    "river": {"river"},
    "canal": {"canal"},
    "stream": {"stream", "drain", "ditch"},
}

RAILWAY_CATEGORIES: dict[str, set[str]] = {
    "rail": {"rail", "narrow_gauge"},
    "subway": {"subway"},
    "tram": {"tram", "light_rail"},
}

ROAD_CATEGORY_ORDER = ["motorway", "primary", "secondary", "tertiary", "residential", "path"]
WATERWAY_CATEGORY_ORDER = ["river", "canal", "stream"]
RAILWAY_CATEGORY_ORDER = ["rail", "subway", "tram"]


def _categorize(value: str, mapping: dict[str, set[str]], default: str) -> str:
    for category, members in mapping.items():
        if value in members:
            return category
    return default


@dataclass
class ParsedData:
    roads: dict[str, list[LineString]] = field(default_factory=dict)
    waterways: dict[str, list[LineString]] = field(default_factory=dict)
    railways: dict[str, list[LineString]] = field(default_factory=dict)
    water_areas: list[Polygon] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not (self.roads or self.waterways or self.railways or self.water_areas)

    def counts(self) -> dict[str, int]:
        return {
            "roads": sum(len(v) for v in self.roads.values()),
            "waterways": sum(len(v) for v in self.waterways.values()),
            "railways": sum(len(v) for v in self.railways.values()),
            "water_areas": len(self.water_areas),
        }


def parse_osm_data(data: dict[str, Any]) -> ParsedData:
    """Converte gli elementi grezzi di Overpass in un ParsedData pronto per il rendering."""
    elements = data.get("elements", [])

    nodes: dict[int, Coordinate] = {}
    ways: dict[int, dict[str, Any]] = {}
    relations: list[dict[str, Any]] = []

    for el in elements:
        el_type = el.get("type")
        if el_type == "node":
            nodes[el["id"]] = (el["lat"], el["lon"])
        elif el_type == "way":
            ways[el["id"]] = el
        elif el_type == "relation":
            relations.append(el)

    def way_coords(way: dict[str, Any]) -> LineString:
        return [nodes[nid] for nid in way.get("nodes", []) if nid in nodes]

    roads: dict[str, list[LineString]] = defaultdict(list)
    waterways: dict[str, list[LineString]] = defaultdict(list)
    railways: dict[str, list[LineString]] = defaultdict(list)
    water_areas: list[Polygon] = []

    # Le way usate come membri di relation multipolygon non vanno ridisegnate
    # anche come linee separate.
    used_in_relations: set[int] = set()

    for rel in relations:
        tags = rel.get("tags", {})
        if tags.get("type") != "multipolygon" or tags.get("natural") != "water":
            continue

        outer_rings: list[Ring] = []
        inner_rings: list[Ring] = []
        for member in rel.get("members", []):
            if member.get("type") != "way" or member.get("ref") not in ways:
                continue
            used_in_relations.add(member["ref"])
            coords = way_coords(ways[member["ref"]])
            if len(coords) < 3:
                continue
            if member.get("role") == "inner":
                inner_rings.append(coords)
            else:
                outer_rings.append(coords)

        for outer in outer_rings:
            water_areas.append([outer, *inner_rings])

    for way_id, way in ways.items():
        if way_id in used_in_relations:
            continue

        tags = way.get("tags", {})
        coords = way_coords(way)

        if tags.get("natural") == "water":
            if len(coords) >= 3:
                water_areas.append([coords])
            continue

        if len(coords) < 2:
            continue

        if "highway" in tags:
            category = _categorize(tags["highway"], ROAD_CATEGORIES, default="residential")
            roads[category].append(coords)
        elif "waterway" in tags:
            category = _categorize(tags["waterway"], WATERWAY_CATEGORIES, default="stream")
            waterways[category].append(coords)
        elif "railway" in tags:
            category = _categorize(tags["railway"], RAILWAY_CATEGORIES, default="rail")
            railways[category].append(coords)

    parsed = ParsedData(
        roads=dict(roads),
        waterways=dict(waterways),
        railways=dict(railways),
        water_areas=water_areas,
    )
    logger.info("Elementi analizzati: %s", parsed.counts())
    return parsed
