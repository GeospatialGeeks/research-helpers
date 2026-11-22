"""Building, checking and rendering styled QGIS projects and print layouts from Python (QGIS 4 / Qt6 API).

Shared across projects (commons-city, south-asia-groundwater, third-pole, ...). Run only in the QGIS Python
("C:/Program Files/QGIS 4.2.3/bin/python-qgis.bat"); data preparation for QGIS is research_helpers.qgisprep.
Guide: research-helpers/docs/qgis.md (every workflow used so far, with the script that does it).

Lessons built in (each cost a crash or a wrong map once):
- one QgsApplication per process: start() reuses it and clears the project; restarting it crashes;
- check a finished project by re-reading it in a fresh process (check()), not by trusting the build;
- several layers from one GeoPackage: write it with journal_mode=DELETE (qgisprep.write_gpkg), or GDAL logs
  "unable to open database file" while QGIS holds the file;
- one geometry type per layer (qgisprep.polygons_only), or QGIS cannot make a symbol;
- point sizes for graduated renderers: renderer.setSymbolSizes(a, b), not a loop over the ranges;
- custom projections: pass a PROJ string to start(); the status bar then says "Unknown CRS", which is fine;
- basemap labels: LABELS (Esri, no key); CARTO tiles now need an API key.

Cartographic rules learned in earlier strands and built in here:
- the map extent is the urban area, not whole rural tehsils (`rect_lonlat`);
- the layout map frame takes the extent's aspect ratio, so nothing is cropped or padded (`layout`);
- title above, scale bar and credits below the frame, legend to the right: nothing overlaps the map;
- raster legend headers such as "Band 1 (Gray)" are removed (`layout`, `hide_band_header`);
- the legend lists only the layers of that layout and is filtered to what is in view;
- classes are labelled in plain words by the caller (paletted / categorised items carry labels).

    from research_helpers import qgis as qk
    P, root = qk.start("EPSG:32643", "Title")
    l = qk.add(P, qk.ras(path, "name"), group); qk.pseudo(l, 1, stops)
    qk.layout(P, "name", [layers], "title", extent, png_path, credits)
"""
from qgis.core import (QgsApplication, QgsProject, QgsVectorLayer, QgsRasterLayer, QgsSymbol, QgsRendererCategory,
                       QgsCategorizedSymbolRenderer, QgsGraduatedSymbolRenderer, QgsRendererRange, QgsPalettedRasterRenderer,
                       QgsSingleBandPseudoColorRenderer, QgsColorRampShader, QgsRasterShader, QgsPalLayerSettings,
                       QgsVectorLayerSimpleLabeling, QgsTextFormat, QgsTextBufferSettings, QgsPrintLayout, QgsLayoutItemMap,
                       QgsLayoutItemLegend, QgsLayoutItemLabel, QgsLayoutPoint, QgsLayoutSize, QgsUnitTypes, QgsLayoutExporter,
                       QgsRectangle, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsLayoutItemScaleBar,
                       QgsSingleSymbolRenderer, QgsMapLayerLegendUtils, QgsLayoutItemPage, QgsReferencedRectangle, Qgis,
                       QgsLegendStyle, QgsLayoutItemShape)
from qgis.PyQt.QtGui import QColor, QFont
from qgis.PyQt.QtCore import Qt

_APP = None
ESRI = "type=xyz&url=https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/%7Bz%7D/%7By%7D/%7Bx%7D&zmax=19&zmin=0"
LABELS = "type=xyz&url=https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/%7Bz%7D/%7By%7D/%7Bx%7D&zmax=19&zmin=0"
CARTO_LABELS = LABELS   # older name; CARTO tiles now need an API key, so Esri reference labels (no key) are used


def start(crs, title):
    """Start QGIS without a GUI (once per process; later calls reuse it) and return a cleared project with the CRS
    and title set, and its layer-tree root. `crs` is an authority id ("EPSG:4326") or a PROJ string ("+proj=...")."""
    global _APP
    if _APP is None:
        _APP = QgsApplication([], False); _APP.initQgis()
    P = QgsProject.instance(); P.clear()
    P.setCrs(crs_of(crs))
    P.setTitle(title)
    return P, P.layerTreeRoot()


def stop():
    """Shut QGIS down."""
    _APP.exitQgis()


def vec(path, layer, name, subset=None):
    """A GeoPackage layer, checked valid, optionally filtered."""
    l = QgsVectorLayer(f"{path}|layername={layer}", name, "ogr")
    assert l.isValid(), (path, layer)
    if subset:
        l.setSubsetString(subset)
    return l


def ras(path, name):
    """A raster layer, checked valid."""
    l = QgsRasterLayer(str(path), name); assert l.isValid(), path; return l


def xyz(url, name):
    """An XYZ tile layer."""
    return QgsRasterLayer(url, name, "wms")


def add(P, layer, group, visible=True, expanded=False):
    """Add a layer to the project inside a legend group (appended at the bottom of the group)."""
    P.addMapLayer(layer, False); node = group.addLayer(layer); node.setItemVisibilityChecked(visible); node.setExpanded(expanded)
    return layer


def single(layer, fill=None, stroke="#000000", width=0.4, opacity=1.0, size=2.0, shape="circle"):
    """Single-symbol renderer for points, lines or polygons; fill None = hollow polygon."""
    s = QgsSymbol.defaultSymbol(layer.geometryType())
    gt = layer.geometryType()
    if gt == Qgis.GeometryType.Line:
        s.setColor(QColor(stroke)); s.setWidth(width)
    elif gt == Qgis.GeometryType.Point:
        s.setColor(QColor(fill or "#ffffff")); s.setSize(size); s.symbolLayer(0).setStrokeColor(QColor(stroke))
        try:
            s.symbolLayer(0).setShape(getattr(Qgis.MarkerShape, shape.capitalize()))
        except Exception:
            pass
    else:
        s.setColor(QColor(fill) if fill else QColor(0, 0, 0, 0)); s.symbolLayer(0).setStrokeColor(QColor(stroke)); s.symbolLayer(0).setStrokeWidth(width)
    s.setOpacity(opacity); layer.setRenderer(QgsSingleSymbolRenderer(s))


def cat(layer, field, items, width=1.0, size=2.5, opacity=0.7, outline=True):
    """Categorised renderer: items = [(value, label, colour, optional width or size)]."""
    cats = []; gt = layer.geometryType()
    for it in items:
        v, lab, col = it[:3]
        s = QgsSymbol.defaultSymbol(gt); s.setColor(QColor(col))
        if gt == Qgis.GeometryType.Line:
            s.setWidth(it[3] if len(it) > 3 else width)
        elif gt == Qgis.GeometryType.Point:
            s.setSize(it[3] if len(it) > 3 else size); s.symbolLayer(0).setStrokeColor(QColor("#000000"))
        else:
            if not outline:
                s.symbolLayer(0).setStrokeStyle(Qt.PenStyle.NoPen)
        cats.append(QgsRendererCategory(v, s, lab))
    layer.setRenderer(QgsCategorizedSymbolRenderer(field, cats))
    if gt == Qgis.GeometryType.Polygon:
        layer.setOpacity(opacity)          # layer opacity keeps legend swatches in full colour


def grad(layer, field, breaks, colours, labels, opacity=.75, outline=False):
    """Graduated polygon renderer with fixed class breaks."""
    rs = []
    for (lo, hi), c, lab in zip(zip(breaks[:-1], breaks[1:]), colours, labels):
        s = QgsSymbol.defaultSymbol(layer.geometryType()); s.setColor(QColor(c)); s.setOpacity(opacity)
        if not outline:
            s.symbolLayer(0).setStrokeStyle(Qt.PenStyle.NoPen)
        rs.append(QgsRendererRange(lo, hi, s, lab))
    layer.setRenderer(QgsGraduatedSymbolRenderer(field, rs))


def paletted(layer, items, opacity=.75, band=1):
    """Classified raster with labelled classes: items = [(value, label, colour)]."""
    cls = [QgsPalettedRasterRenderer.Class(v, QColor(c), lab) for v, lab, c in items]
    r = QgsPalettedRasterRenderer(layer.dataProvider(), band, cls); layer.setRenderer(r); layer.setOpacity(opacity)


def pseudo(layer, band, stops, opacity=.7, discrete=False):
    """Continuous (or discrete) raster colour ramp: stops = [(value, colour, label)]."""
    sh = QgsRasterShader(); ramp = QgsColorRampShader()
    ramp.setColorRampType(QgsColorRampShader.Type.Discrete if discrete else QgsColorRampShader.Type.Interpolated)
    ramp.setColorRampItemList([QgsColorRampShader.ColorRampItem(v, QColor(c), lab) for v, c, lab in stops])
    sh.setRasterShaderFunction(ramp)
    r = QgsSingleBandPseudoColorRenderer(layer.dataProvider(), band, sh); r.setOpacity(opacity); layer.setRenderer(r)


def label(layer, field, size=8, colour="#111", buffer=True, expression=False, min_scale=None):
    """Labels with a white halo; `min_scale` hides them when zoomed out beyond 1:min_scale."""
    s = QgsPalLayerSettings(); s.fieldName = field; s.isExpression = expression; s.enabled = True
    f = QgsTextFormat(); f.setFont(QFont("Arial")); f.setSize(size); f.setColor(QColor(colour))
    if buffer:
        b = QgsTextBufferSettings(); b.setEnabled(True); b.setSize(.8); b.setColor(QColor("white")); f.setBuffer(b)
    s.setFormat(f)
    if min_scale:
        s.scaleVisibility = True; s.maximumScale = 0; s.minimumScale = min_scale
    layer.setLabeling(QgsVectorLayerSimpleLabeling(s)); layer.setLabelsEnabled(True)


def rect_lonlat(bbox, crs):
    """A QgsRectangle in `crs` from a lon/lat box [w, s, e, n]."""
    t = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), crs_of(crs), QgsProject.instance())
    return t.transformBoundingBox(QgsRectangle(*bbox))


def crs_of(crs):
    """A QgsCoordinateReferenceSystem from an authority id or a PROJ string, refusing an invalid one.
    (QgsCoordinateReferenceSystem("+proj=...") is silently invalid; extents then stay in degrees and every map
    zooms into one pixel - the 2026-11-22 smog layouts.)"""
    c = QgsCoordinateReferenceSystem.fromProj(crs) if str(crs).startswith("+proj") else QgsCoordinateReferenceSystem(crs)
    if not c.isValid():
        raise ValueError(f"invalid CRS: {crs}")
    return c


def set_view(P, ext, crs):
    """Default project view extent."""
    P.viewSettings().setDefaultViewExtent(QgsReferencedRectangle(ext, crs_of(crs)))


def hide_band_header(model, node):
    """Drop raster legend nodes that are only a band header ("Band 1 (Gray)", "Band 3: ...")."""
    nodes = model.layerLegendNodes(node)
    keep = [i for i, n in enumerate(nodes) if not str(n.data(Qt.ItemDataRole.DisplayRole) or "").startswith("Band ")]
    if len(keep) < len(nodes):
        QgsMapLayerLegendUtils.setLegendNodeOrder(node, keep); model.refreshLayerLegend(node)


def layout(P, name, layers, title, ext, png, credits, legend_cols=1, seg_km=5, subtitle=None, dpi=150):
    """A3 landscape print layout: title (and subtitle) on top, map frame sized to the extent's aspect ratio, legend to
    the right, scale bar and credits under the map; exported to PNG. Returns the export result code."""
    lay = QgsPrintLayout(P); lay.initializeDefaults(); lay.setName(name)
    lay.pageCollection().page(0).setPageSize("A3", QgsLayoutItemPage.Orientation.Landscape)
    mm = QgsUnitTypes.LayoutMillimeters
    top, left, maxw, maxh = 24, 8, 300, 248
    ratio = ext.width() / ext.height()
    w, h = (maxw, maxw / ratio) if ratio > maxw / maxh else (maxh * ratio, maxh)
    m = QgsLayoutItemMap(lay); m.attemptMove(QgsLayoutPoint(left, top, mm)); m.attemptResize(QgsLayoutSize(w, h, mm))
    m.setCrs(P.crs()); m.setExtent(ext); m.setLayers(layers); m.setKeepLayerSet(True); m.setFrameEnabled(True); lay.addLayoutItem(m)
    t = QgsLayoutItemLabel(lay); t.setText(title); t.setFont(QFont("Arial", 17, 75)); t.attemptMove(QgsLayoutPoint(left, 5, mm))
    t.attemptResize(QgsLayoutSize(400, 9, mm)); lay.addLayoutItem(t)
    if subtitle:
        s2 = QgsLayoutItemLabel(lay); s2.setText(subtitle); s2.setFont(QFont("Arial", 10)); s2.attemptMove(QgsLayoutPoint(left, 14.5, mm))
        s2.attemptResize(QgsLayoutSize(400, 7, mm)); lay.addLayoutItem(s2)
    lg = QgsLayoutItemLegend(lay); lg.setLinkedMap(m); lg.setLegendFilterByMapEnabled(True); lg.setAutoUpdateModel(False)
    model = lg.model(); rootg = model.rootGroup(); rootg.removeAllChildren()
    for l in layers:
        if l.providerType() == "wms":
            continue                                            # basemaps are credited, not listed
        node = rootg.addLayer(l)
        if l.type() == Qgis.LayerType.Raster:
            hide_band_header(model, node)
    lg.setTitle("Legend"); lg.setColumnCount(legend_cols); lg.setSymbolHeight(3.5); lg.setSymbolWidth(6); lg.setWrapString("|")
    for st, size in ((QgsLegendStyle.Style.Title, 12), (QgsLegendStyle.Style.Group, 9), (QgsLegendStyle.Style.Subgroup, 9), (QgsLegendStyle.Style.SymbolLabel, 8)):
        tf = lg.rstyle(st).textFormat(); tf.setSize(size); lg.rstyle(st).setTextFormat(tf)
    lg.attemptMove(QgsLayoutPoint(left + w + 5, top, mm)); lay.addLayoutItem(lg)
    sb = QgsLayoutItemScaleBar(lay); sb.setLinkedMap(m); sb.setStyle("Single Box"); sb.setUnits(Qgis.DistanceUnit.Kilometers)
    sb.setNumberOfSegments(4); sb.setNumberOfSegmentsLeft(0); sb.setUnitsPerSegment(seg_km); sb.setUnitLabel("km"); sb.setHeight(2.5)
    sb.attemptMove(QgsLayoutPoint(left, top + h + 2.5, mm)); lay.addLayoutItem(sb)
    cr = QgsLayoutItemLabel(lay); cr.setText(credits); cr.setFont(QFont("Arial", 7))
    cr.attemptMove(QgsLayoutPoint(left, top + h + 17, mm)); cr.attemptResize(QgsLayoutSize(w, 8, mm)); lay.addLayoutItem(cr)
    lay.pageCollection().page(0).setPageSize(QgsLayoutSize(420, max(top + h + 27, 180), mm))   # page fits the map, no blank band
    P.layoutManager().addLayout(lay)
    e = QgsLayoutExporter(lay); s_ = QgsLayoutExporter.ImageExportSettings(); s_.dpi = dpi; s_.cropToContents = False
    r = e.exportToImage(str(png), s_); print(name, "export", r, flush=True)
    return r


# ---- added 2026-11-21: checks, rendering and small styling helpers shared by all projects --------------------------
def dashed(layer):
    """Dashed outline for a single-symbol polygon or line layer (e.g. 'not resolvable', a reference outline)."""
    sl = layer.renderer().symbol().symbolLayer(0)
    (sl.setStrokeStyle if hasattr(sl, "setStrokeStyle") else sl.setPenStyle)(Qt.PenStyle.DashLine)


def multiply(layer, opacity=0.6):
    """Blend a raster (e.g. hillshade) by multiplying, so it shades what is below instead of greying it."""
    from qgis.PyQt.QtGui import QPainter
    layer.setBlendMode(QPainter.CompositionMode.CompositionMode_Multiply); layer.renderer().setOpacity(opacity)


def check(qgz):
    """Re-read a saved project; return [(valid, feature count or '-', layer name)] and raise if any layer is invalid.
    Run it in a fresh process after building: a project can be written with layers that will not load."""
    P = QgsProject.instance(); P.read(str(qgz))
    out = [(l.isValid(), l.featureCount() if hasattr(l, "featureCount") else "-", l.name()) for l in P.mapLayers().values()]
    bad = [n for ok, _, n in out if not ok]
    if bad:
        raise RuntimeError(f"invalid layers in {qgz}: {bad}")
    return out


def render(P, png, extent=None, size=(1200, 900), background="white"):
    """Render the visible layers of a project to a PNG, to check symbology or for a guide's figure."""
    from qgis.core import QgsMapSettings, QgsMapRendererSequentialJob
    from qgis.PyQt.QtCore import QSize
    m = QgsMapSettings(); m.setDestinationCrs(P.crs()); m.setOutputSize(QSize(*size)); m.setBackgroundColor(QColor(background))
    m.setLayers([n.layer() for n in P.layerTreeRoot().findLayers() if n.isVisible()])
    m.setExtent(extent or P.viewSettings().defaultViewExtent())
    j = QgsMapRendererSequentialJob(m); j.start(); j.waitForFinished(); j.renderedImage().save(str(png))
    return png
