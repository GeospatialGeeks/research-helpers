"""Planning-level railway alignment through mountains, on open elevation data (first used for the Karakoram line in
kkh-hazard/src/40_railway.py; generalised here so any project can plan a mountain section at 30 m).

Not an engineering design: a reproducible first answer to "where could the line go, how steep, how much of it in
tunnel or on viaduct, roughly what would it cost".

    from research_helpers import railplan
    res = railplan.plan(dem_tif, guide_line, start_xy, end_xy, band_km=15, cell=30, r_min_m=3000, grade_pct=2.5)
    res["profile"] (DataFrame per 100 m), res["structures"], res["summary"] (dict), res["line"] (LineString)

dem_tif must be in a metric projected CRS (e.g. the UTM zone); guide_line, start_xy and end_xy in that CRS.

Method
1. Horizontal: least-cost path on the DEM (averaged to `cell`) inside a band of `band_km` around the guide line
   (today's road or routed line: valleys are the only routes), cost = 1 + (slope / 12 deg)^2 + a penalty for climbing
   more than 50 m above the guide's own height nearby (a railway keeps to benches along valley sides).
2. Smoothing to the minimum curve radius of the design speed: resample to 50 m, moving average of growing window until
   the 2nd percentile of the 3-point radius over 250 m chords is >= r_min_m. R_min for speed v (km/h), cant e and
   cant deficiency I (mm): R = 11.8 v^2 / (e + I); 250 km/h with 150 + 100 mm gives about 2,950 m.
3. Vertical: dynamic programming over chainage (100 m) x height (1 m levels); the rail rises or falls at most
   grade_pct per step; a step costs open line within +-12 m of the ground (cut/embankment, cost growing with depth),
   tunnel deeper than 12 m below, viaduct higher than 12 m above (cost growing with pier height, none above 150 m).
4. Report: length, highest rail, steepest 5 km grade, open/tunnel/viaduct km, structures over 200 m, cost range.
"""
import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from shapely.geometry import LineString, Point

# US$ million per km, double-track high-speed line, 2024 prices, [low, high]: assumptions to vary. Open line from the
# World Bank (2019) China HSR average of 17-21 M$/km for 350 km/h lines, widened for mountain formation; tunnels and
# viaducts as multiples seen in Chinese and European mountain lines.
UNIT = {"open": (15, 30), "tunnel": (50, 110), "bridge": (30, 60)}
DESIGN = {"tunnel_depth_m": 12, "bridge_height_m": 12, "max_bridge_m": 150}


def r_min(v_kmh, cant_mm=150, deficiency_mm=100):
    """Minimum curve radius (m) for a speed, cant and allowed cant deficiency."""
    return 11.8 * v_kmh ** 2 / (cant_mm + deficiency_mm)


def _grid(dem_tif, bounds, cell):
    with rasterio.open(dem_tif) as r:
        win = rasterio.windows.from_bounds(*bounds, r.transform).round_offsets().round_lengths()
        h, w = max(int(win.height * abs(r.res[1]) / cell), 2), max(int(win.width * r.res[0] / cell), 2)
        z = r.read(1, window=win, out_shape=(h, w), resampling=Resampling.average, boundless=True, fill_value=-9999).astype("float64")
        tr = rasterio.windows.transform(win, r.transform) * rasterio.Affine.scale(win.width / w, win.height / h)
    z[z < -100] = np.nan
    return z, tr


def horizontal(dem_tif, guide, start, end, band_km, cell):
    from skimage.graph import route_through_array
    from rasterio.features import geometry_mask, rasterize
    from scipy.ndimage import distance_transform_edt
    band = guide.buffer(band_km * 1000)
    z, tr = _grid(dem_tif, band.bounds, cell)
    gy, gx = np.gradient(np.nan_to_num(z, nan=np.nanmean(z)), cell)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    cost = 1 + (slope / 12) ** 2
    rr = rasterize([(guide, 1)], out_shape=z.shape, transform=tr) > 0
    _, (iy, ix) = distance_transform_edt(~rr, return_indices=True)
    above = np.maximum(0, np.nan_to_num(z, nan=9999) - np.nan_to_num(z, nan=0)[iy, ix] - 50)
    cost += (above / 60) ** 2
    cost[~(~geometry_mask([band], z.shape, tr)) | ~np.isfinite(z)] = 1e6
    inv = ~tr
    rc = lambda p: tuple(int(v) for v in reversed(inv * tuple(p)))
    path, _ = route_through_array(cost, rc(start), rc(end), fully_connected=True, geometric=True)
    return np.array([tr * (c + 0.5, r_ + 0.5) for r_, c in path])


def smooth(xy, rmin):
    ln = LineString(xy); n = int(ln.length // 50)
    p = np.array([ln.interpolate(i * 50).coords[0] for i in range(n + 1)])
    for w in (1, 3, 5, 9, 13, 21, 31, 41, 61, 81, 121, 161, 241):
        if w >= len(p) // 3: break
        k = np.ones(w) / w
        q = np.column_stack([np.convolve(np.pad(p[:, i], w // 2, mode="edge"), k, "valid") for i in (0, 1)])
        q[0], q[-1] = p[0], p[-1]
        a, b, c = q[:-10], q[5:-5], q[10:]
        ab, bc, ca = np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1), np.linalg.norm(a - c, axis=1)
        area = np.abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])) / 2
        rad = ab * bc * ca / np.maximum(4 * area, 1e-9)
        if np.percentile(rad, 2) >= rmin: return q, w, float(np.percentile(rad, 2))
    return q, w, float(np.percentile(rad, 2))


def vertical(ground, step, grade, c):
    lo, hi = np.nanmin(ground) - 400, np.nanmax(ground) + 100
    H = np.arange(np.floor(lo), np.ceil(hi) + 1, 1.0)
    k = int(np.floor(grade / 100 * step)); n = len(ground)
    oc, tc, bc = (np.mean(UNIT[x]) for x in ("open", "tunnel", "bridge"))
    def stepcost(i):
        d = H - ground[i]
        tun = tc * (1 + np.maximum(0, -d - c["tunnel_depth_m"]) / 1500)
        bri = bc * (1 + np.maximum(0, d - c["bridge_height_m"]) / 40)
        cst = np.where(d < -c["tunnel_depth_m"], tun, np.where(d > c["bridge_height_m"], bri, oc * (1 + (np.abs(d) / c["tunnel_depth_m"]) ** 2)))
        cst = cst * step / 1000; cst[d > c["max_bridge_m"]] = 1e9
        return cst
    acc = stepcost(0).copy(); acc[np.abs(H - ground[0]) > 5] = 1e9
    back = np.zeros((n, len(H)), "int8")
    for i in range(1, n):
        best = np.full(len(H), np.inf); arg = np.zeros(len(H), "int8")
        for s in range(-k, k + 1):
            sh = np.roll(acc, s)
            if s > 0: sh[:s] = np.inf
            elif s < 0: sh[s:] = np.inf
            better = sh < best; best[better] = sh[better]; arg[better] = s
        acc = best + stepcost(i); back[i] = arg
    end = np.where(np.abs(H - ground[-1]) <= 5, acc, np.inf).argmin()
    prof = np.zeros(n, "int64"); prof[-1] = end
    for i in range(n - 1, 0, -1): prof[i - 1] = prof[i] - back[i, prof[i]]
    return H[prof]


def plan(dem_tif, guide, start, end, band_km=15, cell=30, r_min_m=3000, grade_pct=2.5, step=100.0, design=DESIGN):
    xy = horizontal(dem_tif, guide, start, end, band_km, cell)
    q, w, r2 = smooth(xy, r_min_m)
    ln = LineString(q); ch = np.arange(0, ln.length, step); pts = [ln.interpolate(s) for s in ch]
    with rasterio.open(dem_tif) as r:
        ground = np.array([v[0] for v in r.sample([(p.x, p.y) for p in pts])], float)
    ground[ground < -100] = np.nan; ground = pd.Series(ground).interpolate(limit_direction="both").values
    rail = vertical(ground, step, grade_pct, design)
    d = rail - ground
    kind = np.where(d < -design["tunnel_depth_m"], "tunnel", np.where(d > design["bridge_height_m"], "bridge", "open"))
    prof = pd.DataFrame({"chainage_km": ch / 1000, "x": [p.x for p in pts], "y": [p.y for p in pts], "ground_m": ground.round(1),
                         "rail_m": rail.round(1), "kind": kind, "grade_pct": np.r_[0, np.diff(rail) / step * 100].round(2)})
    runs = (prof.kind != prof.kind.shift()).cumsum()
    st = prof.groupby(runs).agg(kind=("kind", "first"), start_km=("chainage_km", "first"), end_km=("chainage_km", "last"),
                                x=("x", "mean"), y=("y", "mean"))
    st["length_km"] = (st.end_km - st.start_km + step / 1000).round(2)
    st = st[(st.kind != "open") & (st.length_km >= 0.2)].reset_index(drop=True)
    lens = {k: float(prof.kind.eq(k).sum() * step / 1000) for k in ("open", "tunnel", "bridge")}
    summ = {"length_km": round(ln.length / 1000, 1), "ruling_grade_pct": grade_pct, "r_min_target_m": round(r_min_m),
            "r_min_reached_m": round(r2), "start_m": round(ground[0]), "highest_rail_m": round(float(rail.max())), "end_m": round(ground[-1]),
            "steepest_5km_grade_pct": round(float(pd.Series(prof.grade_pct).rolling(50, center=True).mean().abs().max()), 2),
            **{f"{k}_km": round(v, 1) for k, v in lens.items()}, "tunnels_n": int((st.kind == "tunnel").sum()),
            "viaducts_n": int((st.kind == "bridge").sum()),
            "longest_tunnel_km": float(st[st.kind == "tunnel"].length_km.max()) if (st.kind == "tunnel").any() else 0.0,
            "cost_low_busd": round(sum(lens[k] * UNIT[k][0] for k in lens) / 1000, 1),
            "cost_high_busd": round(sum(lens[k] * UNIT[k][1] for k in lens) / 1000, 1)}
    return {"profile": prof, "structures": st, "summary": summ, "line": ln}
