"""Checks run on every captured frame or rendered still as it is made, so a problem is caught at the step that
caused it, not after a whole run. Used by tutorial captures (qgis_tutor), the code-casts and the rail films.

    from research_helpers import frame_qc as qc
    issues = qc.check(png, expect={"size": (1920, 1340), "map_box": (770, 262, 1915, 1290), "no_selection": True})
    qc.sheet(pngs, out)          # one contact sheet of a whole run, for a look at consistency

Checks (each only when its key is in expect):
  size          frame size matches the run (consistent framing)
  map_box       (x0, y0, x1, y1): the map area is not blank and not a single flat colour (map drawn)
  need_selection  the QGIS selection yellow is visible (a 'selected' step really shows it)
  no_selection  no QGIS selection yellow (#ffff00) left in the map area
  empty         the map area must be blank (frames before any layer is added)
  min_ink       share of non-background pixels in the map area is at least this (something is visible)
  max_ink       ... at most this (not a cluttered or wholly filled frame)
  forbid_words  words that must not appear in any visible window text (checked by the caller from widget text,
                since reading pixels for text is unreliable): pass the list of visible strings as "texts"
  contrast      minimum WCAG contrast between label colour pairs given as [(fg, bg), ...]
"""
import numpy as np
from PIL import Image


def _lum(hexcol):
    c = np.array([int(hexcol.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)])
    c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(fg, bg):
    a, b = sorted((_lum(fg), _lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def check(png, expect):
    im = np.asarray(Image.open(png).convert("RGB")).astype(int); issues = []
    H, W = im.shape[:2]
    if "size" in expect and (W, H) != tuple(expect["size"]):
        issues.append(f"size {W}x{H}, run uses {expect['size'][0]}x{expect['size'][1]}")
    if "map_box" in expect:
        x0, y0, x1, y1 = expect["map_box"]; m = im[y0:y1, x0:x1]
        bg = np.median(m.reshape(-1, 3), axis=0)
        ink = (np.abs(m - bg).sum(-1) > 40).mean()
        if expect.get("empty"):                        # a frame before any layer: the map must be blank
            if m.std() > 2: issues.append("map should be empty but shows something (a previous run's map?)")
        elif m.std() < 2: issues.append("map area is one flat colour: not drawn yet, or nothing visible")
        if expect.get("min_ink") is not None and ink < expect["min_ink"]: issues.append(f"map nearly empty ({ink:.1%} ink)")
        if expect.get("max_ink") is not None and ink > expect["max_ink"]: issues.append(f"map crowded ({ink:.1%} ink)")
        if expect.get("need_selection"):
            yel = ((m[..., 0] > 230) & (m[..., 1] > 230) & (m[..., 2] < 60)).mean()
            if yel < 0.002: issues.append("selection expected but not visible")
        if expect.get("no_selection"):
            yel = ((m[..., 0] > 240) & (m[..., 1] > 240) & (m[..., 2] < 40)).mean()
            if yel > 0.002: issues.append(f"selection yellow still on the map ({yel:.1%})")
    for w in expect.get("forbid_words", []):
        hits = [t for t in expect.get("texts", []) if w.lower() in str(t).lower()]
        if hits: issues.append(f"forbidden word '{w}' visible: {hits[:3]}")
    for fg, bg in expect.get("contrast", []):
        r = contrast(fg, bg)
        if r < 3: issues.append(f"low contrast {fg} on {bg}: {r:.1f}:1 (want >= 3 for map labels, 4.5 for text)")
    return issues


def sheet(pngs, out, cols=4, w=480):
    """A contact sheet of a run: every frame small, in order, with its file name, to judge consistency at a glance."""
    from PIL import ImageDraw
    ims = [Image.open(p).convert("RGB") for p in pngs]
    h = int(w * ims[0].height / ims[0].width) if ims else 1
    rows = (len(ims) + cols - 1) // cols
    S = Image.new("RGB", (cols * (w + 8) + 8, rows * (h + 26) + 8), "#f6f3ec"); d = ImageDraw.Draw(S)
    for i, (p, im) in enumerate(zip(pngs, ims)):
        x, y = 8 + (i % cols) * (w + 8), 8 + (i // cols) * (h + 26)
        S.paste(im.resize((w, h), Image.LANCZOS), (x, y)); d.text((x, y + h + 4), str(p).replace("\\", "/").split("/")[-1], fill="#1d1d1b")
    S.save(out); return out
