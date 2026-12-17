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
