"""A CRT-era Windows cursor walked over real screen captures: the pixel arrow, stepped movement, the classic click,
the hourglass, and pale-yellow tooltip captions. Captures are taken first (QGIS grab(), browser, terminal); this module
animates them afterwards, so retiming or recaptioning never needs the application again.

    from research_helpers import retro_cursor as rc
    steps = [rc.Step("shot01.png", to=(812, 344), click=True, caption="Layer > Add Layer > Add Vector Layer"),
             rc.Step("shot02.png", to=(1102, 610), click=True, busy=1.5, caption="QGIS reads the file"),
             rc.Step("shot03.png", hold=2.5, note=("CRS", "the rule that turns the round Earth into a flat sheet"))]
    rc.render(steps, "out.mp4", size=(1920, 1080), fps=24)

Step fields: image (path or PIL image; scaled to fit `size`, letterboxed on white), to (x, y) in the image's own
pixels, click (draw the click), double (double click), busy (seconds of hourglass after the click), caption (one line
of rationale, bottom left), note ((term, explanation) box, top right), hold (seconds after arriving), type_text
(text shown being typed in a yellow box near the cursor, a stand-in only where the capture lacks the typing).

The cursor moves in steps of 1/12 s whatever the frame rate, along a straight line with a slight overshoot-free
ease-in, like a mouse on a ball-mouse pad: visibly stepped, not smooth.
"""
from dataclasses import dataclass
import subprocess, numpy as np
from PIL import Image, ImageDraw, ImageFont

# 1 = black outline, 2 = white fill (the Windows 95 arrow, 12 x 19)
ARROW = ["1",
         "11",
         "121",
         "1221",
         "12221",
         "122221",
         "1222221",
         "12222221",
         "122222221",
         "1222222221",
         "12222211111",
         "1221221",
         "121 1221",
         "11  1221",
         "1    1221",
         "     1221",
         "      1221",
         "      1221",
         "       11"]
HOURGLASS = ["11111111111",
             "12222222221",
             " 122222221",
             " 121212121",
             "  1212121",
             "   12121",
             "    121",
             "   12221",
             "  1222221",
             " 122212221",
             " 121212121",
             "12121212121",
             "11111111111"]
# Pointer shapes as Windows 95/98 drew them. The hotspot is the arrow tip, else the centre.
HAND = ["    11",
        "   1221",
        "   1221",
        "   1221 11",
        "   122112211",
        "11 12212212211",
        "1221222222221",
        "1222222222221",
        " 122222222221",
        " 12222222221",
        "  1222222221",
        "  122222221",
        "   12222221",
        "   12222221"]
FIST = ["",
        "",
        "",
        "    11 11 11",
        "   1221221221",
        "   12222222211",
        "  1122222222221",
        " 12122222222221",
        " 1222222222221",
        "  122222222221",
        "  12222222221",
        "   122222221",
        "   12222221",
        "   12222221"]
CROSS = ["       1",
         "       1",
         "       1",
         "       1",
         "       1",
         "",
         "11111 2 11111",
         "",
         "       1",
         "       1",
         "       1",
         "       1",
         "       1"]
CROSS = [r.replace("2", " ") if i != 6 else "11111     11111" for i, r in enumerate(CROSS)]
CROSS = [("  " + r) if i != 6 else r for i, r in enumerate(CROSS)]
IBEAM = ["111 111",
         "   1",
         "   1",
         "   1",
         "   1",
         "   1",
         "   1",
         "   1",
         "   1",
         "   1",
         "   1",
         "   1",
         "111 111"]
POINTERS = {"arrow": ARROW, "glass": HOURGLASS, "hand": HAND, "fist": FIST, "cross": CROSS, "ibeam": IBEAM}
SR = 44100


def _env(n, a=0.002, d=0.04):
    t = np.arange(n) / SR; return np.minimum(t / a, 1) * np.exp(-t / d)


def sound(kind, rng=np.random.default_rng(7)):
    if kind == "tick":                                  # one notch of a mouse wheel
        n = int(0.012 * SR); return 0.25 * rng.standard_normal(n) * _env(n, 0.0005, 0.003)
    """Synthesised, not sampled: a ball-mouse click (two short noise bursts, press and release), a key tap, a dialog
    chime (two soft sine partials, the open-window cue) and a done ding (a bell-like decaying chord)."""
    if kind == "click":
        n = int(0.012 * SR); b = rng.normal(0, 1, n) * _env(n, 0.0005, 0.003)
        out = np.zeros(int(0.09 * SR)); out[:n] += 0.55 * b; out[int(0.07 * SR):int(0.07 * SR) + n] += 0.35 * b; return out
    if kind == "rclick":                           # right button: duller, lower, a little longer travel
        n = int(0.016 * SR); b = np.convolve(rng.normal(0, 1, n), np.ones(6) / 6, "same") * _env(n, 0.0008, 0.005)
        out = np.zeros(int(0.11 * SR)); out[:n] += 0.7 * b; out[int(0.085 * SR):int(0.085 * SR) + n] += 0.4 * b; return out
    if kind in ("down", "up"):                     # the two halves of a click, for press-and-hold (drag)
        n = int(0.012 * SR); b = rng.normal(0, 1, n) * _env(n, 0.0005, 0.003)
        return (0.55 if kind == "down" else 0.35) * b
    if kind == "drag":                             # ball rolling on the mat while the button is held
        n = int(0.25 * SR); x = np.convolve(rng.normal(0, 1, n), np.ones(40) / 40, "same")
        return 0.12 * x * np.sin(np.pi * np.arange(n) / n)
    if kind == "key":
        n = int(0.03 * SR); return 0.25 * rng.normal(0, 1, n) * _env(n, 0.0004, 0.004) + 0.1 * np.sin(2 * np.pi * 1800 * np.arange(n) / SR) * _env(n, 0.0004, 0.003)
    t = np.arange(int(0.6 * SR)) / SR
    if kind == "open":
        return 0.18 * (np.sin(2 * np.pi * 660 * t) + 0.5 * np.sin(2 * np.pi * 990 * t)) * _env(len(t), 0.004, 0.12)
    if kind == "done":
        return 0.16 * sum(np.sin(2 * np.pi * f * t) / (i + 1) for i, f in enumerate((880, 1320, 1760, 2640))) * _env(len(t), 0.002, 0.25)
    return np.zeros(1)


TIP_BG, TIP_EDGE, INK, FACE, HI, SHADOW = (255, 255, 225), (0, 0, 0), (0, 0, 0), (192, 192, 192), (255, 255, 255), (128, 128, 128)


def _sprite(rows, scale):
    w = max(len(r) for r in rows); h = len(rows)
    im = Image.new("RGBA", (w * scale, h * scale), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    for y, r in enumerate(rows):
        for x, c in enumerate(r):
            if c in "12": d.rectangle([x * scale, y * scale, x * scale + scale - 1, y * scale + scale - 1], fill=(0, 0, 0, 255) if c == "1" else (255, 255, 255, 255))
    return im


@dataclass
class Step:
    image: object
    to: tuple = None
    click: bool = False
    double: bool = False
    right: bool = False           # right-click: different sound and press animation
    drag_to: tuple = None         # press at `to`, carry to drag_to with the button held, release
    avoid: tuple = ()             # more points (source-image pixels) the caption must not cover
    busy: float = 0.0
    sound_open: bool = False      # a dialog opens with this step (chime)
    caption: str = ""
    note: tuple = None
    hold: float = 1.2
    type_text: str = ""
    pointer: str = "arrow"        # arrow, hand (pan tool), cross (identify, select, measure, digitise), ibeam (text)
    badge: str = ""               # small sign beside a cross or arrow: "i" identify, "sel" select, "ruler" measure
    zoom: tuple = None            # ("wheel" | "pinch", factor > 1 in, < 1 out): previous view scales about the cursor
    pan_by: tuple = None          # drag the map with the hand: previous view slides by (dx, dy) in image pixels
    prev_image: object = None     # the view before this step, when steps are rendered one segment at a time
    box: tuple = None             # (x0, y0, x1, y1) image pixels: only this area (the map) zooms or pans; panels stay


def _font(size, bold=False):
    for f in (["tahomabd.ttf", "arialbd.ttf"] if bold else ["tahoma.ttf", "arial.ttf"]) + ["DejaVuSans.ttf"]:
        try: return ImageFont.truetype(f, size)
        except OSError: pass
    return ImageFont.load_default()


class Canvas:
    def __init__(self, size, scale):
        self.W, self.H = size; self.s = scale; self.avoid = []
        self.sp = {k: _sprite(v, scale) for k, v in POINTERS.items()}
        self.arrow, self.glass = self.sp["arrow"], self.sp["glass"]
        self.f = _font(int(13 * scale)); self.fb = _font(int(13 * scale), True)

    def fit(self, img):
        img = Image.open(img).convert("RGB") if isinstance(img, str) else img.convert("RGB")
        k = min(self.W / img.width, self.H / img.height); im = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
        bg = Image.new("RGB", (self.W, self.H), "white"); ox, oy = (self.W - im.width) // 2, (self.H - im.height) // 2
        bg.paste(im, (ox, oy)); return bg, k, ox, oy

    def bevel(self, d, box):                         # raised Windows 95 edge
        x0, y0, x1, y1 = box
        d.line([(x0, y1), (x0, y0), (x1, y0)], fill=HI, width=max(1, self.s)); d.line([(x0, y1), (x1, y1), (x1, y0)], fill=SHADOW, width=max(1, self.s))

    def tip_size(self, d, text, font=None, maxw=None):
        font = font or self.f; pad = 6 * self.s
        lines = _wrap(d, text, font, maxw or self.W * 0.55); lh = font.size * 1.3
        return max(d.textlength(l, font=font) for l in lines) + 2 * pad, lh * len(lines) + 2 * pad

    def caption_xy(self, d, text, cur):
        """Where the caption goes: the first of bottom left, bottom right, top left whose box keeps clear of the
        cursor and of every point in self.avoid (the step's click and drop targets), so it never hides them."""
        w, h = self.tip_size(d, text, maxw=self.W * 0.62); m = 30 * self.s
        pts = list(self.avoid) + ([tuple(cur)] if cur is not None else [])
        y_b = self.H - 90 * self.s
        for x, y in ((24, y_b), (self.W - w - 8, y_b), (24, 24 * self.s), (self.W - w - 8, 24 * self.s)):
            y = min(y, self.H - h - 8)
            if not any(x - m <= px <= x + w + m and y - m <= py <= y + h + m for px, py in pts): return x, y
        return 24, y_b

    def tooltip(self, d, xy, text, font=None, maxw=None):
        font = font or self.f; pad = 6 * self.s
        lines = _wrap(d, text, font, maxw or self.W * 0.55)
        w = max(d.textlength(l, font=font) for l in lines) + 2 * pad; lh = font.size * 1.3; h = lh * len(lines) + 2 * pad
        x, y = xy; x = min(x, self.W - w - 8); y = min(y, self.H - h - 8)
        d.rectangle([x, y, x + w, y + h], fill=TIP_BG, outline=TIP_EDGE, width=max(1, self.s // 2 + 1))
        for i, l in enumerate(lines): d.text((x + pad, y + pad + i * lh), l, font=font, fill=INK)

    def note(self, d, term, text):                   # a grey Windows 95 panel, title bar in navy
        w = self.W * 0.30; pad = 8 * self.s; lines = _wrap(d, text, self.f, w - 2 * pad); lh = self.f.size * 1.3
        h = 22 * self.s + lh * len(lines) + 2 * pad; x, y = self.W - w - 20, 20
        d.rectangle([x, y, x + w, y + h], fill=FACE); self.bevel(d, (x, y, x + w, y + h))
        d.rectangle([x + 3, y + 3, x + w - 3, y + 20 * self.s], fill=(0, 0, 128))
        d.text((x + 8, y + 4), term, font=self.fb, fill="white")
        for i, l in enumerate(lines): d.text((x + pad, y + 22 * self.s + pad + i * lh), l, font=self.f, fill=INK)

    def frame(self, base, cur, kind="arrow", click_box=None, caption="", note=None, typed="", press=1.0, ripple=0, right=False, ghost=None, badge="", fingers=0):
        im = base.copy(); d = ImageDraw.Draw(im)
        if ghost:                                     # dotted outline of the dragged item, carried under the arrow
            gw, gh = ghost; x0, y0 = cur[0] - 6 * self.s, cur[1] - 4 * self.s
            for x in range(int(x0), int(x0 + gw), 2 * self.s): d.point([(x, y0), (x, y0 + gh)], fill=INK)
            for y in range(int(y0), int(y0 + gh), 2 * self.s): d.point([(x0, y), (x0 + gw, y)], fill=INK)
        if ripple:                                    # pixel ripple from the tip: square for left, quarter arcs to the right for right
            r = ripple * 6 * self.s; x, y = cur
            if not right:
                for k in range(0, int(2 * r), 2 * self.s):
                    for px, py in ((x - r + k, y - r), (x - r + k, y + r), (x - r, y - r + k), (x + r, y - r + k)):
                        d.rectangle([px, py, px + self.s - 1, py + self.s - 1], fill=INK)
            else:
                for a in range(-60, 61, 12):
                    import math
                    px, py = x + r * math.cos(math.radians(a)), y + r * math.sin(math.radians(a))
                    d.rectangle([px, py, px + self.s, py + self.s], fill=(0, 0, 128))
        if click_box:                                 # dotted focus rectangle, the classic click
            x0, y0, x1, y1 = click_box
            for x in range(int(x0), int(x1), 2 * self.s): d.point([(x, y0), (x, y1)], fill=INK)
            for y in range(int(y0), int(y1), 2 * self.s): d.point([(x0, y), (x1, y)], fill=INK)
        if typed: self.tooltip(d, (cur[0] + 18 * self.s, cur[1] + 22 * self.s), typed + "\u258c", self.fb)
        if caption:                                   # a corner clear of the cursor and the step's targets
            self.tooltip(d, self.caption_xy(d, caption, cur), caption, maxw=self.W * 0.62)
        if note: self.note(d, *note)
        sp = self.sp.get(kind, self.arrow)
        if press != 1.0:                              # button travel: the arrow sinks (press) or springs (release)
            sp = sp.resize((max(1, round(sp.width * press)), max(1, round(sp.height * press))), Image.NEAREST)
            cur = (cur[0] + (2 * self.s if press < 1 else 0) * (1.6 if right else 1), cur[1] + (2 * self.s if press < 1 else 0))
        off = (0, 0) if kind == "arrow" else (-sp.width // 2, -sp.height // 2)
        im.paste(sp, (int(cur[0] + off[0]), int(cur[1] + off[1])), sp)
        if badge:                                     # the tool's sign, bottom right of the pointer, as QGIS draws it
            bx, by = int(cur[0] + 8 * self.s), int(cur[1] + 8 * self.s); d = ImageDraw.Draw(im)
            if badge == "i":
                d.rectangle([bx, by, bx + 8 * self.s, by + 10 * self.s], fill=HI, outline=INK)
                d.text((bx + 2 * self.s, by - self.s), "i", font=self.fb, fill=(0, 0, 160))
            elif badge == "sel":
                for x in range(bx, bx + 12 * self.s, 2 * self.s): d.point([(x, by), (x, by + 9 * self.s)], fill=INK)
                for y in range(by, by + 9 * self.s, 2 * self.s): d.point([(bx, y), (bx + 12 * self.s, y)], fill=INK)
                d.rectangle([bx + 3 * self.s, by + 3 * self.s, bx + 9 * self.s, by + 6 * self.s], fill=(255, 230, 0))
            elif badge == "ruler":
                d.rectangle([bx, by + 2 * self.s, bx + 14 * self.s, by + 7 * self.s], fill=(255, 240, 160), outline=INK)
                for x in range(bx + 2 * self.s, bx + 14 * self.s, 3 * self.s): d.line([(x, by + 2 * self.s), (x, by + 4 * self.s)], fill=INK)
        if fingers:                                   # trackpad pinch: two fingertips either side of the pointer
            for sgn in (-1, 1):
                fx, fy = cur[0] + sgn * fingers, cur[1] + sgn * fingers * 0.35; r = 7 * self.s
                ImageDraw.Draw(im).ellipse([fx - r, fy - r, fx + r, fy + r], outline=(0, 0, 128), width=self.s)
        return im


def _wrap(d, text, font, maxw):
    out = []
    for para in text.split("\n"):
        line = ""
        for w in para.split():
            t = (line + " " + w).strip()
            if d.textlength(t, font=font) <= maxw: line = t
            else: out.append(line); line = w
        out.append(line)
    return out


def render(steps, out, size=(1920, 1080), fps=24, scale=None, start=None, speed=900, ffmpeg="ffmpeg", crf=16, sounds=True):
    """Write the film. speed: cursor speed in output pixels per second (old mice were slow: 600-1000)."""
    scale = scale or max(1, round(size[0] / 960))
    C = Canvas(size, scale); W, H = size
    p = subprocess.Popen([ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
                          "-c:v", "libx264", "-preset", "slow", "-crf", str(crf), "-pix_fmt", "yuv420p", out if not sounds else out.replace(".mp4", "_silent.mp4")], stdin=subprocess.PIPE)
    nfr = [0]; events = []
    def put(im):
        p.stdin.write(np.asarray(im, dtype=np.uint8).tobytes()); nfr[0] += 1
    ev = lambda kind: events.append((nfr[0] / fps, kind))
    vid = out if not sounds else out.replace(".mp4", "_silent.mp4")
    cur = np.array(start or (W * 0.5, H * 0.5), float); per = max(1, round(fps / 12))      # cursor updates 12 times a second
    prev = None
    for st in steps:
        base, k, ox, oy = C.fit(st.image)
        PT = dict(kind=st.pointer, badge=st.badge); TX = dict(caption=st.caption, note=st.note)
        C.avoid = [(ox + q[0] * k, oy + q[1] * k) for q in (st.to, st.drag_to, *st.avoid) if q is not None]   # caption keeps clear
        if st.prev_image is not None and prev is None: prev = C.fit(st.prev_image)[0]
        view = (st.zoom or st.pan_by) and prev is not None   # a map move: travel over the old view, then move it
        if st.to is not None:
            tgt = np.array((ox + st.to[0] * k, oy + st.to[1] * k))
            n = max(2, int(np.hypot(*(tgt - cur)) / speed * 12))
            for i in range(1, n + 1):
                u = i / n; u = u * u * (3 - 2 * u)                                     # ease, then quantised to 12 steps/s
                pos = np.round(cur + (tgt - cur) * u)
                for _ in range(per): put(C.frame(prev if view else base, pos, **TX, **PT))
            cur = tgt
            if st.click or st.double:
                box = (cur[0] - 14 * scale, cur[1] - 8 * scale, cur[0] + 40 * scale, cur[1] + 12 * scale)
                kw = dict(**TX, **PT, right=st.right)
                for rep in range(2 if st.double else 1):
                    ev("rclick" if st.right else "click")
                    for _ in range(per): put(C.frame(base, cur, click_box=box, press=0.82, ripple=1, **kw))   # down
                    for _ in range(per): put(C.frame(base, cur, click_box=box, press=0.82, ripple=2, **kw))
                    for _ in range(per): put(C.frame(base, cur, press=1.12, ripple=3, **kw))                  # up, spring
                    if not (st.double and rep == 0): put(C.frame(base, cur, **kw))                       # double: no pause between
            if st.drag_to is not None:                   # press, carry with the button down, release
                kw = dict(**TX, kind="fist" if st.pointer == "hand" else st.pointer, badge=st.badge)
                ev("down")
                for _ in range(per * 2): put(C.frame(base, cur, press=0.82, ripple=1, **kw))
                tgt = np.array((ox + st.drag_to[0] * k, oy + st.drag_to[1] * k)); ghost = (90 * scale, 14 * scale)
                n = max(3, int(np.hypot(*(tgt - cur)) / (speed * 0.7) * 12))
                for i in range(1, n + 1):
                    if i % 3 == 1: ev("drag")
                    u = i / n; u = u * u * (3 - 2 * u); pos = np.round(cur + (tgt - cur) * u)
                    for _ in range(per): put(C.frame(base, pos, press=0.88, ghost=ghost, **kw))
                cur = tgt; ev("up")
                for _ in range(per): put(C.frame(base, cur, press=1.12, ripple=3, **kw))
            if st.type_text:
                for j in range(1, len(st.type_text) + 1):
                    ev("key")
                    for _ in range(max(1, fps // 14)): put(C.frame(base, cur, **TX, kind="ibeam", typed=st.type_text[:j]))
        if st.sound_open: ev("open")
        for _ in range(int(st.busy * fps)): put(C.frame(base, cur, kind="glass", **TX))
        if st.busy: ev("done")
        if st.prev_image is not None and prev is None: prev = C.fit(st.prev_image)[0]
        if (st.pan_by or st.zoom) and prev is not None:
            ctr = (int(cur[0]), int(cur[1]))
            if st.box:                                   # the map area in canvas pixels
                bx = (int(ox + st.box[0] * k), int(oy + st.box[1] * k), int(ox + st.box[2] * k), int(oy + st.box[3] * k))
            else: bx = (0, 0, W, H)
            area = prev.crop(bx); aw, ah = area.size

            def inside(img):                             # the transformed map, framed by the unchanged window
                f_ = prev.copy(); f_.paste(img, bx[:2]); return f_
            if st.pan_by:                                # hand closes, the old view slides with it, then the new one settles
                dx, dy = st.pan_by[0] * k, st.pan_by[1] * k; ev("down"); n = 14
                for i in range(1, n + 1):
                    u = i / n; u = u * u * (3 - 2 * u); sh = Image.new("RGB", (aw, ah), (245, 243, 238))
                    sh.paste(area, (int(dx * u), int(dy * u)))
                    if i % 3 == 1: ev("drag")
                    for _ in range(per): put(C.frame(inside(sh), (cur[0] + dx * u, cur[1] + dy * u), **TX, kind="fist"))
                cur = np.array((cur[0] + dx, cur[1] + dy)); ev("up"); fr = inside(sh)
            else:                                        # wheel notches or a two-finger pinch: scale about the pointer
                how, f = st.zoom; f = float(np.clip(f, 1 / 6, 6)); n = max(10, int(4 * abs(np.log2(f)) + 8))
                cx, cy = ctr[0] - bx[0], ctr[1] - bx[1]
                for i in range(1, n + 1):
                    z = f ** (i / n); zw, zh = max(1, int(aw * z)), max(1, int(ah * z))
                    sc = area.resize((zw, zh), Image.BILINEAR); a2 = Image.new("RGB", (aw, ah), (245, 243, 238))
                    a2.paste(sc, (int(cx - cx * z), int(cy - cy * z))); fr = inside(a2)
                    if how == "wheel" and i % 2 == 1: ev("tick")
                    fing = int((20 + 30 * (i / n if f > 1 else 1 - i / n)) * scale) if how == "pinch" else 0
                    for _ in range(per): put(C.frame(fr, cur, **TX, kind="arrow" if how == "pinch" else st.pointer, fingers=fing))
            if st.zoom or st.pan_by:                     # tiles redraw sharp: the new view comes in over a few frames
                for a_ in (0.25, 0.5, 0.75):
                    for _ in range(per): put(C.frame(Image.blend(fr, base, a_), cur, **TX, **PT))
        for _ in range(int(st.hold * fps)): put(C.frame(base, cur, **TX, **PT))
        prev = base
    p.stdin.close(); p.wait()
    if not sounds: return out
    track = np.zeros(int((nfr[0] / fps + 1) * SR))
    for t0, kind in events:
        w = sound(kind); i = int(t0 * SR); track[i:i + len(w)] += w[:max(0, len(track) - i)]
    pcm = (np.clip(track, -1, 1) * 32767).astype("<i2").tobytes()
    a = subprocess.Popen([ffmpeg, "-y", "-loglevel", "error", "-i", out.replace(".mp4", "_silent.mp4"), "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "-",
                          "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", out], stdin=subprocess.PIPE)
    a.communicate(pcm); import os; os.remove(out.replace(".mp4", "_silent.mp4")); return out
