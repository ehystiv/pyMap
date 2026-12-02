"""Interfaccia a riga di comando di pymap."""

from __future__ import annotations

import argparse
import math
import logging
import sys
from pathlib import Path

from pymap import overpass
from pymap.geocode import GeocodingError, geocode_place
from pymap.deadend import choose_dead_end, find_dead_ends
from pymap.marker import Marker
from pymap.parsing import parse_osm_data
from pymap.projection import Projector
from pymap.raster import RasterStyle, ground_size_for_scale, render_raster, save_jpeg
from pymap.region import EARTH_RADIUS_M, BoundingBox, bbox_from_center, bbox_from_center_rect
from pymap.render import StyleConfig, render_svg

logger = logging.getLogger("pymap")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pymap",
        description=(
            "Genera una mappa vettoriale SVG (strade, fiumi, ferrovie) a partire "
            "da dati OpenStreetMap, interrogando Overpass API."
        ),
    )

    area = parser.add_mutually_exclusive_group(required=True)
    area.add_argument(
        "--bbox",
        nargs=4,
        type=float,
        metavar=("MIN_LAT", "MIN_LON", "MAX_LAT", "MAX_LON"),
        help="Bounding box esplicito.",
    )
    area.add_argument(
        "--center",
        nargs=2,
        type=float,
        metavar=("LAT", "LON"),
        help="Centro dell'area; richiede --radius o --radius-km.",
    )
    area.add_argument(
        "--place",
        type=str,
        metavar="NOME",
        help="Nome del luogo da geocodificare tramite Nominatim (es. \"Trastevere, Roma\").",
    )

    parser.add_argument(
        "--radius", type=float, default=None,
        help="Raggio in metri intorno a --center.",
    )
    parser.add_argument(
        "--radius-km", type=float, default=None,
        help="Raggio in chilometri intorno a --center (alternativa a --radius).",
    )
    parser.add_argument(
        "--shift", nargs=2, type=float, default=None, metavar=("EST_M", "NORD_M"),
        help=(
            "Sposta il centro di EST_M metri verso est e NORD_M metri verso nord "
            "(valori negativi: ovest/sud). Vale con --center e con --place insieme a --scale."
        ),
    )
    mun = parser.add_mutually_exclusive_group()
    mun.add_argument(
        "--municipio", nargs=2, type=float, default=None, metavar=("LAT", "LON"),
        help="Disegna il simbolo del Municipio nel punto indicato.",
    )
    mun.add_argument(
        "--municipio-place", default=None, metavar="LUOGO",
        help="Disegna il simbolo del Municipio nel luogo indicato (geocodificato con Nominatim).",
    )
    mun.add_argument(
        "--municipio-center", action="store_true",
        help="Disegna il simbolo del Municipio al centro della mappa.",
    )
    vic = parser.add_mutually_exclusive_group()
    vic.add_argument(
        "--vicolo", action="store_true",
        help="Evidenzia un vicolo cieco reale entro 500 m dal Municipio (o dal centro della mappa).",
    )
    vic.add_argument(
        "--vicolo-at", nargs=2, type=float, default=None, metavar=("LAT", "LON"),
        help="Evidenzia il vicolo cieco più vicino al punto indicato.",
    )
    parser.add_argument(
        "--scale", type=float, default=None, metavar="N",
        help=(
            "Scala fissa 1:N del JPG A2 (es. 5000). Con --center o --place calcola "
            "l'area che riempie il foglio a quella scala; sostituisce --radius."
        ),
    )
    parser.add_argument(
        "--bbox-pad", type=float, default=0.0,
        help="Espande il bbox risolto da --place di questa frazione della sua estensione (es. 0.1 = +10%%).",
    )

    canvas = parser.add_argument_group("canvas")
    canvas.add_argument("--width", type=int, default=1920, help="Larghezza canvas in px (default: 1920).")
    canvas.add_argument("--height", type=int, default=1080, help="Altezza canvas in px (default: 1080).")
    canvas.add_argument("--padding", type=float, default=30.0, help="Margine minimo in px (default: 30).")
    canvas.add_argument(
        "--projection", choices=["equirectangular", "mercator"], default="equirectangular",
        help="Proiezione da usare (default: equirectangular).",
    )

    style = parser.add_argument_group("stile")
    style.add_argument("--background-color", default="#ffffff", help="Colore di sfondo (default: #ffffff).")
    style.add_argument("--road-color", default="#4a4a4a", help="Colore delle strade (default: #4a4a4a).")
    style.add_argument("--road-width-scale", type=float, default=1.0, help="Moltiplicatore spessore strade.")
    style.add_argument("--water-color", default="#7fb3d5", help="Colore di fiumi/laghi (default: #7fb3d5).")
    style.add_argument("--water-width-scale", type=float, default=1.0, help="Moltiplicatore spessore corsi d'acqua.")
    style.add_argument("--rail-color", default="#555555", help="Colore delle ferrovie (default: #555555).")
    style.add_argument("--rail-dasharray", default="6,3", help="Tratteggio SVG delle ferrovie (default: '6,3').")
    style.add_argument("--rail-width-scale", type=float, default=1.0, help="Moltiplicatore spessore ferrovie.")
    style.add_argument("--decimals", type=int, default=2, help="Decimali di arrotondamento coordinate SVG (default: 2).")

    data = parser.add_argument_group("dati")
    data.add_argument("--timeout", type=int, default=60, help="Timeout query Overpass in secondi (default: 60).")
    data.add_argument(
        "--max-area-km2", type=float, default=overpass.MAX_AREA_KM2,
        help=f"Area massima consentita in km^2 (default: {overpass.MAX_AREA_KM2:.0f}).",
    )
    data.add_argument(
        "--no-trams", action="store_true",
        help="Escludi tram/subway/light_rail, includi solo railway=rail.",
    )

    raster = parser.add_argument_group("immagine JPG (A2)")
    raster.add_argument(
        "--svg-only", action="store_true",
        help="Genera solo l'SVG, salta la generazione del JPG in formato A2.",
    )
    raster.add_argument(
        "--jpg-output", default=None,
        help="Percorso del file JPG di output (default: come --output ma con estensione .jpg).",
    )
    raster.add_argument("--dpi", type=int, default=300, help="Risoluzione del JPG in DPI (default: 300).")
    raster.add_argument(
        "--a2-orientation", choices=["portrait", "landscape"], default="portrait",
        help="Orientamento del foglio A2 (default: portrait).",
    )
    raster.add_argument("--jpg-quality", type=int, default=90, help="Qualità JPEG 1-95 (default: 90).")

    parser.add_argument(
        "-o", "--output", default="output/map.svg",
        help="Percorso del file SVG di output (default: output/map.svg).",
    )
    parser.add_argument(
        "-v", "--verbose", action="count", default=0,
        help="Aumenta il livello di verbosità (-v, -vv).",
    )

    return parser


def _apply_shift(lat: float, lon: float, args: argparse.Namespace) -> tuple[float, float]:
    if not args.shift:
        return lat, lon
    east_m, north_m = args.shift
    new_lat = lat + math.degrees(north_m / EARTH_RADIUS_M)
    new_lon = lon + math.degrees(east_m / (EARTH_RADIUS_M * max(math.cos(math.radians(lat)), 1e-6)))
    logger.info("Centro spostato di %+.0f m est, %+.0f m nord: %.6f, %.6f", east_m, north_m, new_lat, new_lon)
    return new_lat, new_lon


def _bbox_for_scale(lat: float, lon: float, args: argparse.Namespace) -> BoundingBox:
    width_m, height_m = ground_size_for_scale(args.scale, args.a2_orientation)
    logger.info(
        "Scala 1:%.0f su A2 %s: area di %.0f x %.0f m",
        args.scale, args.a2_orientation, width_m, height_m,
    )
    return bbox_from_center_rect(lat, lon, width_m / 2, height_m / 2)


def _resolve_bbox(args: argparse.Namespace) -> BoundingBox:
    if args.scale is not None:
        if args.bbox:
            raise SystemExit("Errore: --scale non si usa con --bbox (usa --center o --place)")
        if args.radius is not None or args.radius_km is not None:
            raise SystemExit("Errore: --scale sostituisce --radius/--radius-km, non usarli insieme")
        if args.bbox_pad:
            raise SystemExit("Errore: --scale non si usa con --bbox-pad")
        if args.center:
            lat, lon = args.center
        else:
            logger.info("Geocodifica di '%s' tramite Nominatim...", args.place)
            place_bbox = geocode_place(args.place)
            lat = (place_bbox.min_lat + place_bbox.max_lat) / 2
            lon = (place_bbox.min_lon + place_bbox.max_lon) / 2
            logger.info("Centro risolto: %.6f, %.6f", lat, lon)
        lat, lon = _apply_shift(lat, lon, args)
        return _bbox_for_scale(lat, lon, args)

    if args.bbox:
        min_lat, min_lon, max_lat, max_lon = args.bbox
        return BoundingBox(min_lat=min_lat, min_lon=min_lon, max_lat=max_lat, max_lon=max_lon)

    if args.center:
        if args.radius is None and args.radius_km is None:
            raise SystemExit("Errore: --center richiede anche --radius o --radius-km")
        if args.radius is not None and args.radius_km is not None:
            raise SystemExit("Errore: specifica solo uno tra --radius e --radius-km")
        radius_m = args.radius if args.radius is not None else args.radius_km * 1000.0
        lat, lon = _apply_shift(*args.center, args)
        return bbox_from_center(lat, lon, radius_m)

    # args.place
    logger.info("Geocodifica di '%s' tramite Nominatim...", args.place)
    bbox = geocode_place(args.place)
    if args.bbox_pad:
        bbox = bbox.pad(args.bbox_pad)
    logger.info("Bounding box risolto: %s", bbox.as_overpass_bbox())
    return bbox


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    log_level = logging.WARNING
    if args.verbose == 1:
        log_level = logging.INFO
    elif args.verbose >= 2:
        log_level = logging.DEBUG
    logging.basicConfig(level=log_level, format="%(levelname)s: %(message)s")

    try:
        bbox = _resolve_bbox(args)
    except (ValueError, GeocodingError) as exc:
        print(f"Errore nella risoluzione dell'area: {exc}", file=sys.stderr)
        return 1

    logger.info(
        "Area selezionata: bbox=%s, ~%.2f km^2", bbox.as_overpass_bbox(), bbox.area_km2()
    )

    try:
        raw_data = overpass.fetch_map_data(
            bbox,
            timeout_s=args.timeout,
            include_trams=not args.no_trams,
            max_area_km2=args.max_area_km2,
        )
    except overpass.OverpassError as exc:
        print(f"Errore Overpass: {exc}", file=sys.stderr)
        return 1

    parsed = parse_osm_data(raw_data)
    counts = parsed.counts()
    logger.info("Elementi trovati: %s", counts)

    if parsed.is_empty():
        logger.warning(
            "Nessun dato trovato nell'area indicata: il file SVG conterrà solo lo sfondo. "
            "Verifica il bounding box o prova un'area diversa."
        )
    else:
        for category, count in counts.items():
            if count == 0:
                logger.info("Nessun elemento trovato per la categoria '%s'.", category)

    try:
        projector = Projector(
            bbox, width=args.width, height=args.height,
            padding=args.padding, mode=args.projection,
        )
    except ValueError as exc:
        print(f"Errore di proiezione: {exc}", file=sys.stderr)
        return 1

    style = StyleConfig(
        width=args.width,
        height=args.height,
        padding=args.padding,
        background_color=args.background_color,
        road_color=args.road_color,
        road_width_scale=args.road_width_scale,
        water_color=args.water_color,
        water_width_scale=args.water_width_scale,
        rail_color=args.rail_color,
        rail_dasharray=args.rail_dasharray,
        rail_width_scale=args.rail_width_scale,
        decimals=args.decimals,
    )

    markers: list[Marker] = []
    if args.municipio:
        markers.append(Marker(*args.municipio))
    elif args.municipio_place:
        try:
            mb = geocode_place(args.municipio_place)
        except GeocodingError as exc:
            print(f"Errore di geocodifica del Municipio: {exc}", file=sys.stderr)
            return 1
        markers.append(Marker((mb.min_lat + mb.max_lat) / 2, (mb.min_lon + mb.max_lon) / 2))
    elif args.municipio_center:
        markers.append(Marker((bbox.min_lat + bbox.max_lat) / 2, (bbox.min_lon + bbox.max_lon) / 2))
    for m in markers:
        logger.info("Municipio in %.6f, %.6f", m.lat, m.lon)

    vicolo = None
    if args.vicolo or args.vicolo_at:
        if args.vicolo_at:
            ref = tuple(args.vicolo_at)
            cands = find_dead_ends(parsed, ref, max_distance_m=150, min_length_m=10, max_length_m=400)
            pick = min(cands, key=lambda d: d.distance_m) if cands else None
        else:
            ref = (markers[0].lat, markers[0].lon) if markers else (
                (bbox.min_lat + bbox.max_lat) / 2, (bbox.min_lon + bbox.max_lon) / 2)
            cands = find_dead_ends(parsed, ref)
            pick = choose_dead_end(cands)
        if pick is None:
            logger.warning("Nessun vicolo cieco trovato: la mappa esce senza vicolo.")
        else:
            vicolo = pick.coords
            logger.info("Vicolo cieco: %d candidati, scelto uno lungo %.0f m a %.0f m (fine in %.6f, %.6f)",
                        len(cands), pick.length_m, pick.distance_m, *pick.end)

    svg = render_svg(parsed, projector, style, markers=markers, vicolo=vicolo)

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(svg, encoding="utf-8")

    print(f"SVG salvato in {output_path} ({counts['roads']} strade, "
          f"{counts['waterways']} corsi d'acqua, {counts['water_areas']} bacini, "
          f"{counts['railways']} ferrovie)")

    if not args.svg_only:
        jpg_path = Path(args.jpg_output) if args.jpg_output else output_path.with_suffix(".jpg")
        jpg_path.parent.mkdir(parents=True, exist_ok=True)

        raster_style = RasterStyle(
            dpi=args.dpi,
            orientation=args.a2_orientation,
            background_color=args.background_color,
            road_color=args.road_color,
            road_width_scale=args.road_width_scale,
            water_color=args.water_color,
            water_width_scale=args.water_width_scale,
            rail_color=args.rail_color,
            rail_width_scale=args.rail_width_scale,
            jpeg_quality=args.jpg_quality,
            projection=args.projection,
        )
        image = render_raster(parsed, bbox, raster_style, markers=markers, vicolo=vicolo)
        save_jpeg(image, str(jpg_path), quality=args.jpg_quality)
        print(f"JPG A2 ({image.width}x{image.height}px, {args.dpi} DPI) salvato in {jpg_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
