"""Test della ricerca dei vicoli ciechi."""

import math

from pymap import cli, overpass
from pymap.deadend import choose_dead_end, find_dead_ends
from pymap.parsing import parse_osm_data
from pymap.region import EARTH_RADIUS_M

LAT, LON = 44.3530, 11.7147


def _pt(east_m, north_m):
    return (LAT + math.degrees(north_m / EARTH_RADIUS_M),
            LON + math.degrees(east_m / (EARTH_RADIUS_M * math.cos(math.radians(LAT)))))


def _data():
    pts = {1: _pt(-200, 0), 2: _pt(0, 0), 3: _pt(200, 0),   # via principale
           4: _pt(0, 60),                                     # vicolo cieco da 2, lungo 60 m
           5: _pt(100, 0), 6: _pt(100, 80), 7: _pt(200, 80),  # anello collegato: non è cieco
           8: _pt(-100, 0), 9: _pt(-100, -15)}                # moncone troppo corto (15 m)
    nodes = [{"type": "node", "id": k, "lat": v[0], "lon": v[1]} for k, v in pts.items()]
    ways = [
        {"type": "way", "id": 100, "nodes": [1, 8, 2, 5, 3], "tags": {"highway": "secondary"}},
        {"type": "way", "id": 101, "nodes": [2, 4], "tags": {"highway": "residential"}},
        {"type": "way", "id": 102, "nodes": [5, 6, 7, 3], "tags": {"highway": "residential"}},
        {"type": "way", "id": 103, "nodes": [8, 9], "tags": {"highway": "residential"}},
    ]
    return {"elements": nodes + ways}


def test_finds_only_real_dead_end():
    parsed = parse_osm_data(_data())
    found = find_dead_ends(parsed, (LAT, LON))
    assert len(found) == 1
    d = found[0]
    assert abs(d.length_m - 60) < 1
    assert abs(d.end[0] - _pt(0, 60)[0]) < 1e-9
    assert choose_dead_end(found) is d


def test_cli_draws_vicolo(tmp_path, monkeypatch):
    monkeypatch.setattr(overpass, "fetch_map_data", lambda bbox, **kw: _data())
    out = tmp_path / "m.svg"
    rc = cli.main(["--center", str(LAT), str(LON), "--scale", "5000", "--municipio-center",
                   "--vicolo", "--dpi", "50", "-o", str(out)])
    assert rc == 0
    assert 'id="vicolo"' in out.read_text()


def test_prefers_dead_end_with_room():
    from pymap.deadend import DeadEnd
    tight = DeadEnd([(0, 0), (0, 1)], 50, 200, clearance_m=10)
    roomy = DeadEnd([(0, 0), (0, 1)], 50, 260, clearance_m=40)
    assert choose_dead_end([tight, roomy]) is roomy
    assert choose_dead_end([tight]) is tight


def test_clearance_counts_railways():
    data = _data()
    rail = [_pt(-50, 75), _pt(50, 75)]   # ferrovia 15 m oltre la fine del vicolo
    data["elements"] += [{"type": "node", "id": 50 + i, "lat": p[0], "lon": p[1]} for i, p in enumerate(rail)]
    data["elements"].append({"type": "way", "id": 200, "nodes": [50, 51], "tags": {"railway": "rail"}})
    found = find_dead_ends(parse_osm_data(data), (LAT, LON))
    assert len(found) == 1 and abs(found[0].clearance_m - 15) < 1
