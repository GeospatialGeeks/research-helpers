"""Strategic transport planning models: corridor routing, running time, fleet, catchments, gravity and mode choice.

Region-agnostic; a project supplies the rasters, network and parameters. Equations are in docs/transport.md.

    from research_helpers import transport as tp
    cost = tp.cost_surface(landcover, tp.WORLDCOVER_COST, slope_pct=s, multipliers=[(protected, 8), (flood, 5)],
                           floors=[(bog, 15)], reuse=[(operating, 0.10), (former, 0.25)], outside=~land)
    path = tp.least_cost_path(cost, transform, a_xy, b_xy)
    t = tp.run_time(length_m, speed_ms, accel=0.6)
"""
import math

import numpy as np

# ESA WorldCover class -> routing cost (cropland = 1). High for habitat, carbon stores, built-up land and water.
WORLDCOVER_COST = {10: 4.0, 20: 2.0, 30: 1.2, 40: 1.0, 50: 6.0, 60: 1.5, 70: 50.0, 80: 40.0, 90: 12.0, 95: 12.0, 100: 8.0}
WORLDCOVER_NAME = {10: "tree cover", 20: "shrubland", 30: "grassland", 40: "cropland", 50: "built-up", 60: "bare",
                   70: "snow and ice", 80: "water", 90: "wetland", 95: "mangroves", 100: "moss and lichen"}


# ---------------------------------------------------------------- corridor routing
def cost_surface(classes, class_cost, slope_pct=None, slope_scale=2.0, multipliers=(), floors=(), reuse=(), outside=None,
                 default=2.0, blocked=1e6, time_weight=0.0):
    """Cell cost c = time_weight + c_class * (1 + (s/s0)^2) * prod(multipliers), raised to floors, then set to reuse values.

    multipliers: [(mask, factor)] e.g. protected areas, flood-prone cells; applied only where no reuse mask is set.
    floors: [(mask, minimum)] e.g. peat bog; reuse: [(mask, cost)] e.g. operating rail 0.1, former formation 0.25.
    """
    lut = np.full(256, default, float)
    for k, v in class_cost.items(): lut[k] = v
    c = lut[np.clip(classes, 0, 255).astype(int)]
    if slope_pct is not None: c *= 1 + (np.asarray(slope_pct, float) / slope_scale) ** 2
    reused = np.zeros(c.shape, bool)
    for m, _ in reuse: reused |= m
    for m, f in multipliers: c[m & ~reused] *= f
    for m, v in floors: c[m & ~reused] = np.maximum(c[m & ~reused], v)
    for m, v in reuse: c[m] = v                     # reuse cost replaces the terrain cost (formation already built)
    c = c + time_weight     # journey-time cost per unit length: every extra km of route costs every passenger, for ever
    if outside is not None: c[outside] = blocked
    return c


def least_cost_path(cost, transform, a_xy, b_xy):
    """Cells (row, col) of the least-cost 8-connected path between two map points (Dijkstra, diagonals x sqrt 2)."""
    from skimage.graph import MCP_Geometric
    inv = ~transform
    rc = lambda p: tuple(int(v) for v in inv * tuple(p))[::-1]
    a, b = rc(a_xy), rc(b_xy)
    m = MCP_Geometric(cost, fully_connected=True)
    m.find_costs([a], [b])
    return m.traceback(b)


def path_profile(path, cell_km, **layers):
    """Step lengths (km) along a path and the value of each layer at every step (for km-by-class tables)."""
    r = np.array([p[0] for p in path]); c = np.array([p[1] for p in path])
    step = np.hypot(np.diff(r), np.diff(c)) * cell_km
    return step, {k: v[r[1:], c[1:]] for k, v in layers.items()}


def path_line(path, transform):
    """A shapely LineString through cell centres."""
    from shapely.geometry import LineString
    return LineString([transform * (c + 0.5, r + 0.5) for r, c in path])


# ---------------------------------------------------------------- operations
def line_speed(lengths, speeds):
    """Harmonic-mean speed over parts of a segment: L / sum(L_k / v_k)."""
    L = sum(lengths); t = sum(l / v for l, v in zip(lengths, speeds) if l > 0)
    return L / t if t else max(speeds)


def run_time(length_m, speed_ms, accel=0.6):
    """Trapezoidal profile, start to stop: L/v + v/a if v is reached, else 2 sqrt(L/a). Seconds."""
    if length_m >= speed_ms ** 2 / accel:
        return length_m / speed_ms + speed_ms / accel
    return 2 * math.sqrt(length_m / accel)


def fleet(one_way_hours, headway_hours, turnaround_hours=1 / 6, reserve=0.10, loop=False):
    """Trainsets for a line served every headway in both directions (a loop circulates without turnaround)."""
    cycle = one_way_hours if loop else one_way_hours + turnaround_hours
    return math.ceil(2 * math.ceil(cycle / headway_hours) * (1 + reserve))


# ---------------------------------------------------------------- demand
def nearest_assign(points_xy, stations_xy, road_factor=1.3):
    """Index of the nearest station and road-equivalent distance (same units as input) for every point."""
    from scipy.spatial import cKDTree
    d, i = cKDTree(stations_xy).query(points_xy)
    return i, d * road_factor


def gravity(production, attraction, dist, beta=2.0, min_dist=0.0):
    """Production-constrained gravity model: T_ij = O_i A_j f(d_ij) / sum_k A_k f(d_ik), f(d) = d^-beta (0 below min_dist)."""
    O = np.asarray(production, float); A = np.asarray(attraction, float); d = np.asarray(dist, float)
    with np.errstate(divide="ignore"):
        f = np.where(d >= max(min_dist, 1e-9), d ** -beta, 0.0)
    np.fill_diagonal(f, 0.0)
    w = A[None, :] * f
    return O[:, None] * w / np.where(w.sum(1, keepdims=True) > 0, w.sum(1, keepdims=True), 1)


def logit_share(gc_a, gc_b, beta=0.035, asc=0.0):
    """Binary logit share of mode a against b on generalised cost: 1 / (1 + exp(beta (GC_a - GC_b) - asc))."""
    return 1 / (1 + np.exp(beta * (np.asarray(gc_a) - np.asarray(gc_b)) - asc))


def generalised_time(in_vehicle_min, wait_min=0.0, access_min=0.0, transfers=0, transfer_penalty=10.0, money=0.0, vot_per_hour=15.0):
    """Minutes: access + wait + in-vehicle + transfer penalties + money converted at the value of time."""
    return access_min + wait_min + in_vehicle_min + transfer_penalty * np.asarray(transfers) + 60 * np.asarray(money) / vot_per_hour


# ---------------------------------------------------------------- alignment engineering (horizontal, vertical, speed)

def resample_line(line, step_m=50.0):
    """Points every step_m along a shapely line. Returns (s, x, y): chainage in m and coordinates."""
    s = np.arange(0.0, line.length, step_m)
    s = np.append(s, line.length)
    xy = np.array([line.interpolate(v).coords[0] for v in s])
    return s, xy[:, 0], xy[:, 1]


def curvature_radius(x, y, step_m, window_m=800.0):
    """Horizontal radius (m) at each point from the circle through the points window_m/2 behind and ahead, after
    smoothing over the window. A routed raster path is a staircase at cell scale; the window removes that and keeps
    the curves a train actually follows. Straight = inf."""
    from scipy.ndimage import uniform_filter1d
    k = max(int(window_m / step_m / 2), 1)
    xs, ys = uniform_filter1d(x, 2 * k + 1, mode="nearest"), uniform_filter1d(y, 2 * k + 1, mode="nearest")
    i = np.arange(len(x)); a, b = np.clip(i - k, 0, len(x) - 1), np.clip(i + k, 0, len(x) - 1)
    ax, ay, bx, by = xs[a] - xs, ys[a] - ys, xs[b] - xs, ys[b] - ys
    cross = ax * by - ay * bx
    la, lb, lc = np.hypot(ax, ay), np.hypot(bx, by), np.hypot(bx - ax, by - ay)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = la * lb * lc / (2 * np.abs(cross))
    return np.where(np.isfinite(r), r, np.inf)


def curve_speed(radius_m, cant_mm=150.0, deficiency_mm=100.0, gauge_mm=1500.0):
    """Max speed (m/s) on a curve: v^2/R = g (cant + cant deficiency) / gauge. EN 13803 style limits: cant 150-180 mm,
    deficiency 100-150 mm (more with tilting trains). Lateral acceleration felt by the passenger is g * deficiency /
    gauge (0.65 m/s^2 at 100 mm), the ride-comfort limit."""
    return np.sqrt(radius_m * 9.81 * (cant_mm + deficiency_mm) / gauge_mm)


def radius_for_speed(v_ms, cant_mm=150.0, deficiency_mm=100.0, gauge_mm=1500.0):
    return v_ms ** 2 * gauge_mm / (9.81 * (cant_mm + deficiency_mm))


def speed_profile(s, v_limit, accel=0.6, decel=0.6, v_start=0.0, v_end=0.0):
    """Fastest speed (m/s) at each chainage s (m) under the limit, from rest to rest: forward pass with acceleration,
    backward pass with braking (v^2 = v0^2 + 2 a ds). Returns (v, time_s)."""
    v = np.minimum(np.asarray(v_limit, float), np.inf).copy(); v[0] = min(v[0], v_start); v[-1] = min(v[-1], v_end)
    ds = np.diff(s)
    for i in range(1, len(s)):
        v[i] = min(v[i], np.sqrt(v[i - 1] ** 2 + 2 * accel * ds[i - 1]))
    for i in range(len(s) - 2, -1, -1):
        v[i] = min(v[i], np.sqrt(v[i + 1] ** 2 + 2 * decel * ds[i]))
    vm = np.maximum((v[1:] + v[:-1]) / 2, 0.3)
    return v, float(np.sum(ds / vm))


def vertical_alignment(s, ground, max_grade=0.025, smooth_m=1500.0):
    """Formation level that follows the ground but never exceeds max_grade: smooth the ground, then clamp the grade
    in forward and backward passes and average them. Returns level (m); level - ground > 0 is fill (or viaduct),
    < 0 is cut (or tunnel). A strategic profile, not a designed one."""
    from scipy.ndimage import uniform_filter1d
    step = np.median(np.diff(s)) if len(s) > 1 else 1.0
    z = uniform_filter1d(np.asarray(ground, float), max(int(smooth_m / step), 1), mode="nearest")
    ds = np.diff(s)
    f, b = z.copy(), z.copy()
    for i in range(1, len(s)):
        f[i] = np.clip(f[i], f[i - 1] - max_grade * ds[i - 1], f[i - 1] + max_grade * ds[i - 1])
    for i in range(len(s) - 2, -1, -1):
        b[i] = np.clip(b[i], b[i + 1] - max_grade * ds[i], b[i + 1] + max_grade * ds[i])
    lv = (f + b) / 2
    for _ in range(3):   # averaging can break the limit slightly; re-clamp
        for i in range(1, len(s)):
            lv[i] = np.clip(lv[i], lv[i - 1] - max_grade * ds[i - 1], lv[i - 1] + max_grade * ds[i - 1])
    return lv


def structure_class(depth_m, soft=None, viaduct_fill_m=10.0, tunnel_cut_m=18.0):
    """0 at grade/earthworks, 1 viaduct (fill above viaduct_fill_m, or any fill over soft ground such as bog or
    floodplain), 2 tunnel (cut deeper than tunnel_cut_m). depth = level - ground."""
    c = np.zeros(len(depth_m), int)
    c[depth_m > viaduct_fill_m] = 1
    if soft is not None:
        c[np.asarray(soft, bool) & (depth_m > 0.5)] = 1
    c[depth_m < -tunnel_cut_m] = 2
    return c


# ---------------------------------------------------------------- timetable: clockface transfers and delay propagation

def transfer_wait(arr_min, dep_min, headway_min, min_connect=4.0):
    """Wait (min) at a junction on a clockface timetable: next departure at least min_connect after arrival."""
    w = (dep_min - arr_min - min_connect) % headway_min
    return w + min_connect


def delay_propagation(run_s, slack_s, p_delay=0.05, mean_delay_s=180.0, n=2000, seed=0):
    """Monte Carlo of one train along consecutive sections: on each section a primary delay happens with probability
    p_delay (exponential, mean mean_delay_s); recovery time slack_s per section absorbs delay. Returns arrays of
    final delay (s) and the share of runs arriving within 5 min (punctuality, PPM-5)."""
    rng = np.random.default_rng(seed)
    d = np.zeros(n)
    for r, sl in zip(run_s, slack_s):
        hit = rng.random(n) < p_delay
        d = np.maximum(d + np.where(hit, rng.exponential(mean_delay_s, n), 0.0) - sl, 0.0)
    return d, float(np.mean(d <= 300))


def section_utilisation(trains_per_hour, headway_min=3.0, buffer=1.25):
    """UIC 406-style occupancy: trains x minimum headway x buffer / 60. Above ~0.75 on mixed lines is congested."""
    return trains_per_hour * headway_min * buffer / 60.0


# ---------------------------------------------------------------- mode choice and carbon (shared by island-loop and subcontinent-loop)
def pivot_logit(base_shares, gc_new, gc_ref, beta, ref="rail"):
    """Incremental (pivot-point) logit: a new mode enters beside `ref` with weight s_ref * exp(-beta (GC_new - GC_ref));
    every existing mode keeps its weight. Returns {mode: share} including "new". No induced trips."""
    w = {m: np.asarray(s, float) for m, s in base_shares.items()}
    w["new"] = w[ref] * np.exp(-beta * (np.asarray(gc_new) - np.asarray(gc_ref)))
    tot = sum(w.values())
    return {m: v / tot for m, v in w.items()}


def diverted_pkm(trips, dist_km, base_shares, new_shares):
    """Passenger-km each existing mode loses to the new one."""
    return {m: float((np.asarray(trips) * (np.asarray(base_shares[m]) - new_shares[m]) * dist_km).sum()) for m in base_shares}


def train_g_pkm(kwh_per_seat_km, load_factor, grid_g_kwh):
    """g CO2 per passenger-km of an electric train: energy per seat-km / seats filled x grid intensity."""
    return kwh_per_seat_km / load_factor * grid_g_kwh


def ev_g_vkm(kwh_per_km, grid_g_kwh, charging_loss=0.12):
    """g CO2 per vehicle-km of a battery-electric car on the same grid."""
    return kwh_per_km * (1 + charging_loss) * grid_g_kwh


def breakeven_occupancy(car_g_vkm, train_g_per_pkm):
    """People per car at which the car matches the train per passenger-km."""
    return car_g_vkm / max(train_g_per_pkm, 1e-9)


def build_co2_t(km_by_structure, kt_per_km):
    """Construction CO2 (t) from km of each structure (open, viaduct, tunnel...) and kt CO2 per km for each."""
    return sum(km_by_structure[k] * kt_per_km[k] * 1e3 for k in km_by_structure)


def payback_years(build_t, saved_t_per_year):
    """Years for yearly savings to repay construction carbon (inf if nothing is saved)."""
    return build_t / saved_t_per_year if saved_t_per_year > 0 else float("inf")


def pivot_logit_multi(base_shares, gc_new, gc_modes, beta, similarity=None):
    """Pivot-point logit where the new mode competes with every existing mode, not one reference:
    weight_new = sum_m theta_m s_m exp(-beta (GC_new - GC_m)) / sum_m theta_m s_m * sum_m s_m, theta = similarity to the new
    mode (premium modes ~1, ordinary ~0.3). Existing modes keep their weights. Returns {mode: share} with "new"."""
    th = similarity or {m: 1.0 for m in base_shares}
    w = {m: np.asarray(s, float) for m, s in base_shares.items()}
    num = sum(th[m] * w[m] * np.exp(-beta * (np.asarray(gc_new) - np.asarray(gc_modes[m]))) for m in w)
    den = sum(th[m] * w[m] for m in w)
    w["new"] = num / np.where(den > 0, den, 1) * sum(w[m] for m in base_shares)
    tot = sum(w.values())
    return {m: v / tot for m, v in w.items()}


def outside_view(value, shortfall=0.5):
    """Reference-class correction (Flyvbjerg et al.): rail traffic averaged ~51 % below forecast."""
    return value * (1 - shortfall)
