import io
import json
import zipfile

import geopandas as gpd
from shapely.geometry import Point, Polygon


def _project(client, headers) -> int:
    return client.post("/api/projects", json={"name": "Test"}, headers=headers).json()["id"]


def _geojson(features) -> bytes:
    return json.dumps({"type": "FeatureCollection", "features": features}).encode()


def test_import_geojson_points_with_auto_fields(client, user_headers):
    pid = _project(client, user_headers)
    data = _geojson(
        [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [12.9, 41.46]},
             "properties": {"Indirizzo": "Via Roma", "Civico": 12, "UI": 8}},
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [12.91, 41.47]},
             "properties": {"Indirizzo": "Via Milano", "Civico": "3/A", "UI": "n.d."}},
            {"type": "Feature", "geometry": None, "properties": {"Indirizzo": "Senza geometria"}},
        ]
    )
    r = client.post(
        f"/api/projects/{pid}/buildings/import",
        files={"file": ("civici.geojson", data, "application/geo+json")},
        headers=user_headers,
    )
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["imported"] == 2
    assert result["skipped"] == 1
    assert any("unità immobiliari non leggibili" in w for w in result["warnings"])

    fc = client.get(f"/api/projects/{pid}/buildings", headers=user_headers).json()
    props = sorted((f["properties"] for f in fc["features"]), key=lambda p: p["address"])
    assert props[0]["address"] == "Via Milano" and props[0]["house_number"] == "3/A" and props[0]["units"] == 1
    assert props[1]["address"] == "Via Roma" and props[1]["house_number"] == "12" and props[1]["units"] == 8

    project = client.get(f"/api/projects/{pid}", headers=user_headers).json()
    assert project["building_count"] == 2
    assert project["unit_count"] == 9
    assert project["bbox"] == [12.9, 41.46, 12.91, 41.47]


def test_import_shapefile_zip_reprojects_polygons(client, user_headers, tmp_path):
    # Edificio in UTM 33N (EPSG:32633) vicino a Latina.
    square = Polygon([(330000, 4590000), (330020, 4590000), (330020, 4590020), (330000, 4590020)])
    gdf = gpd.GeoDataFrame({"n_ui": [5], "via": ["Corso Italia"]}, geometry=[square], crs=32633)
    shp = tmp_path / "edifici.shp"
    gdf.to_file(shp)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for f in tmp_path.iterdir():
            zf.write(f, f.name)

    pid = _project(client, user_headers)
    r = client.post(
        f"/api/projects/{pid}/buildings/import",
        files={"file": ("edifici.zip", buf.getvalue(), "application/zip")},
        headers=user_headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["imported"] == 1
    assert "32633" in r.json()["source_crs"]

    feature = client.get(f"/api/projects/{pid}/buildings", headers=user_headers).json()["features"][0]
    lon, lat = feature["geometry"]["coordinates"]
    expected = gpd.GeoSeries([square.representative_point()], crs=32633).to_crs(4326).iloc[0]
    assert abs(lon - expected.x) < 1e-6 and abs(lat - expected.y) < 1e-6
    assert feature["properties"]["units"] == 5
    assert feature["properties"]["address"] == "Corso Italia"

    footprints = client.get(f"/api/projects/{pid}/buildings/footprints", headers=user_headers).json()
    assert footprints["features"][0]["geometry"]["type"] == "MultiPolygon"


def test_import_explicit_field_and_replace(client, user_headers):
    pid = _project(client, user_headers)
    first = _geojson([{"type": "Feature", "geometry": {"type": "Point", "coordinates": [12.9, 41.4]}, "properties": {"abitazioni_tot": 4}}])
    r = client.post(
        f"/api/projects/{pid}/buildings/import",
        files={"file": ("a.geojson", first)},
        data={"units_field": "abitazioni_tot"},
        headers=user_headers,
    )
    assert r.json()["imported"] == 1
    second = _geojson([{"type": "Feature", "geometry": {"type": "Point", "coordinates": [13.0, 41.5]}, "properties": {}}] * 3)
    r = client.post(
        f"/api/projects/{pid}/buildings/import",
        files={"file": ("b.geojson", second)},
        data={"replace": "true", "default_units": "2"},
        headers=user_headers,
    )
    assert r.json()["imported"] == 3
    project = client.get(f"/api/projects/{pid}", headers=user_headers).json()
    assert project["building_count"] == 3
    assert project["unit_count"] == 6


def test_import_rejects_unknown_field_and_format(client, user_headers):
    pid = _project(client, user_headers)
    data = _geojson([{"type": "Feature", "geometry": {"type": "Point", "coordinates": [12.9, 41.4]}, "properties": {"a": 1}}])
    r = client.post(
        f"/api/projects/{pid}/buildings/import",
        files={"file": ("a.geojson", data)},
        data={"units_field": "manca"},
        headers=user_headers,
    )
    assert r.status_code == 422
    assert "manca" in r.json()["detail"]

    r = client.post(f"/api/projects/{pid}/buildings/import", files={"file": ("a.txt", b"ciao")}, headers=user_headers)
    assert r.status_code == 422


def test_import_without_crs_assumes_wgs84(client, user_headers):
    pid = _project(client, user_headers)
    gdf = gpd.GeoDataFrame({"x": [1]}, geometry=[Point(12.5, 41.9)])
    buf = io.BytesIO()
    gdf.to_file(buf, driver="GeoJSON")
    r = client.post(f"/api/projects/{pid}/buildings/import", files={"file": ("a.geojson", buf.getvalue())}, headers=user_headers)
    assert r.status_code == 200
    assert r.json()["imported"] == 1


def test_delete_buildings_and_cascade(client, user_headers):
    pid = _project(client, user_headers)
    data = _geojson([{"type": "Feature", "geometry": {"type": "Point", "coordinates": [12.9, 41.4]}, "properties": {}}])
    client.post(f"/api/projects/{pid}/buildings/import", files={"file": ("a.geojson", data)}, headers=user_headers)
    assert client.delete(f"/api/projects/{pid}/buildings", headers=user_headers).status_code == 204
    assert client.get(f"/api/projects/{pid}/buildings", headers=user_headers).json()["features"] == []
    assert client.get("/api/projects/999/buildings", headers=user_headers).status_code == 404
