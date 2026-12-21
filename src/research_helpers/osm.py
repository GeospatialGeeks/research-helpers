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


# ---------------------------------------------------------------- fast single-pass extraction (pyosmium)
RAIL_KEYS = ("railway", "disused:railway", "abandoned:railway", "razed:railway", "construction:railway")


def fast_extract(pbf, bbox=None):
    """Railway lines, railway stations/halts and protected-area polygons from one .osm.pbf in a single streamed
    pass with pyosmium (C++ reader, tag filter before geometry building, multipolygons assembled from relations).
    Much faster than GDAL's OSM driver on large extracts because untagged objects are never turned into geometries.

    Returns three GeoDataFrames in EPSG:4326: rail (id, railway, status-tags, gauge, service, usage, electrified,
    voltage, tracks, maxspeed), stations
    (id, name, railway, station), protected (id, name, boundary, leisure, protect_class). bbox (W, S, E, N) clips.
    """
    import osmium, shapely.wkb, geopandas as gpd
    from shapely.geometry import box
    wkb = osmium.geom.WKBFactory(); rail, stn, prot = [], [], []
    tf = osmium.filter.KeyFilter(*RAIL_KEYS, "boundary", "leisure")
    fp = osmium.FileProcessor(str(pbf)).with_locations().with_areas(tf).with_filter(tf)
    for o in fp:
        t = o.tags
        try:
            if o.is_node():
                if t.get("railway") in ("station", "halt") and t.get("station") not in ("subway", "light_rail", "monorail"):
                    stn.append(dict(id=o.id, name=t.get("name:en") or t.get("name", ""), railway=t.get("railway"),
                                    geometry=shapely.wkb.loads(wkb.create_point(o), hex=True)))
            elif o.is_way():
                k = next((k for k in RAIL_KEYS if k in t), None)
                if k and (t.get(k) in ("rail", "narrow_gauge", "construction", "disused", "abandoned", "razed", "dismantled", "preserved") or k != "railway"):
                    rail.append(dict(id=o.id, key=k, railway=t.get(k), gauge=t.get("gauge", ""), service=t.get("service", ""),
                                     usage=t.get("usage", ""), name=t.get("name", ""),
                                     electrified=t.get("electrified", ""), voltage=t.get("voltage", ""),
                                     tracks=t.get("tracks", ""), maxspeed=t.get("maxspeed", ""),
                                     geometry=shapely.wkb.loads(wkb.create_linestring(o), hex=True)))
            elif o.is_area():
                if t.get("boundary") in ("protected_area", "national_park") or t.get("leisure") == "nature_reserve":
                    prot.append(dict(id=o.id, name=t.get("name:en") or t.get("name", ""), boundary=t.get("boundary", ""),
                                     leisure=t.get("leisure", ""), protect_class=t.get("protect_class", ""),
                                     geometry=shapely.wkb.loads(wkb.create_multipolygon(o), hex=True)))
        except Exception:
            continue                                   # broken geometry (missing nodes at extract edge): skip
    out = [gpd.GeoDataFrame(x, geometry="geometry", crs=4326) if x else gpd.GeoDataFrame(geometry=[], crs=4326) for x in (rail, stn, prot)]
    if bbox is not None:
        b = box(*bbox); out = [g[g.intersects(b)] for g in out]
    return tuple(out)
