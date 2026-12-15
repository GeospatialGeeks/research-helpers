"""Figure label placement: move overlapping text labels apart, with leader lines to their points.

Pure matplotlib (no adjustText). Used by the PhD review figures (keyword and collaboration networks, timeline).
"""

def repel(ax, texts, anchors=None, axis="xy", pad=2.0, iters=300, leader="#999999"):
    """Move text labels apart until their boxes no longer overlap (no extra dependency).

    ax: the axes; texts: matplotlib Text objects; anchors: (x, y) data points the labels belong to
    (a thin leader line is drawn when a label moves away from its point); axis: "xy", "x" or "y",
    the directions labels may move; pad: gap between labels in points.
    """
    import numpy as np
    fig = ax.figure
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    inv = ax.transData.inverted()
    px = pad * fig.dpi / 72
    pos = np.array([ax.transData.transform(t.get_position()) for t in texts], float)
    start = pos.copy()
    size = np.array([[b.width + px, b.height + px] for b in (t.get_window_extent(r) for t in texts)])
    for _ in range(iters):
        moved = False
        for i in range(len(texts)):
            for j in range(i + 1, len(texts)):
                d = pos[j] - pos[i]
                ox = (size[i, 0] + size[j, 0]) / 2 - abs(d[0])
                oy = (size[i, 1] + size[j, 1]) / 2 - abs(d[1])
                if ox <= 0 or oy <= 0:
                    continue
                moved = True
                if axis == "y" or (axis == "xy" and oy < ox):
                    s = np.sign(d[1]) or 1.0
                    pos[i, 1] -= s * oy / 2; pos[j, 1] += s * oy / 2
                else:
                    s = np.sign(d[0]) or 1.0
                    pos[i, 0] -= s * ox / 2; pos[j, 0] += s * ox / 2
        if not moved:
            break
    for t, p, p0, k in zip(texts, pos, start, range(len(texts))):
        t.set_position(inv.transform(p))
        if anchors is not None and np.hypot(*(p - p0)) > 0.6 * size[k, 1]:
            a = anchors[k]
            ax.plot([a[0], inv.transform(p)[0]], [a[1], inv.transform(p)[1]], color=leader, lw=0.3, zorder=t.get_zorder() - 0.5)
    return texts
