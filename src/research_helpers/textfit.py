"""Keep text in matplotlib frames readable: hide colliding labels by priority, and test a frame for overlaps.

    from research_helpers import textfit
    textfit.declutter(fig, [station_labels..., town_labels...], pad=2)    # earlier = more important; call per frame
    bad = textfit.check(fig, safe=(x0, y0, x1, y1), min_px=None)        # [] when clean
"""
import itertools


def _box(t, r, pad=0):
    b = t.get_window_extent(r)
    return (b.x0 - pad, b.y0 - pad, b.x1 + pad, b.y1 + pad)


def _hit(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _inside(a, b):
    return a[0] >= b[0] and a[1] >= b[1] and a[2] <= b[2] and a[3] <= b[3]


def declutter(fig, texts, pad=2, keep_inside_axes=True, blockers=()):
    """Show texts in priority order, hiding any that would touch an already shown one, a blocker artist
    (eg an inset axes) or, if keep_inside_axes, cross the edge of its own axes (a clipped label)."""
    r = fig.canvas.get_renderer(); shown = [tuple(bk.get_window_extent(r).extents) for bk in blockers]
    for t in texts:
        t.set_visible(True)
        if not t.get_text().strip(): continue
        b = _box(t, r, pad)
        ok = not any(_hit(b, s) for s in shown)
        if ok and keep_inside_axes and t.axes is not None:
            ok = _inside(b, tuple(t.axes.get_window_extent(r).extents))
        t.set_visible(ok)
        if ok: shown.append(b)


def check(fig, safe=None, ignore=(), frames=()):
    """Return a list of problems: pairs of visible texts that overlap, and texts leaving the figure or the safe
    rectangle (pixels, x0 y0 x1 y1). Texts inside the same axes that clip are checked against that axes."""
    r = fig.canvas.get_renderer(); W, H = fig.canvas.get_width_height()
    ts = [t for t in fig.findobj(lambda a: hasattr(a, "get_text") and hasattr(a, "get_window_extent"))
          if t.get_visible() and str(t.get_text()).strip() and t not in ignore and (t.axes is None or t.axes.get_visible())]
    ts = [t for t in ts if type(t).__name__ in ("Text", "Annotation")]
    bx = {t: _box(t, r) for t in ts}
    out = []
    for a, b in itertools.combinations(ts, 2):
        if _hit(bx[a], bx[b]): out.append(("overlap", a.get_text()[:40], b.get_text()[:40]))
    for fr in frames:                                     # figure-level text must not cross a map or panel frame
        e = tuple(fr.get_window_extent(r).extents)
        for t in ts:
            if t.axes is None and _hit(bx[t], e) and not _inside(bx[t], e): out.append(("crosses frame", t.get_text()[:40], ""))
    lim = safe or (0, 0, W, H)
    for t in ts:
        if not _inside(bx[t], lim): out.append(("outside", t.get_text()[:40], tuple(round(v) for v in bx[t])))
    return out
