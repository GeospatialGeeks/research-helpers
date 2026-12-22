"""Closing card of big numbers over the final map (first made for the island-loop reel, Dec 2026): a translucent
paper panel, each row a large bold figure with a plain-words line under it, one row in the accent colour, and an
optional small note for any assumption.

    from research_helpers import statcard
    arts = statcard.draw(fig, (0.04, 0.2, 0.62, 0.62), [("5.39 million", "people within 25 km of a station"), ...],
                         accent=4, note="= yearly driving of ... (assumed)", big=21, small=11)
    for a in arts: a.set_visible(False)       # show at the end
"""
import matplotlib.pyplot as plt

PAPER, INK, MUTED, ACCENT, EDGE = "#f6f3ec", "#1d1d1b", "#6b6b66", "#c8102e", "#8a857a"


def draw(fig, rect, rows, accent=None, note=None, big=21, small=11, alpha=0.94, pad=0.03):
    x, y, w, h = rect
    arts = [fig.add_artist(plt.Rectangle((x, y), w, h, transform=fig.transFigure, fc=PAPER, ec=EDGE, lw=0.8, alpha=alpha, zorder=20))]
    n = len(rows); usable = h - 2 * pad - (0.02 if note else 0); step = usable / n          # rows spread to fill the panel
    for q, (b, s) in enumerate(rows):
        yy = y + h - pad - q * step
        arts.append(fig.text(x + pad, yy, b, fontsize=big, fontweight="bold", color=ACCENT if q == accent else INK, va="top", zorder=21))
        off = max(step * 0.40, big * 1.22 / 72 / fig.get_figheight())                  # subtitle never under the big number
        arts.append(fig.text(x + pad, yy - off, s, fontsize=small, color=MUTED, va="top", zorder=21))
    if note: arts.append(fig.text(x + pad, y + pad * 0.6, note, fontsize=small * 0.8, color=MUTED, va="bottom", zorder=21))
    fit(fig, arts[2:2 * n + 1:2] + (arts[-1:] if note else []), x + w - pad * 0.6)                 # subtitles and note: one shared size, never past the panel edge
    return arts


def fit(fig, texts, right, floor=0.75):
    """Shrink a group of texts by one common factor so none ends right of `right` (figure fraction). Same size for all
    keeps the card even; below `floor` the caller should shorten the wording instead (a warning is printed)."""
    r = fig.canvas.get_renderer(); W = fig.bbox.width; k = 1.0
    for t in texts:
        bb = t.get_window_extent(r); x0 = t.get_position()[0]
        if bb.x1 / W > right: k = min(k, (right - x0) / (bb.x1 / W - x0))
    if k < 1:
        if k < floor: print(f"statcard.fit: text needs {k:.2f}x, shorten it")
        for t in texts: t.set_fontsize(t.get_fontsize() * max(k, floor))
    return k


def wrap_balanced(text, width, spread=10, min_last=0.8):
    """Wrap to about `width` characters with no short last line: try widths width-spread..width+spread and keep the one
    with the fewest lines whose last line is at least `min_last` of the longest (else the fullest last line)."""
    import textwrap
    best = None
    for w in range(width - spread, width + 1):            # never wider than asked
        L = textwrap.wrap(text, w); fill = len(L[-1]) / max(map(len, L))
        key = (len(L), -(fill >= min_last), -fill)
        if best is None or key < best[0]: best = (key, "\n".join(L))
    return best[1]
