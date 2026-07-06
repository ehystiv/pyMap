"""Geocodifica di nomi di luogo tramite Nominatim (OpenStreetMap).

Rispetta la usage policy di Nominatim: User-Agent identificativo obbligatorio
e massimo 1 richiesta al secondo (https://operations.osmfoundation.org/policies/nominatim/).
"""

from __future__ import annotations

import time

import requests

from pymap.region import BoundingBox

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "pymap/0.1 (tool CLI per generare mappe SVG da OSM; contatto: utente locale)"

# Timestamp dell'ultima richiesta, condiviso a livello di modulo, per far
# rispettare il limite di 1 req/s anche a chiamate consecutive.
_last_request_time: float = 0.0


class GeocodingError(Exception):
    """Sollevata quando la geocodifica di un luogo fallisce."""


def _respect_rate_limit() -> None:
    global _last_request_time
    elapsed = time.monotonic() - _last_request_time
    if elapsed < 1.0:
        time.sleep(1.0 - elapsed)
    _last_request_time = time.monotonic()


def geocode_place(query: str, timeout: float = 10.0) -> BoundingBox:
    """Risolve un nome di luogo nel suo bounding box tramite Nominatim.

    Restituisce il primo risultato. Solleva GeocodingError se non trovato
    o in caso di errore di rete/HTTP.
    """
    _respect_rate_limit()

    headers = {"User-Agent": USER_AGENT}
    params = {
        "q": query,
        "format": "json",
        "limit": 1,
    }

    try:
        response = requests.get(
            NOMINATIM_URL, params=params, headers=headers, timeout=timeout
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise GeocodingError(f"Richiesta a Nominatim fallita: {exc}") from exc

    try:
        results = response.json()
    except ValueError as exc:
        raise GeocodingError("Risposta di Nominatim non valida (non JSON)") from exc

    if not results:
        raise GeocodingError(f"Nessun risultato trovato per '{query}'")

    result = results[0]
    try:
        south, north, west, east = (float(x) for x in result["boundingbox"])
    except (KeyError, ValueError, TypeError) as exc:
        raise GeocodingError("Bounding box mancante o malformato nella risposta") from exc

    return BoundingBox(min_lat=south, min_lon=west, max_lat=north, max_lon=east)
