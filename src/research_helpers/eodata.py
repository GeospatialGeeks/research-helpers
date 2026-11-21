"""A second route to the satellite and climate data usually read through Google Earth Engine.

    from research_helpers import eodata
    eodata.routes("COPERNICUS/S2_SR_HARMONIZED")
    items = eodata.search("COPERNICUS/S2_SR_HARMONIZED", bbox, "2024-06-01/2024-06-30")
    cube = eodata.load("COPERNICUS/S2_SR_HARMONIZED", bbox, "2024-06-01/2024-06-30", bands=["B04"], crs="EPSG:27700", resolution=10)

    python -m research_helpers.eodata check     tries one small request on every route and writes a table

The same data from another archive is not always the same numbers: processing versions, scaling and cloud masks differ.
Use compare() on a small area against stored Earth Engine values before mixing the two in one analysis.
"""
import csv
import sys
from dataclasses import dataclass, field
from pathlib import Path

PC = "https://planetarycomputer.microsoft.com/api/stac/v1"
AWS = "https://earth-search.aws.element84.com/v1"


@dataclass
class Route:
    """One way to get a dataset outside Earth Engine: kind (stac, earthaccess, url, cds, none) and its
    identifiers.
    """
    kind: str                 # stac, earthaccess, url, cds or none
    where: str                # STAC address, NASA short name, or URL pattern
    collection: str = ""
    bands: dict = field(default_factory=dict)    # Earth Engine band: band at this route
    note: str = ""


S2_BANDS = {b: b for b in ("B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B11", "B12", "SCL")}
S2_EE = {"B2": "B02", "B3": "B03", "B4": "B04", "B5": "B05", "B6": "B06", "B7": "B07", "B8": "B08", "B8A": "B8A", "B11": "B11", "B12": "B12", "SCL": "SCL"}
S2 = [Route("stac", PC, "sentinel-2-l2a", S2_EE, "Same ESA product. Earth Engine's harmonised version removes the 1000 offset added from January 2022, so check the offset."),
      Route("stac", AWS, "sentinel-2-l2a", {"B2": "blue", "B3": "green", "B4": "red", "B8": "nir", "B11": "swir16", "B12": "swir22", "SCL": "scl"}, "Second copy, on Amazon.")]
LANDSAT = [Route("stac", PC, "landsat-c2-l2", {"SR_B2": "blue", "SR_B3": "green", "SR_B4": "red", "SR_B5": "nir08", "SR_B6": "swir16", "SR_B7": "swir22", "ST_B10": "lwir11", "QA_PIXEL": "qa_pixel"}, "Same USGS Collection 2 Level 2. Filter by platform.")]
ERA5 = [Route("cds", "reanalysis-era5-land", note="Needs a free key from the Copernicus Climate Data Store in ~/.cdsapirc."),
        Route("stac", PC, "era5-pds", note="Global ERA5 at about 31 km, not ERA5-Land at 9 km.")]
CATALOGUE = {
    "COPERNICUS/S2_SR_HARMONIZED": S2, "COPERNICUS/S2_SR": S2,
    "COPERNICUS/S1_GRD": [Route("stac", PC, "sentinel-1-rtc", {"VV": "vv", "VH": "vh"}, "Terrain-corrected and linear power, whereas Earth Engine holds dB without terrain flattening. Not interchangeable without compare()."),
                          Route("stac", PC, "sentinel-1-grd", {"VV": "vv", "VH": "vh"}, "Unprocessed GRD: calibration needed.")],
    "LANDSAT/LC08/C02/T1_L2": LANDSAT, "LANDSAT/LC09/C02/T1_L2": LANDSAT, "LANDSAT/LE07/C02/T1_L2": LANDSAT, "LANDSAT/LT05/C02/T1_L2": LANDSAT,
    "LANDSAT/LT05/C01/T1_SR": LANDSAT, "LANDSAT/LE07/C01/T1_SR": LANDSAT, "LANDSAT/LC08/C01/T1_SR": LANDSAT,
    "MODIS/061/MOD10A1": [Route("stac", PC, "modis-10A1-061", {"NDSI_Snow_Cover": "NDSI_Snow_Cover"}), Route("earthaccess", "MOD10A1", note="NASA NSIDC. Needs a free Earthdata login.")],
    "MODIS/061/MYD10A1": [Route("stac", PC, "modis-10A1-061", note="Filter platform to Aqua."), Route("earthaccess", "MYD10A1", note="NASA NSIDC. Needs a free Earthdata login.")],
    "MODIS/061/MOD10A2": [Route("stac", PC, "modis-10A2-061")],
    "MODIS/061/MCD12Q1": [Route("stac", PC, "modis-12Q1-061")],
    "MODIS/006/MOD11A1": [Route("stac", PC, "modis-11A1-061", note="Collection 6.1 replaces 6.")],
    "COPERNICUS/DEM/GLO30_2024_1": [Route("stac", PC, "cop-dem-glo-30")],
    "NASA/NASADEM_HGT/001": [Route("stac", PC, "nasadem")],
    "ESA/WorldCover/v200": [Route("stac", PC, "esa-worldcover")],
    "GOOGLE/DYNAMICWORLD/V1": [Route("none", "", note="No full copy elsewhere. Use io-lulc-annual-v02 or esa-worldcover as stand-ins, and report the change.")],
    "projects/sat-io/open-datasets/landcover/ESRI_Global-LULC_10m_TS": [Route("stac", PC, "io-lulc-annual-v02")],
    "COPERNICUS/S5P/NRTI/L3_NO2": [Route("stac", PC, "sentinel-5p-l2-netcdf", note="Level 2 swaths: gridding is needed.")],
    "JRC/GSW1_4/GlobalSurfaceWater": [Route("stac", PC, "jrc-gsw")],
    "JRC/GSW1_0/GlobalSurfaceWater": [Route("stac", PC, "jrc-gsw", note="Newer version.")],
    "LARSE/GEDI/GEDI02_A_002_MONTHLY": [Route("earthaccess", "GEDI02_A", note="Footprint files; the monthly raster must be rebuilt.")],
    "LARSE/GEDI/GEDI04_B_002": [Route("earthaccess", "GEDI_L4B_Gridded_Biomass_V2_1_2299", note="ORNL DAAC.")],
    "ECMWF/ERA5_LAND/DAILY_AGGR": ERA5, "ECMWF/ERA5_LAND/MONTHLY_AGGR": ERA5,
    "NASA/GLDAS/V021/NOAH/G025/T3H": [Route("earthaccess", "GLDAS_NOAH025_3H", note="GES DISC.")],
    "NOAA/VIIRS/DNB/MONTHLY_V1/VCMSLCFG": [Route("url", "https://eogdata.mines.edu/nighttime_light/monthly/v10/", note="Colorado School of Mines. Needs a free login.")],
    "JRC/GHSL/P2023A/GHS_BUILT_V/2020": [Route("url", "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_BUILT_V_GLOBE_R2023A/")],
    "JRC/GHSL/P2023A/GHS_BUILT_H/2018": [Route("url", "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_BUILT_H_GLOBE_R2023A/")],
    "GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL": [Route("url", "https://source.coop/tge-labs/aef", note="Copy of the annual embeddings as cloud files.")],
    "GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED": [Route("none", "", note="No copy elsewhere. Use SCL from sentinel-2-l2a, which masks clouds less strictly, and compare.")],
    "UK/EA/ENGLAND_1M_TERRAIN/2022": [Route("url", "https://environment.data.gov.uk/survey", note="Environment Agency LiDAR, as tiles.")],
    "MERIT/DEM/v1_0_3": [Route("url", "https://hydro.iis.u-tokyo.ac.jp/~yamadai/MERIT_DEM/", note="Needs a free registration.")],
    "JAXA/ALOS/PALSAR/YEARLY/SAR/2020": [Route("stac", PC, "alos-palsar-mosaic")],
    "UMD/hansen/global_forest_change_2018_v1_6": [Route("url", "https://storage.googleapis.com/earthenginepartners-hansen/", note="Direct files, newer versions alongside.")],
    "COPERNICUS/Landcover/100m/Proba-V-C3/Global/2019": [Route("url", "https://land.copernicus.eu/en/products/global-dynamic-land-cover", note="Copernicus Land Service, and Zenodo record 3939050.")],
    "WWF/HydroSHEDS/v1/Basins/hybas_5": [Route("url", "https://www.hydrosheds.org/products/hydrobasins")],
    "GLIMS/current": [Route("url", "https://www.glims.org/download/")],
    "USDOS/LSIB_SIMPLE/2017": [Route("url", "https://geodata.state.gov/geonetwork/srv/eng/catalog.search", note="Or shared-geodata for boundaries used here.")],
}
# Added 2026-11-21 after a scan of every project (68 Earth Engine datasets in use, 23 had a route).
_LP = "NASA LP DAAC, needs a free Earthdata login."
CATALOGUE.update({
    # MODIS
    "MODIS/061/MCD19A2_GRANULES": [Route("earthaccess", "MCD19A2", note="MAIAC AOD tiles (HDF, large). For a point series use MERRA-2 aerosol (M2T1NXAER) instead: it assimilates MODIS AOD. " + _LP)],
    "MODIS/061/MOD11A2": [Route("stac", PC, "modis-11A2-061"), Route("earthaccess", "MOD11A2", note=_LP)],
    "MODIS/061/MOD13A2": [Route("stac", PC, "modis-13A1-061", note="500 m 16-day; Earth Engine's MOD13A2 is 1 km: aggregate."), Route("earthaccess", "MOD13A2", note=_LP)],
    "MODIS/061/MOD16A2GF": [Route("earthaccess", "MOD16A2GF", note=_LP)],
    "MODIS/061/MOD14A1": [Route("stac", PC, "modis-14A1-061"), Route("earthaccess", "MOD14A1", note=_LP)],
    "MODIS/061/MYD14A1": [Route("stac", PC, "modis-14A1-061", note="Filter platform to Aqua."), Route("earthaccess", "MYD14A1", note=_LP)],
    "FIRMS": [Route("url", "https://firms.modaps.eosdis.nasa.gov/api/area/", note="FIRMS API: free MAP_KEY; CSV of active fires by area and days.")],
    "ASTER/AST_L1T_003": [Route("earthaccess", "AST_L1T", note=_LP)],
    # Water, climate, reanalysis
    "NASA/GRACE/MASS_GRIDS_V04/MASCON_CRI": [Route("earthaccess", "TELLUS_GRAC-GRFO_MASCON_CRI_GRID_RL06.3_V4", note="NASA PO.DAAC NetCDF; one file for the whole record.")],
    "NASA/GRACE/MASS_GRIDS_V04/MASCON": [Route("earthaccess", "TELLUS_GRAC-GRFO_MASCON_GRID_RL06.3_V4", note="NASA PO.DAAC NetCDF.")],
    "NASA/GLDAS/V022/CLSM/G025/DA1D": [Route("earthaccess", "GLDAS_CLSM025_DA1_D", note="GES DISC.")],
    "ECMWF/ERA5/HOURLY": [Route("cds", "reanalysis-era5-single-levels", note="Copernicus CDS; key in ~/.cdsapirc.")],
    "ECMWF/ERA5_LAND/HOURLY": [Route("cds", "reanalysis-era5-land", note="For one point, 'reanalysis-era5-land-timeseries' is far faster.")],
    "UCSB-CHG/CHIRPS/DAILY": [Route("url", "https://data.chc.ucsb.edu/products/CHIRPS/v2.0/global_daily/", note="CAUTION: steps up 2-3x over Indian Punjab in 2009-10 (station inputs); check trends against ERA5-Land.")],
    "UCSB-CHG/CHIRPS/PENTAD": [Route("url", "https://data.chc.ucsb.edu/products/CHIRPS/v2.0/global_pentad/", note="Same caution as the daily product.")],
    "NASA/GDDP-CMIP6": [Route("stac", PC, "nasa-nex-gddp-cmip6"), Route("url", "https://nex-gddp-cmip6.s3.us-west-2.amazonaws.com/", note="AWS open data copy.")],
    "projects/sat-io/open-datasets/GLOBAL-GLACIER-MASS-LOSS/elevation-change": [Route("url", "https://www.sedoo.fr/theia-publication-products/?uuid=c428c5b9-df8f-4f86-9b75-e04c778e29b9", note="Hugonnet et al. 2021, original tiles.")],
    # Air quality
    "COPERNICUS/S5P/OFFL/L3_NO2": [Route("stac", PC, "sentinel-5p-l2-netcdf", note="Level 2 swaths: gridding is needed."), Route("earthaccess", "S5P_L2__NO2____HiR", note="GES DISC copy, Level 2.")],
    "projects/sat-io/open-datasets/GLOBAL-SATELLITE-PM25/ANNUAL": [Route("url", "https://sites.wustl.edu/acag/datasets/surface-pm2-5/", note="ACAG (Washington University) NetCDF, the original.")],
    "WRI/GPPD/power_plants": [Route("url", "https://datasets.wri.org/dataset/globalpowerplantdatabase", note="CSV.")],
    # Terrain, land
    "COPERNICUS/DEM/GLO30": [Route("stac", PC, "cop-dem-glo-30")],
    "USGS/GMTED2010_FULL": [Route("url", "https://edcintl.cr.usgs.gov/downloads/sciweb1/shared/topo/downloads/GMTED/", note="USGS tiles.")],
    "projects/sat-io/open-datasets/FABDEM": [Route("url", "https://data.bris.ac.uk/data/dataset/s5hqmjcdj8yo2ibzi9b4ew3sn", note="University of Bristol, original tiles.")],
    "projects/sat-io/open-datasets/DELTARES/deltadtm_v1": [Route("url", "https://data.4tu.nl/datasets/1da2e70f-6c4d-4b03-86bd-b53e789cc629", note="4TU (Deltares), original tiles.")],
    "ESA/WorldCover/v100": [Route("stac", PC, "esa-worldcover", note="Filter to 2020.")],
    "ESA/WorldCover/v200/2021": [Route("stac", PC, "esa-worldcover", note="Filter to 2021.")],
    "projects/sat-io/open-datasets/GLC-FCS30D/annual": [Route("url", "https://zenodo.org/records/8239305", note="Zenodo, original GeoTIFFs.")],
    "projects/sat-io/open-datasets/GLC-FCS30D/five-years-map": [Route("url", "https://zenodo.org/records/8239305")],
    "UMD/hansen/global_forest_change_2024_v1_12": [Route("url", "https://storage.googleapis.com/earthenginepartners-hansen/GFC-2024-v1.12/", note="Direct tiles.")],
    "projects/meta-forest-monitoring-okw37/assets/CanopyHeight": [Route("url", "https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/", note="Meta/WRI canopy height, AWS open data.")],
    "JAXA/ALOS/PALSAR/YEARLY/SAR_EPOCH": [Route("stac", PC, "alos-palsar-mosaic", note="Annual mosaics; Earth Engine's epoch product differs: compare().")],
    "LARSE/GEDI/GEDI02_B_002_MONTHLY": [Route("earthaccess", "GEDI02_B", note="Footprint files; the monthly raster must be rebuilt.")],
    "OpenLandMap/SOL/SOL_ORGANIC-CARBON_USDA-6A1C_M/v02": [Route("url", "https://zenodo.org/communities/openlandmap", note="Or SoilGrids: https://files.isric.org/soilgrids/latest/")],
    "OpenLandMap/SOL/SOL_TEXTURE-CLASS_USDA-TT_M/v02": [Route("url", "https://zenodo.org/communities/openlandmap")],
    # People and settlements
    "CIESIN/GPWv411/GPW_Population_Density": [Route("url", "https://www.earthdata.nasa.gov/data/projects/gpw", note="NASA SEDAC (now Earthdata); free login.")],
    "CIESIN/GPWv411/GPW_Population_Count": [Route("url", "https://www.earthdata.nasa.gov/data/projects/gpw")],
    "JRC/GHSL/P2023A/GHS_BUILT_S": [Route("url", "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_BUILT_S_GLOBE_R2023A/")],
    "JRC/GHSL/P2023A/GHS_POP": [Route("url", "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_POP_GLOBE_R2023A/")],
    "WorldPop/GP/100m/pop": [Route("url", "https://hub.worldpop.org/rest/data/pop", note="WorldPop REST API: GeoTIFF per country and year.")],
    "GOOGLE/Research/open-buildings-temporal/v1": [Route("url", "https://sites.research.google/gr/open-buildings/temporal/", note="Downloadable per region.")],
    # Hazards, water bodies, protected areas
    "JRC/CEMS_GLOFAS/FloodHazard/v2_1": [Route("url", "https://data.jrc.ec.europa.eu/collection/id-0054", note="JRC data catalogue.")],
    "WRI/Aqueduct_Flood_Hazard_Maps/V2": [Route("url", "https://www.wri.org/data/aqueduct-floods-hazard-maps")],
    "WWF/HydroSHEDS/v1/Basins/hybas_12": [Route("url", "https://www.hydrosheds.org/products/hydrobasins")],
    "WWF/HydroSHEDS/v1/FreeFlowingRivers": [Route("url", "https://www.hydrosheds.org/products/hydrorivers", note="Free-flowing rivers: figshare record of Grill et al. 2019.")],
    "WCMC/WDPA/current/polygons": [Route("url", "https://www.protectedplanet.net/en/thematic-areas/wdpa", note="Download or API with a free token.")],
    # Boundaries
    "FAO/GAUL/2015/level1": [Route("url", "https://www.geoboundaries.org/api/current/gbOpen/{ISO}/ADM1/", note="geoBoundaries API (boundaries differ from GAUL); shared-geodata holds the ones used here.")],
    "FAO/GAUL/2015/level2": [Route("url", "https://www.geoboundaries.org/api/current/gbOpen/{ISO}/ADM2/", note="As level 1.")],
    "WM/geoLab/geoBoundaries/600/ADM2": [Route("url", "https://www.geoboundaries.org/api/current/gbOpen/{ISO}/ADM2/", note="The same source.")],
    # Own uploads
    "projects/ee-ahmadammargeo/assets/tp_regions_v2_division": [Route("url", "~/dev/shared-geodata/data/third_pole/", note="The local source of the uploaded asset.")],
    "projects/ee-ahmadammargeo/assets/tp_regions_v2_range": [Route("url", "~/dev/shared-geodata/data/third_pole/", note="The local source of the uploaded asset.")],
})


def ee_available(project="ee-ahmadammargeo"):
    """True if Earth Engine answers a trivial request; False (with the reason printed) if not, e.g. in Restricted Mode."""
    try:
        import ee
        ee.Initialize(project=project)
        ee.Number(1).getInfo()
        return True
    except Exception as e:
        print("Earth Engine unavailable:", type(e).__name__, str(e)[:160])
        return False


def get(from_ee, fallback, label="", log=None):
    """Run from_ee(); if Earth Engine refuses (quota, Restricted Mode, outage), run fallback() instead.

    Returns (result, route) with route 'earth-engine' or 'fallback', and appends one line to `log` (a path) so every
    output records where its numbers came from. A fallback is usually a different product or version: run compare()
    on an overlap before mixing the two in one analysis.
    """
    import datetime
    route, why = "earth-engine", ""
    try:
        out = from_ee()
    except Exception as e:
        msg = str(e)
        ee_side = any(k in msg for k in ("Too Many Requests", "Restricted Mode", "quota", "not initialized", "Earth Engine", "429", "503"))
        if not ee_side:
            raise
        route, why = "fallback", f"{type(e).__name__}: {msg[:120]}"
        out = fallback()
    if log:
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M}\t{label}\t{route}\t{why}\n")
    return out, route


def era5_land_point(lon, lat, start, end, variables=("2m_temperature", "10m_u_component_of_wind", "10m_v_component_of_wind", "total_precipitation")):
    """Hourly ERA5-Land at one point from the CDS time-series service (fast; key in ~/.cdsapirc). Returns a DataFrame."""
    import tempfile
    import cdsapi
    import pandas as pd
    import xarray as xr
    f = Path(tempfile.mkdtemp()) / "era5land_point.zip"
    cdsapi.Client(quiet=True).retrieve("reanalysis-era5-land-timeseries", {"variable": list(variables), "location": {"longitude": lon, "latitude": lat},
                                                                          "date": [f"{start}/{end}"], "data_format": "netcdf"}, str(f))
    import zipfile
    frames = []
    if zipfile.is_zipfile(f):
        with zipfile.ZipFile(f) as z:
            for n in z.namelist():
                z.extract(n, f.parent); frames.append(xr.open_dataset(f.parent / n).to_dataframe())
    else:
        frames.append(xr.open_dataset(f).to_dataframe())
    return pd.concat(frames, axis=1)


def merra2_aod_point(lon, lat, day):
    """Daily mean MERRA-2 total aerosol optical depth at 550 nm (TOTEXTTAU, M2T1NXAER) at one point, read over OPeNDAP
    (only the needed values travel). Needs a free Earthdata login in ~/.netrc or ~/_netrc."""
    import earthaccess
    import xarray as xr
    earthaccess.login(strategy="netrc")
    g = earthaccess.search_data(short_name="M2T1NXAER", version="5.12.4", temporal=(day, day), count=1)
    url = [u["URL"] for u in g[0]["umm"]["RelatedUrls"] if "OPENDAP" in u.get("Subtype", "").upper()][0]   # cloud OPeNDAP (Hyrax)
    url = url.replace("https://", "dap4://")
    fs = earthaccess.get_requests_https_session()
    ds = xr.open_dataset(url, engine="pydap", session=fs)
    return float(ds.TOTEXTTAU.sel(lon=lon, lat=lat, method="nearest").mean())


def routes(gee_id):
    """Other routes to an Earth Engine dataset; KeyError if none is listed yet."""
    if gee_id not in CATALOGUE:
        raise KeyError(f"{gee_id} has no second route listed yet; add it to CATALOGUE")
    return CATALOGUE[gee_id]


def _client(route):
    """A STAC client for a route's catalogue."""
    import pystac_client
    return pystac_client.Client.open(route.where)


def _items(found, route):
    """Items from a search, under old and new versions of pystac-client, signed where the archive needs it."""
    items = found.items() if hasattr(found, "items") else found.get_items()
    if "planetarycomputer" not in route.where:
        return list(items)
    import planetary_computer
    return [planetary_computer.sign(x) for x in items]


def search(gee_id, bbox, datetime, route=0, **query):
    """STAC items for a bounding box in degrees (west, south, east, north) and a date range."""
    r = [x for x in routes(gee_id) if x.kind == "stac"][route]
    return _items(_client(r).search(collections=[r.collection], bbox=bbox, datetime=datetime, **query), r)


def load(gee_id, bbox, datetime, bands, crs, resolution, route=0, **query):
    """An xarray cube under the Earth Engine band names, read only for the box requested."""
    import odc.stac
    r = [x for x in routes(gee_id) if x.kind == "stac"][route]
    items = search(gee_id, bbox, datetime, route, **query)
    mapped = {b: r.bands.get(b, b) for b in bands}
    cube = odc.stac.load(items, bands=list(mapped.values()), bbox=bbox, crs=crs, resolution=resolution, chunks={})
    return cube.rename({v: k for k, v in mapped.items()})


def nasa_files(short_name, bbox, datetime, folder):
    """Download NASA granules with earthaccess. Needs a free Earthdata login."""
    import earthaccess
    earthaccess.login()
    found = earthaccess.search_data(short_name=short_name, bounding_box=tuple(bbox), temporal=tuple(datetime.split("/")))
    return earthaccess.download(found, str(folder))


def compare(a, b):
    """How far apart two aligned arrays are: pixels, bias, mean absolute difference and correlation."""
    import numpy as np
    a, b = np.asarray(a, float).ravel(), np.asarray(b, float).ravel()
    ok = np.isfinite(a) & np.isfinite(b)
    a, b = a[ok], b[ok]
    return dict(n=int(ok.sum()), bias=float((b - a).mean()), mae=float(abs(b - a).mean()), r=float(np.corrcoef(a, b)[0, 1]))


def check(out="eodata_routes.csv", bbox=(-6.0, 54.55, -5.9, 54.65), when="2022-06-01/2022-06-30"):
    """Try each route with a small real request, and record what happened. Keys are not needed for the check."""
    import urllib.error
    import urllib.request
    rows, seen = [], {}
    for gee_id, rs in CATALOGUE.items():
        for r in rs:
            key = (r.kind, r.where, r.collection)
            if key not in seen:
                try:
                    if r.kind == "stac":
                        c = _client(r)
                        col = c.get_collection(r.collection)
                        n = len(_items(c.search(collections=[r.collection], bbox=bbox, max_items=3), r))
                        seen[key] = f"ok: collection found, {n} sample items" if n else "collection found, no items for the test place"
                        del col
                    elif r.kind == "url":
                        q = urllib.request.Request(r.where, headers={"User-Agent": "Mozilla/5.0"})
                        seen[key] = f"ok: address answers {urllib.request.urlopen(q, timeout=30).status}"
                    elif r.kind == "earthaccess":
                        import earthaccess
                        seen[key] = f"ok: {earthaccess.search_datasets(short_name=r.where, count=1)[0]['umm']['ShortName']} listed; login needed to download"
                    elif r.kind == "cds":
                        seen[key] = "not tested: needs a free key"
                    else:
                        seen[key] = "no second route"
                except urllib.error.HTTPError as e:
                    seen[key] = f"server is there, login needed: {e.code}" if e.code in (401, 403) else f"FAILED: {e.code}"
                except Exception as e:
                    seen[key] = f"FAILED: {type(e).__name__} {str(e)[:80]}"
            rows.append(dict(gee_id=gee_id, kind=r.kind, where=r.collection or r.where, result=seen[key], note=r.note))
            print(gee_id, "|", r.kind, r.collection or r.where, "|", seen[key], flush=True)
    with open(out, "w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return rows


if __name__ == "__main__" and sys.argv[1:] == ["check"]:
    check(str(Path("eodata_routes.csv")))
