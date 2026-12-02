"""Ricerca dei vicoli ciechi (vie senza uscita) nei dati stradali già parsati.

Un vicolo cieco è il tratto finale di una strada che termina in un nodo non
collegato a nessun'altra strada (né carrabile né pedonale). Il tratto va
dall'estremità libera fino al primo incrocio.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass

from pymap.parsing import ParsedData
from pymap.region import EARTH_RADIUS_M

# Categorie in cui cercare i vicoli; tutte le categorie contano per la connettività.
CANDIDATE_CATEGORIES = ("residential", "tertiary")


@dataclass
class DeadEnd:
    coords: list[tuple[float, float]]   # dall'incrocio all'estremità chiusa
    length_m: float
    distance_m: float                    # dall'estremità chiusa al punto di riferimento
    clearance_m: float = 0.0             # spazio libero oltre l'estremità (per il cerchio «V»)

    @property
    def end(self) -> tuple[float, float]:
        return self.coords[-1]


def _key(p: tuple[float, float]) -> tuple[float, float]:
    return (round(p[0], 7), round(p[1], 7))


def distance_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat = math.radians((a[0] + b[0]) / 2)
    dy = math.radians(b[0] - a[0]) * EARTH_RADIUS_M
    dx = math.radians(b[1] - a[1]) * EARTH_RADIUS_M * math.cos(lat)
    return math.hypot(dx, dy)


def _length(coords: list[tuple[float, float]]) -> float:
    return sum(distance_m(coords[i], coords[i + 1]) for i in range(len(coords) - 1))


def _seg_dist_m(p, a, b) -> float:
    """Distanza in metri del punto p dal segmento ab (piano locale centrato su p)."""
    k = math.cos(math.radians(p[0])) * EARTH_RADIUS_M
    def xy(q):
        return (math.radians(q[1] - p[1]) * k, math.radians(q[0] - p[0]) * EARTH_RADIUS_M)
    ax, ay = xy(a); bx, by = xy(b)
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / L2))
    return math.hypot(ax + t * dx, ay + t * dy)


def _clearance(end, tail_keys, parsed: ParsedData, radius_m: float = 60.0) -> float:
    """Distanza dall'estremità chiusa dalla linea più vicina (strada, ferrovia o corso
    d'acqua) che non sia il vicolo stesso."""
    best = radius_m
    dlat = math.degrees(radius_m / EARTH_RADIUS_M)
    groups = list(parsed.roads.values()) + list(parsed.railways.values()) + list(parsed.waterways.values())
    for lines in groups:
        for coords in lines:
            for i in range(len(coords) - 1):
                a, b = coords[i], coords[i + 1]
                if _key(a) in tail_keys and _key(b) in tail_keys:
                    continue
                if min(a[0], b[0]) > end[0] + dlat or max(a[0], b[0]) < end[0] - dlat:
                    continue
                best = min(best, _seg_dist_m(end, a, b))
    return best


def find_dead_ends(
    parsed: ParsedData,
    ref: tuple[float, float],
    max_distance_m: float = 500.0,
    min_length_m: float = 30.0,
    max_length_m: float = 120.0,
) -> list[DeadEnd]:
    """Vicoli ciechi entro `max_distance_m` da `ref`, lunghi tra min e max metri."""
    usage: Counter = Counter()
    for lines in parsed.roads.values():
        for coords in lines:
            for p in coords:
                usage[_key(p)] += 1
            # un anello chiuso non ha estremità libere
    result: list[DeadEnd] = []
    for cat in CANDIDATE_CATEGORIES:
        for coords in parsed.roads.get(cat, []):
            if len(coords) < 2 or _key(coords[0]) == _key(coords[-1]):
                continue
            for seq in (coords, coords[::-1]):
                end = seq[-1]
                if usage[_key(end)] != 1:
                    continue
                # risali dall'estremità libera fino al primo nodo condiviso (incrocio)
                tail = [end]
                for p in reversed(seq[:-1]):
                    tail.append(p)
                    if usage[_key(p)] > 1:
                        break
                else:
                    continue  # strada isolata: nessun incrocio, non è un vicolo
                tail.reverse()
                length = _length(tail)
                dist = distance_m(end, ref)
                if min_length_m <= length <= max_length_m and dist <= max_distance_m:
                    clear = _clearance(end, {_key(p) for p in tail}, parsed)
                    result.append(DeadEnd(tail, length, dist, clear))
    return result


def choose_dead_end(
    candidates: list[DeadEnd], ideal_distance_m: float = 200.0, min_clearance_m: float = 25.0
) -> DeadEnd | None:
    """Sceglie il vicolo più vicino alla distanza ideale dal riferimento (deterministico).

    Preferisce i vicoli con almeno `min_clearance_m` di spazio libero oltre la fine, così
    il cerchio «V» non copre altre strade; se nessuno lo ha, li considera tutti.
    """
    if not candidates:
        return None
    roomy = [d for d in candidates if d.clearance_m >= min_clearance_m] or candidates
    return min(roomy, key=lambda d: (abs(d.distance_m - ideal_distance_m), -d.length_m))
