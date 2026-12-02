# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Cos'è

Tool CLI Python che genera mappe vettoriali **SVG** (strade, fiumi/laghi, ferrovie) da dati
OpenStreetMap interrogando Overpass API, e in automatico anche un **JPG in formato di stampa
A2** (420×594mm) della stessa mappa. Tutto il codice e i commenti nel repo sono in italiano.

## Comandi

```bash
# Setup ambiente
python3 -m venv .venv
source .venv/bin/activate
pip install -e .

# Esecuzione (comando installato, oppure senza installare il pacchetto)
pymap --place "Trastevere, Roma, Italia" -o output/trastevere.svg
python -m pymap.cli --bbox 41.8862 12.4644 41.8934 12.4740 -o output/quartiere.svg
```

Test con pytest in `tests/` (`pip install -e .[dev]` poi `pytest`). Nessun linter/formatter configurato.

## Architettura

Pipeline lineare orchestrata da `pymap/cli.py:main`, in cui ogni modulo ha una responsabilità
unica e passa i dati al successivo:

1. **Risoluzione area** (`region.py`, `geocode.py`) — l'area geografica arriva da uno dei tre
   modi mutuamente esclusivi (`--bbox` esplicito, `--center`+raggio, o `--place` geocodificato
   via Nominatim) e converge sempre in un `BoundingBox` (dataclass in `region.py`, validato e
   con controlli d'area/padding). `geocode.py` applica il rate limit di Nominatim (1 req/s,
   stato a livello di modulo in `_last_request_time`).
2. **Fetch dati OSM** (`overpass.py`) — `fetch_map_data` valida che l'area non superi
   `MAX_AREA_KM2` (400 km² di default) *prima* di interrogare Overpass, costruisce la query QL
   (`build_query`) e la esegue con retry ed exponential backoff su errori transitori
   (406/429/5xx — il 406 perché alcuni mirror rifiutano lo User-Agent di default delle
   librerie HTTP, da cui il `USER_AGENT` esplicito).
3. **Parsing** (`parsing.py`) — `parse_osm_data` risolve i riferimenti way→nodi in liste di
   coordinate (lat, lon) e categorizza ogni elemento (strade in 6 categorie di stile, corsi
   d'acqua in 3, ferrovie in 3; laghi/bacini come poligoni, anche con buchi da relation
   multipolygon). Il risultato è un `ParsedData` con dict `{categoria: [linestring, ...]}`.
4. **Proiezione** (`projection.py`) — `Projector` converte (lat, lon) in coordinate (x, y) su
   canvas piano, con proiezione equirettangolare (corretta per la latitudine media) o Mercator,
   preservando le proporzioni e centrando il contenuto col padding richiesto. Usata sia dal
   rendering SVG che da quello raster, quindi la geometria proiettata è identica in entrambi
   gli output.
5. **Output doppio, stessa geometria proiettata**:
   - `render.py` → SVG come stringa (path `<path>` con coordinate arrotondate a `--decimals`,
     un `<g>` per categoria con id/class dedicati per poter ristilizzare via CSS dopo).
   - `raster.py` → JPG raster A2 disegnato **direttamente con Pillow**, non con un
     rasterizzatore SVG esterno (scelta deliberata per non aggiungere dipendenze di sistema
     come rsvg-convert/cairosvg). Gli spessori linea sono definiti in millimetri (non px) così
     restano proporzionati a qualunque DPI; il tratteggio ferroviario è implementato a mano in
     `_dash_segments` (Pillow non supporta dash pattern nativamente).

Ordine di disegno (sia SVG che raster) sempre: laghi/bacini → corsi d'acqua → ferrovie →
strade → simboli (`marker.py`: il vicolo cieco trovato da `deadend.py`, poi il Municipio), e dentro ogni categoria dalla meno alla più importante, così le strade principali
finiscono sempre sopra.

`cli.py` è l'unico punto che conosce tutti i moduli e cablabile end-to-end; i moduli
sottostanti non si importano a vicenda se non per i tipi condivisi (`BoundingBox`,
`ParsedData`, `Projector`).

## Convenzioni del codice

- Tutti i moduli hanno `from __future__ import annotations` e type hint su firme pubbliche.
- Le eccezioni di dominio sono specifiche per modulo (`GeocodingError`, `OverpassError`,
  `AreaTooLargeError`) e vengono intercettate in `cli.py:main`, che stampa un messaggio
  d'errore su stderr e ritorna exit code 1 (mai stack trace grezzo all'utente finale).
- Le due "style config" (`render.StyleConfig` per SVG, `raster.RasterStyle` per il JPG) sono
  dataclass separate ma tenute in sync manualmente dai flag CLI in `cli.py` — se aggiungi
  un'opzione di stile, valuta se va propagata a entrambe.
