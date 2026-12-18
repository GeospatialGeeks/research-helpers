"""One cartographic language for every rail map and film (island-loop, subcontinent-loop, kkh-hazard): the palette,
how each kind of track is drawn, and the legend. A film or map that shows a railway imports this, so improvements made
for one project reach all of them, and no film goes out without a legend.

    from research_helpers import railstyle as rs
    rs.draw(ax, xy, "new")                     # one run of track in its style
    rs.legend(ax, kinds=["today", "rebuilt", "new", "tunnel"], extra=rs.CONTEXT, loc="lower left")

Kinds: today (existing track, upgraded), reopened (closed formation brought back), rebuilt (corridor rebuilt for higher
speed), new (new alignment), tunnel (new line mostly in tunnel, drawn hollow), bus (feeder bus, dotted).
Colours are the Okabe-Ito set where colour carries meaning (readable with colour-blind vision), on light paper.
"""
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
from matplotlib.lines import Line2D

PAPER, SEA, INK, MUTED, TRAIN = "#f6f3ec", "#dde6ea", "#1d1d1b", "#6b6b66", "#c8102e"
TODAY, REOPENED, REBUILT, NEW, NEW_EDGE, BUS = "#3a3a36", "#0072b2", "#0072b2", "#e69f00", "#7a4f00", "#6b5b45"
NETWORK, RAIL_TODAY, PROTECTED = "#b8b2a6", "#9a958a", "#1f9e6a"
LABEL = {"today": "today's track, upgraded", "reopened": "closed line reopened", "rebuilt": "corridor rebuilt for higher speed",
         "new": "new line", "tunnel": "new mountain line, mostly tunnel", "bus": "bus link"}


COL = {"today": TODAY, "reopened": REOPENED, "rebuilt": REBUILT, "new": NEW, "tunnel": NEW}
EDGE = {"new": NEW_EDGE, "tunnel": NEW_EDGE}
HOLLOW = {"tunnel"}


def register(kind, colour, label, edge=None, hollow=False):
    """A project's own kind of track (e.g. South Asia's grade-limited KKH alignment), drawn and legended like the rest.
    The shared kinds stay; a project adds what its geography needs."""
    COL[kind] = colour; LABEL[kind] = label
    if edge: EDGE[kind] = edge
    if hollow: HOLLOW.add(kind)


def draw(ax, xy, kind, lw=2.2, z=4):
    """Draw one run of track (N x 2 array) in its kind's style."""
    x, y = xy[:, 0], xy[:, 1]
    if kind == "bus":
        ax.plot(x, y, color=BUS, lw=lw * 0.65, ls=(0, (1, 1.4)), zorder=z, solid_capstyle="round"); return
    if kind in EDGE: ax.plot(x, y, color=EDGE[kind], lw=lw + 1.2, zorder=z, solid_capstyle="butt")
    ax.plot(x, y, color=COL[kind], lw=lw, zorder=z, solid_capstyle="butt")
    if kind in HOLLOW: ax.plot(x, y, color=PAPER, lw=lw * 0.4, zorder=z)


def handle(kind, lw=2.2, label=None):
    label = label or LABEL[kind]
    if kind == "bus": return Line2D([], [], color=BUS, lw=lw * 0.65, ls=(0, (1, 1.4)), label=label)
    col = COL[kind]
    eff = [pe.withStroke(linewidth=lw + 1.2, foreground=EDGE[kind])] if kind in EDGE else []
    if kind in HOLLOW:
        return Line2D([], [], color=PAPER, lw=lw * 0.4, label=label, path_effects=eff + [pe.withStroke(linewidth=lw, foreground=col), pe.Normal()])
    return Line2D([], [], color=col, lw=lw, label=label, path_effects=eff + ([pe.Normal()] if eff else []))


CONTEXT = [("network", "rest of the designed network"), ("railtoday", "railway today (OpenStreetMap)"), ("protected", "protected area"),
           ("station", "station"), ("train", "the train")]


def legend(ax, kinds, extra=CONTEXT, labels=None, loc="lower left", fontsize=5.8, title=None, landcover=None):
    """The legend every rail map and film carries: track kinds first, then context layers."""
    labels = labels or {}
    h = [handle(k, label=labels.get(k)) for k in kinds]
    for key, lab in extra:
        if key == "network": h.append(Line2D([], [], color=NETWORK, lw=0.9, label=lab))
        elif key == "railtoday": h.append(Line2D([], [], color=RAIL_TODAY, lw=0.4, label=lab))
        elif key == "protected": h.append(plt.Rectangle((0, 0), 1, 1, fc=PROTECTED, alpha=0.3, label=lab))
        elif key == "station": h.append(Line2D([], [], ls="", marker="o", ms=4, mfc="white", mec=INK, label=lab))
        elif key == "train": h.append(Line2D([], [], ls="", marker="o", ms=6, mfc=TRAIN, mec="white", label=lab))
    ncol = 1
    if landcover is not None:                                   # a second column: land cover under the line
        lc = landcover_handles(landcover)
        h = h + [Line2D([], [], ls="", label="")] * max(0, len(lc) + 1 - len(h))
        h = h + [Line2D([], [], ls="", label="land cover, ESA WorldCover 2021")] + lc; ncol = 2
        h += [Line2D([], [], ls="", label="")] * (len(h) % 2)
    lg = ax.legend(handles=h, loc=loc, ncol=ncol, columnspacing=1.0, fontsize=fontsize, frameon=True, facecolor=PAPER, edgecolor=INK, framealpha=0.94, title=title,
                   title_fontsize=fontsize + 0.4)
    lg.set_zorder(10); return lg


# Land cover under the railway: ESA WorldCover 2021 classes (FAO LCCS-based, the UN standard), muted so track and
# labels stay on top, light paper never dark. South Asia's distinctive ones kept: mangroves, snow and ice, wetland.
LANDCOVER = {10: ("#a9c79a", "tree cover"), 20: ("#d8d0a0", "shrubland"), 30: ("#e6e2b4", "grassland"),
             40: ("#f2deae", "cropland"), 50: ("#c98a7e", "built-up"), 60: ("#ebe5da", "bare or sparse"),
             70: ("#ffffff", "snow and ice"), 80: ("#c6dbe6", "water"), 90: ("#a9cfc6", "herbaceous wetland"),
             95: ("#6fa68e", "mangroves"), 100: ("#e3e8d4", "moss and lichen")}


def landcover_rgb(lc):
    """uint8 WorldCover codes -> float RGB (0-1), nodata as NaN-free zeros with an alpha of 0."""
    import numpy as np
    from matplotlib.colors import to_rgb
    rgb = np.zeros(lc.shape + (4,), float)
    for c, (col, _) in LANDCOVER.items():
        m = lc == c; rgb[m, :3] = to_rgb(col); rgb[m, 3] = 1
    return rgb


def landcover_handles(present=None):
    return [plt.Rectangle((0, 0), 1, 1, fc=col, ec="#8a8478", lw=0.3, label=lab) for c, (col, lab) in LANDCOVER.items()
            if present is None or c in present]
