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
SR = 44100


def _env(n, a=0.002, d=0.04):
    t = np.arange(n) / SR; return np.minimum(t / a, 1) * np.exp(-t / d)


def sound(kind, rng=np.random.default_rng(7)):
    """Synthesised, not sampled: a ball-mouse click (two short noise bursts, press and release), a key tap, a dialog
    chime (two soft sine partials, the open-window cue) and a done ding (a bell-like decaying chord)."""
    if kind == "click":
        n = int(0.012 * SR); b = rng.normal(0, 1, n) * _env(n, 0.0005, 0.003)
        out = np.zeros(int(0.09 * SR)); out[:n] += 0.55 * b; out[int(0.07 * SR):int(0.07 * SR) + n] += 0.35 * b; return out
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
    busy: float = 0.0
    sound_open: bool = False      # a dialog opens with this step (chime)
    caption: str = ""
    note: tuple = None
    hold: float = 1.2
    type_text: str = ""


def _font(size, bold=False):
    for f in (["tahomabd.ttf", "arialbd.ttf"] if bold else ["tahoma.ttf", "arial.ttf"]) + ["DejaVuSans.ttf"]:
        try: return ImageFont.truetype(f, size)
        except OSError: pass
    return ImageFont.load_default()


class Canvas:
    def __init__(self, size, scale):
        self.W, self.H = size; self.s = scale
        self.arrow = _sprite(ARROW, scale); self.glass = _sprite(HOURGLASS, scale)
        self.f = _font(int(13 * scale)); self.fb = _font(int(13 * scale), True)

    def fit(self, img):
        img = Image.open(img).convert("RGB") if isinstance(img, str) else img.convert("RGB")
        k = min(self.W / img.width, self.H / img.height); im = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
        bg = Image.new("RGB", (self.W, self.H), "white"); ox, oy = (self.W - im.width) // 2, (self.H - im.height) // 2
        bg.paste(im, (ox, oy)); return bg, k, ox, oy

    def bevel(self, d, box):                         # raised Windows 95 edge
        x0, y0, x1, y1 = box
        d.line([(x0, y1), (x0, y0), (x1, y0)], fill=HI, width=max(1, self.s)); d.line([(x0, y1), (x1, y1), (x1, y0)], fill=SHADOW, width=max(1, self.s))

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

    def frame(self, base, cur, kind="arrow", click_box=None, caption="", note=None, typed=""):
        im = base.copy(); d = ImageDraw.Draw(im)
        if click_box:                                 # dotted focus rectangle, the classic click
            x0, y0, x1, y1 = click_box
            for x in range(int(x0), int(x1), 2 * self.s): d.point([(x, y0), (x, y1)], fill=INK)
            for y in range(int(y0), int(y1), 2 * self.s): d.point([(x0, y), (x1, y)], fill=INK)
        if typed: self.tooltip(d, (cur[0] + 18 * self.s, cur[1] + 22 * self.s), typed + "\u258c", self.fb)
        if caption:                                   # bottom left, unless the cursor works there: then bottom right
            near = cur is not None and cur[0] < self.W * 0.65 and cur[1] > self.H * 0.55
            self.tooltip(d, (self.W if near else 24, self.H - 90 * self.s), caption, maxw=self.W * 0.62)
        if note: self.note(d, *note)
        sp = self.arrow if kind == "arrow" else self.glass
        off = (0, 0) if kind == "arrow" else (-sp.width // 2, -sp.height // 2)
        im.paste(sp, (int(cur[0] + off[0]), int(cur[1] + off[1])), sp); return im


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
    for st in steps:
        base, k, ox, oy = C.fit(st.image)
        if st.to is not None:
            tgt = np.array((ox + st.to[0] * k, oy + st.to[1] * k))
            n = max(2, int(np.hypot(*(tgt - cur)) / speed * 12))
            for i in range(1, n + 1):
                u = i / n; u = u * u * (3 - 2 * u)                                     # ease, then quantised to 12 steps/s
                pos = np.round(cur + (tgt - cur) * u)
                for _ in range(per): put(C.frame(base, pos, caption=st.caption, note=st.note))
            cur = tgt
            if st.click or st.double:
                box = (cur[0] - 14 * scale, cur[1] - 8 * scale, cur[0] + 40 * scale, cur[1] + 12 * scale)
                for rep in range(2 if st.double else 1):
                    ev("click")
                    for _ in range(per): put(C.frame(base, cur + (0, scale), click_box=box, caption=st.caption, note=st.note))
                    for _ in range(per): put(C.frame(base, cur, caption=st.caption, note=st.note))
            if st.type_text:
                for j in range(1, len(st.type_text) + 1):
                    ev("key")
                    for _ in range(max(1, fps // 14)): put(C.frame(base, cur, caption=st.caption, note=st.note, typed=st.type_text[:j]))
        if st.sound_open: ev("open")
        for _ in range(int(st.busy * fps)): put(C.frame(base, cur, kind="glass", caption=st.caption, note=st.note))
        if st.busy: ev("done")
        for _ in range(int(st.hold * fps)): put(C.frame(base, cur, caption=st.caption, note=st.note))
    p.stdin.close(); p.wait()
    if not sounds: return out
    track = np.zeros(int((nfr[0] / fps + 1) * SR))
    for t0, kind in events:
        w = sound(kind); i = int(t0 * SR); track[i:i + len(w)] += w[:max(0, len(track) - i)]
    pcm = (np.clip(track, -1, 1) * 32767).astype("<i2").tobytes()
    a = subprocess.Popen([ffmpeg, "-y", "-loglevel", "error", "-i", out.replace(".mp4", "_silent.mp4"), "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "-",
                          "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", out], stdin=subprocess.PIPE)
    a.communicate(pcm); import os; os.remove(out.replace(".mp4", "_silent.mp4")); return out
