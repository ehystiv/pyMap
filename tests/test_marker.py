"""Test del simbolo del Municipio."""

from PIL import Image

from pymap import cli, overpass

CENTER = (44.3530, 11.7147)


def _fake(monkeypatch):
    lat, lon = CENTER
    data = {"elements": [
        {"type": "node", "id": 1, "lat": lat - 0.003, "lon": lon},
        {"type": "node", "id": 2, "lat": lat + 0.003, "lon": lon},
        {"type": "way", "id": 10, "nodes": [1, 2], "tags": {"highway": "residential"}},
    ]}
    monkeypatch.setattr(overpass, "fetch_map_data", lambda bbox, **kw: data)


def test_municipio_center_in_svg_and_jpg(tmp_path, monkeypatch):
    _fake(monkeypatch)
    out = tmp_path / "m.svg"
    lat, lon = CENTER
    rc = cli.main(["--center", str(lat), str(lon), "--scale", "5000", "--a2-orientation", "landscape",
                   "--municipio-center", "--dpi", "50", "-o", str(out)])
    assert rc == 0
    assert 'id="municipio"' in out.read_text()
    img = Image.open(out.with_suffix(".jpg")).convert("RGB")
    w, h = img.size
    # nel quadrato del simbolo c'è il blu del Municipio
    box = img.crop((w // 2 - 10, h // 2 - 10, w // 2 + 10, h // 2 + 10))
    assert any(px[2] > px[0] + 40 for px in box.getdata())


def test_no_marker_by_default(tmp_path, monkeypatch):
    _fake(monkeypatch)
    out = tmp_path / "m.svg"
    lat, lon = CENTER
    cli.main(["--center", str(lat), str(lon), "--scale", "5000", "--svg-only", "-o", str(out)])
    assert 'id="municipio"' not in out.read_text()
