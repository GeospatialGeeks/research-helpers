# QGIS toolkit

Two modules, one for each side of the work:

| Module | Runs in | Does |
|---|---|---|
| `research_helpers.qgisprep` | the analysis environment (geopandas, rasterio) | polygon-only geometries, GeoPackages that QGIS can hold open, world files for design-tool exports |
| `research_helpers.qgis` | QGIS Python (`"C:/Program Files/QGIS 4.2.3/bin/python-qgis.bat"`) | build styled projects, layouts, checks, renders |

```python
import sys; from pathlib import Path
sys.path.insert(0, str(Path.home() / "dev/research-helpers/src"))
from research_helpers import qgis as qk
P, root = qk.start("EPSG:4326", "Title")                  # or a PROJ string for a custom projection
g = root.addGroup("Results")
l = qk.vec("data.gpkg", "units", "Plain name (units)"); qk.grad(l, "trend", breaks, colours, labels); qk.add(P, l, g)
r = qk.ras("relief.tif", "Relief"); qk.pseudo(r, 1, stops); qk.multiply(r); qk.add(P, r, g)
qk.add(P, qk.xyz(qk.LABELS, "Place labels (Esri)"), root.addGroup("Basemap"))
P.write("project.qgz"); qk.stop()
# later, in a fresh process:  qk.start(...); qk.check("project.qgz")
```

## Functions
- Project: `start` (once per process, reused after), `stop`, `add`, `set_view`, `rect_lonlat`.
- Layers: `vec` (with a filter), `ras`, `xyz` (basemaps: `LABELS`, `ESRI`).
- Symbology: `single`, `cat` (categories), `grad` (classes), `pseudo` (raster colour ramp), `paletted`, `label`
  (with a halo and a zoom limit), `dashed`, `multiply`.
- Output: `layout` (print layout: title, legend, scale bar, credits, PNG), `render` (PNG of the visible layers),
  `check` (re-read a saved project; fails on any invalid layer).
- Prep side: `qgisprep.polygons_only`, `qgisprep.write_gpkg`, `qgisprep.world_file`.

## Workflows in use, and where
| Workflow | Example |
|---|---|
| Styled analysis project from GeoTIFFs and GeoPackages: groups, plain names with units, sequential and diverging ramps, classes centred on zero | `south-asia-groundwater/src/07_qgis_project.py`; `commons-city/src/env/04_qgis_env.py` |
| Many projects from one script (cases) | `commons-city/src/env/04_qgis_env.py` (doab, karachi, isb) |
| Print layouts with legend, scale bar and credits, exported to PNG | `commons-city/src/karachi/14_qgis_project.py`, `src/isb/12_qgis_project.py` |
| Custom projection (equal-area, centred on the study area) | `third-pole/build/build_azadi_qgis.py`, `build_azadi_pack_qgis.py` |
| Brand or design layers as GIS: the logo's geometry in metres, styled in the palette | `third-pole/build/build_azadi_layers.py` + `build_azadi_qgis.py` |
| Designer pack: every layer on one fixed frame, SVG/PSD/PNG, world files to put edited exports back on the map | `third-pole/build/build_azadi_designer_pack.py` (uses the same rule as `qgisprep.world_file`) |
| Check every layer loads, in a fresh process | `qk.check` |
| Render a project to an image to check symbology, or for a guide | `qk.render` |
| Screenshot of the QGIS desktop for a guide | PowerShell window capture (see the azadi designer guide); needs the desktop |

## Lessons (each cost a crash or a wrong map once)
- One `QgsApplication` per process; restarting it crashes. `start` reuses it.
- A GeoPackage written with SQLite's WAL journal makes GDAL report "unable to open database file" when QGIS opens
  several of its layers; `write_gpkg` switches the file to `journal_mode=DELETE`.
- Mixed geometry types in a layer (a stray line from a dissolve) stop QGIS making a symbol: `polygons_only`.
- Graduated point sizes: `renderer.setSymbolSizes(a, b)`; looping over ranges crashed QGIS.
- Files open in QGIS desktop cannot be overwritten on Windows: close the project before rebuilding its layers.
- CARTO basemap tiles now need an API key and draw "API KEY REQUIRED": use `LABELS` (Esri).
- A custom PROJ projection shows as "Unknown CRS" in the status bar; the coordinates are still right.
- Design programs strip georeferencing; keep the canvas size fixed and use world files to restore it.

## Lessons from the QGIS book (November 2026)
- QGIS 4.2: the Custom XYZ connection makes an invalid layer; use `type=xyz&url=...` (as `xyz()` here does).
- Processing dialogs ignore `resize()`; `setMinimumSize()` works. Modal dialogs: open with a timer in one call,
  grab in the next. `iface.actionProjectProperties()` (no `showProjectProperties` in QGIS 4).
- Qt 6 names: `font.setBold(True)`, `Qgis.DistanceUnit.Kilometers`; layout items take mm; `setKeepLayerSet(True)`.
- Filtering a layer read from inside a zip (`/vsizip/...` + subset string) crashed QGIS; extract to GeoPackage first.
- `cat()` items are (value, label, colour); a wrong order silently gives black fills.
- Windows dark mode makes QGIS 4 dark even with the default theme; a profile `python/startup.py` that sets the Qt
  colour scheme to Light and the Fusion style fixes it.
- QuickOSM (`quickosm:downloadosmdataextentquery`) returns one layer per geometry type: check points AND polygons
  (Quetta hospitals: 16 points + 5 polygons). Whole-city `building` queries time out on public Overpass.
