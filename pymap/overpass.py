"""Costruzione ed esecuzione di query verso Overpass API."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

import requests

from pymap.region import BoundingBox

logger = logging.getLogger(__name__)

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# Alcuni mirror del servizio rifiutano (406) lo User-Agent di default delle
# librerie HTTP; un identificativo esplicito evita il blocco ed è comunque
# buona pratica verso un servizio pubblico gratuito.
USER_AGENT = "pymap/0.1 (tool CLI per generare mappe SVG da OSM; contatto: utente locale)"

# Sopra questa soglia rifiutiamo la richiesta prima ancora di contattare
# Overpass: aree troppo grandi vengono comunque respinte dal server (o vanno
# in timeout dopo lunga attesa), meglio fallire subito con un messaggio chiaro.
MAX_AREA_KM2 = 400.0

# Tipi di via considerati "strada" e loro raggruppamento per stile.
HIGHWAY_TYPES = [
    "motorway",
    "motorway_link",
    "trunk",
    "trunk_link",
    "primary",
    "primary_link",
    "secondary",
    "secondary_link",
    "tertiary",
    "tertiary_link",
    "residential",
    "living_street",
    "unclassified",
    "service",
    "pedestrian",
    "path",
    "footway",
    "cycleway",
    "track",
]

WATERWAY_TYPES = ["river", "stream", "canal", "drain", "ditch"]

RAILWAY_TYPES = ["rail", "tram", "subway", "light_rail", "narrow_gauge"]


class OverpassError(Exception):
    """Errore irrecuperabile nella comunicazione con Overpass API."""


class AreaTooLargeError(OverpassError):
    """L'area richiesta supera la soglia di sicurezza configurata."""


def build_query(
    bbox: BoundingBox,
    timeout_s: int = 60,
    include_trams: bool = True,
) -> str:
    """Costruisce la query Overpass QL per strade, corsi d'acqua e ferrovie."""
    bbox_str = bbox.as_overpass_bbox()

    highway_regex = "|".join(HIGHWAY_TYPES)
    waterway_regex = "|".join(WATERWAY_TYPES)

    if include_trams:
        railway_regex = "|".join(RAILWAY_TYPES)
    else:
        railway_regex = "rail"

    query = f"""
[out:json][timeout:{timeout_s}];
(
  way["highway"~"^({highway_regex})$"]({bbox_str});
  way["waterway"~"^({waterway_regex})$"]({bbox_str});
  way["natural"="water"]({bbox_str});
  relation["type"="multipolygon"]["natural"="water"]({bbox_str});
  way["railway"~"^({railway_regex})$"]({bbox_str});
);
out body;
>;
out skel qt;
""".strip()
    return query


def fetch_overpass(
    query: str,
    max_retries: int = 4,
    initial_backoff: float = 5.0,
    request_timeout: float = 90.0,
) -> dict[str, Any]:
    """Esegue la query su Overpass API con retry ed exponential backoff.

    Ritenta su errori transitori (406/429/500/502/503/504 - questi endpoint
    sono bilanciati su più mirror e uno occasionalmente instabile risponde
    con errori momentanei; rate limit; server occupato; errori di rete);
    fallisce subito su errori non recuperabili (400 - query malformata o
    area troppo grande, risposta non JSON).
    """
    backoff = initial_backoff

    for attempt in range(1, max_retries + 1):
        try:
            response = requests.post(
                OVERPASS_URL,
                data={"data": query},
                headers={"User-Agent": USER_AGENT},
                timeout=request_timeout,
            )
        except requests.Timeout as exc:
            if attempt == max_retries:
                raise OverpassError(
                    f"Timeout dopo {max_retries} tentativi: l'area potrebbe "
                    "essere troppo grande o Overpass è sovraccarico"
                ) from exc
            logger.warning(
                "Timeout richiesta Overpass (tentativo %d/%d), retry tra %.1fs",
                attempt, max_retries, backoff,
            )
            time.sleep(backoff)
            backoff *= 2
            continue
        except requests.RequestException as exc:
            raise OverpassError(f"Errore di rete verso Overpass: {exc}") from exc

        if response.status_code == 200:
            try:
                return response.json()
            except ValueError as exc:
                raise OverpassError("Risposta di Overpass non è JSON valido") from exc

        if response.status_code == 400:
            raise OverpassError(
                "Query rifiutata da Overpass (400): area troppo grande o "
                "sintassi non valida. Prova a ridurre il bounding box."
            )

        if response.status_code in (406, 429, 500, 502, 503, 504):
            if attempt == max_retries:
                raise OverpassError(
                    f"Overpass ha risposto {response.status_code} dopo "
                    f"{max_retries} tentativi (rate limit o server occupato). "
                    "Riprova più tardi o riduci l'area."
                )
            retry_after = response.headers.get("Retry-After")
            wait = float(retry_after) if retry_after else backoff
            logger.warning(
                "Overpass %d (tentativo %d/%d), retry tra %.1fs",
                response.status_code, attempt, max_retries, wait,
            )
            time.sleep(wait)
            backoff *= 2
            continue

        raise OverpassError(
            f"Overpass ha risposto con status {response.status_code}: "
            f"{response.text[:300]}"
        )

    raise OverpassError("Numero massimo di tentativi raggiunto senza successo")


def fetch_map_data(
    bbox: BoundingBox,
    timeout_s: int = 60,
    include_trams: bool = True,
    max_area_km2: float = MAX_AREA_KM2,
) -> dict[str, Any]:
    """Punto d'ingresso di alto livello: valida l'area, costruisce la query e la esegue."""
    area = bbox.area_km2()
    if area > max_area_km2:
        raise AreaTooLargeError(
            f"Area richiesta ({area:.1f} km^2) supera il limite di sicurezza "
            f"({max_area_km2:.1f} km^2). Riduci il bounding box o il raggio, "
            "oppure alza --max-area-km2 se sei sicuro di quello che fai."
        )

    query = build_query(bbox, timeout_s=timeout_s, include_trams=include_trams)
    logger.info("Interrogazione Overpass su bbox %s (%.2f km^2)", bbox.as_overpass_bbox(), area)
    return fetch_overpass(query, request_timeout=timeout_s + 30)
