"""Preparing data for QGIS and for design tools, in the analysis environment (geopandas, rasterio).

The QGIS side is research_helpers.qgis. Guide: docs/qgis.md.

    from research_helpers import qgisprep as qp
    gdf["geometry"] = [qp.polygons_only(g) for g in gdf.geometry]
    qp.write_gpkg(gdf, "out.gpkg", "units")              # several layers per file, safe for QGIS
    qp.world_file("export.png", res=2500, x0=-4.5e6, y0=4.5e6, crs_wkt=wkt)   # put a design-tool export back on the map
"""
from pathlib import Path


def polygons_only(g):
    """Polygon parts of a geometry as one MultiPolygon (dissolves can leave stray lines; QGIS needs one type per layer)."""
    from shapely.geometry import MultiPolygon
    parts = getattr(g, "geoms", [g])
    return MultiPolygon([q for p in parts for q in (p.geoms if p.geom_type == "MultiPolygon" else [p]) if q.geom_type == "Polygon"])


def write_gpkg(gdf, path, layer):
    """Write (or replace) one layer of a GeoPackage, then switch the file to journal_mode=DELETE so QGIS can hold
    several layers of it open without 'unable to open database file'. Other layers in the file are kept."""
    import sqlite3
    gdf.to_file(path, layer=layer, driver="GPKG")
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA journal_mode=DELETE")
    return Path(path)


def world_file(image, res, x0, y0, crs_wkt=None):
    """World file for an image whose top-left corner is (x0, y0) in map units with pixels `res` wide (.pgw for PNG,
    .jgw for JPG, .tfw for TIFF), plus a .prj. Design programs strip map metadata on save; as long as the canvas size
    is unchanged, these two small files put an export back in place."""
    image = Path(image)
    ext = {".png": ".pgw", ".jpg": ".jgw", ".jpeg": ".jgw", ".tif": ".tfw", ".tiff": ".tfw"}[image.suffix.lower()]
    image.with_suffix(ext).write_text(f"{res}\n0\n0\n{-res}\n{x0 + res / 2}\n{y0 - res / 2}\n", encoding="ascii")
    if crs_wkt:
        image.with_suffix(".prj").write_text(crs_wkt, encoding="ascii")
    return image.with_suffix(ext)
