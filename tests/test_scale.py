"""Test della scala fissa (--scale)."""

import math

from pymap import cli, overpass
from pymap.projection import Projector
from pymap.raster import a2_pixel_size, ground_size_for_scale, _mm_to_px
from pymap.region import EARTH_RADIUS_M, bbox_from_center_rect

CENTER = (44.3530, 11.7147)


def _offset(lat, lon, east_m=0.0, north_m=0.0):
    d_lat = math.degrees(north_m / EARTH_RADIUS_M)
    d_lon = math.degrees(east_m / (EARTH_RADIUS_M * math.cos(math.radians(lat))))
    return lat + d_lat, lon + d_lon


def test_ground_size_a2_landscape_5000():
    w, h = ground_size_for_scale(5000, "landscape")
    assert math.isclose(w, 2850.0)  # (594 - 24) mm * 5000
    assert math.isclose(h, 1980.0)  # (420 - 24) mm * 5000


def test_1km_is_200mm_on_paper():
    dpi = 300
    w_m, h_m = ground_size_for_scale(5000, "landscape")
    bbox = bbox_from_center_rect(*CENTER, w_m / 2, h_m / 2)
    width_px, height_px = a2_pixel_size(dpi, "landscape")
    proj = Projector(bbox, width_px, height_px, padding=_mm_to_px(12, dpi))

    x0, y0 = proj.project(*CENTER)
    x1, _ = proj.project(*_offset(*CENTER, east_m=1000))
    _, y2 = proj.project(*_offset(*CENTER, north_m=1000))

    expected_px = _mm_to_px(200, dpi)  # 1000 m / 5000 = 200 mm
    assert abs((x1 - x0) - expected_px) < 0.5
    assert abs((y0 - y2) - expected_px) < 0.5
    # il centro geografico cade al centro del foglio
    assert abs(x0 - width_px / 2) < 0.5 and abs(y0 - height_px / 2) < 0.5


def test_cli_end_to_end(tmp_path, monkeypatch):
    lat, lon = CENTER
    e_lat, e_lon = _offset(lat, lon, east_m=500)
    fake = {"elements": [
        {"type": "node", "id": 1, "lat": lat, "lon": lon},
        {"type": "node", "id": 2, "lat": e_lat, "lon": e_lon},
        {"type": "way", "id": 10, "nodes": [1, 2], "tags": {"highway": "residential"}},
    ]}
    seen = {}

    def fake_fetch(bbox, **kwargs):
        seen["bbox"] = bbox
        return fake

    monkeypatch.setattr(overpass, "fetch_map_data", fake_fetch)
    out = tmp_path / "m.svg"
    rc = cli.main(["--center", str(lat), str(lon), "--scale", "5000",
                   "--a2-orientation", "landscape", "--dpi", "50", "-o", str(out)])
    assert rc == 0 and out.exists() and out.with_suffix(".jpg").exists()
    assert math.isclose(seen["bbox"].area_km2(), 2.85 * 1.98, rel_tol=0.01)


def test_shift_moves_center(tmp_path, monkeypatch):
    seen = {}

    def fake_fetch(bbox, **kwargs):
        seen["bbox"] = bbox
        return {"elements": []}

    monkeypatch.setattr(overpass, "fetch_map_data", fake_fetch)
    lat, lon = CENTER
    cli.main(["--center", str(lat), str(lon), "--scale", "5000", "--a2-orientation", "landscape",
              "--shift", "-500", "200", "--dpi", "50", "-o", str(tmp_path / "m.svg")])
    b = seen["bbox"]
    c_lat, c_lon = (b.min_lat + b.max_lat) / 2, (b.min_lon + b.max_lon) / 2
    exp_lat, exp_lon = _offset(lat, lon, east_m=-500, north_m=200)
    assert abs(c_lat - exp_lat) < 1e-9 and abs(c_lon - exp_lon) < 1e-9
