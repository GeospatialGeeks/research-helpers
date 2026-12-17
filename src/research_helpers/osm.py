"""Country-scale OpenStreetMap layers read locally from a Geofabrik .osm.pbf with the GDAL OSM driver.

Overpass refuses whole countries (HTTP 502), so download the extract once (download.geofabrik.de) and read it here.

    from research_helpers import osm
    pbf = osm.download("europe/ireland-and-northern-ireland", "data/raw")
    rail = osm.railways(pbf, crs="EPSG:2157")          # operating, construction, disused, abandoned, preserved
    st = osm.stations(pbf, crs="EPSG:2157")
    wet = osm.wetlands(pbf, crs="EPSG:2157"); prot = osm.protected_areas(pbf, crs="EPSG:2157")
"""
import os
import re
import sys
import urllib.request
from pathlib import Path


def _gdal_env():
    share = Path(sys.prefix) / ("Library/share/gdal" if os.name == "nt" else "share/gdal")
    os.environ.setdefault("GDAL_DATA", str(share))
    os.environ["OSM_CONFIG_FILE"] = str(share / "osmconf.ini")


def download(region, folder, overwrite=False):
    """The Geofabrik extract for region (e.g. 'europe/ireland-and-northern-ireland'), downloaded once."""
    folder = Path(folder); folder.mkdir(parents=True, exist_ok=True)
    out = folder / (region.split("/")[-1] + "-latest.osm.pbf")
    if overwrite or not out.exists():
        urllib.request.urlretrieve(f"https://download.geofabrik.de/{region}-latest.osm.pbf", out)
    return out


def tag(other_tags, key):
    """Value of key in a GDAL 'other_tags' hstore string, or ''."""
    m = re.search(r'"' + re.escape(key) + r'"=>"([^"]*)"', other_tags or "")
    return m.group(1) if m else ""


def _read(pbf, layer, columns, bbox=None):
    """bbox (west, south, east, north) in degrees keeps only features inside it: Geofabrik extracts carry features of
    neighbouring countries (e.g. Scottish marine protected areas in the Ireland extract)."""
    _gdal_env()
    import geopandas as gpd
    g = gpd.read_file(str(pbf), layer=layer, columns=columns)
    if bbox is not None:
        from shapely.geometry import box
        g = g[g.geometry.notna() & g.geometry.within(box(*bbox))]
    return g


def railways(pbf, crs, running_only=True, keep_light_rail=False, bbox=None):
    """Railway lines with a status column: operating, construction, disused, abandoned (incl. razed, dismantled), preserved.

    Lifecycle prefixes (disused:railway=rail, abandoned:railway=rail) are recognised as well as railway=disused etc.
    Sidings, yards, spurs and crossovers are dropped when running_only.
    """
    g = _read(pbf, "lines", ["name", "railway", "other_tags"], bbox)
    ot = g["other_tags"].fillna(""); rw = g["railway"].fillna("")
    status = []
    for r, o in zip(rw, ot):
        if r in ("rail", "narrow_gauge") or (keep_light_rail and r == "light_rail"): status.append("operating")
        elif r == "construction": status.append("construction")
        elif r == "disused" or 'disused:railway"=>"rail' in o: status.append("disused")
        elif r in ("abandoned", "razed", "dismantled") or re.search(r'(abandoned|razed|dismantled):railway"=>"rail', o): status.append("abandoned")
        elif r == "preserved": status.append("preserved")
        else: status.append("")
    g["status"] = status
    g = g[g.status != ""].copy()
    for k in ("usage", "service", "gauge", "electrified", "tracks", "maxspeed"):
        g[k] = g["other_tags"].map(lambda s, k=k: tag(s, k))
    if running_only:
        g = g[~g["service"].isin(["yard", "siding", "spur", "crossover"])]
    return g.drop(columns=["other_tags"]).to_crs(crs)


def stations(pbf, crs, kinds=("station", "halt"), bbox=None):
    """Heavy-rail stations and halts (light rail and metro stations excluded)."""
    p = _read(pbf, "points", ["name", "other_tags"], bbox)
    rw = p["other_tags"].map(lambda s: tag(s, "railway"))
    keep = rw.isin(kinds) & ~p["other_tags"].fillna("").str.contains('"station"=>"light_rail"|"station"=>"subway"')
    p = p[keep].copy(); p["kind"] = rw[p.index]
    return p.drop(columns=["other_tags"]).to_crs(crs)


def wetlands(pbf, crs, bbox=None):
    """natural=wetland polygons with their wetland type (bog, fen, marsh, ...)."""
    m = _read(pbf, "multipolygons", ["name", "natural", "other_tags"], bbox)
    m = m[m["natural"].eq("wetland")].copy()
    m["wetland"] = m["other_tags"].map(lambda s: tag(s, "wetland") or "wetland")
    return m.drop(columns=["other_tags"]).to_crs(crs)


def protected_areas(pbf, crs, bbox=None):
    """boundary=protected_area / national_park and leisure=nature_reserve polygons with their designation."""
    m = _read(pbf, "multipolygons", ["name", "boundary", "leisure", "other_tags"], bbox)
    m = m[m["boundary"].isin(["protected_area", "national_park"]) | m["leisure"].eq("nature_reserve")].copy()
    m["designation"] = m["other_tags"].map(lambda s: tag(s, "designation") or tag(s, "protection_title"))
    return m.drop(columns=["other_tags"]).to_crs(crs)


ROAD_CLASSES = ("motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "service",
                "track", "cycleway", "footway", "path", "bridleway", "living_street", "pedestrian")


def roads(pbf, crs, classes=ROAD_CLASSES, bbox=None):
    """highway=* lines (including *_link) with their class, plus greenway/cycle-route flag. Used for severance and
    level-crossing counts where a new or reinstated railway meets the road and path network."""
    g = _read(pbf, "lines", ["name", "highway", "other_tags"], bbox)
    g = g[g["highway"].notna()].copy()
    g["highway"] = g["highway"].str.replace("_link", "", regex=False)
    g = g[g["highway"].isin(classes)]
    return g.drop(columns=["other_tags"]).to_crs(crs)
