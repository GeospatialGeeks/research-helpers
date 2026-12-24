"""Screen films from real captures: a modern cursor moving smoothly, clicks with a soft ripple, drags, typing shown
character by character, captions, and the sounds of a real session (mouse clicks, key presses) mixed in time.

    from research_helpers import screen_film as sf
    shots = [sf.Shot("s000.png", caption="This is QGIS", hold=3)   # captions sit in a band below the picture,
             sf.Shot("s001.png", to=(812, 344), click=True, caption="Open the Processing menu"),
             sf.Shot("s002.png", to=(400, 300), drag_from=(90, 200), caption="Drag the tool onto the canvas"),
             sf.Shot("s003.png", to=(600, 120), click=True, type_text="South Asia high-speed line")]
    sf.render(shots, "film.mp4")

Why this instead of retro_cursor: it looks like the viewer's own computer, so they can follow along in real time.
Frames are drawn with PIL (a few ms each), piped straight to ffmpeg; sounds are synthesised with numpy (no files),
so there is nothing to download or license. The cursor moves on an ease-in-out curve (about 0.5-0.9 s, longer for
longer moves); clicks give a ripple and a click sound; each typed character gives a key sound with slight random pitch
and timing, as real typing has.
"""
from __future__ import annotations
import json, math, random, shutil, subprocess, tempfile, wave
from dataclasses import dataclass
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SR = 44100
SANS, SANS_B = "C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"


@dataclass
class Shot:
    image: str
    to: tuple | None = None          # cursor target, in the image's own pixels
    click: bool = False
    drag_from: tuple | None = None   # press here (on the previous picture), move to `to` while held, release
    type_text: str | None = None     # typed after arriving, shown in a field box near the cursor
    caption: str = ""
    hold: float = 2.5                # seconds after the action
    note: tuple | None = None        # (term, explanation): a definition card, top right
    busy: float = 0                  # seconds of a spinning wait cursor after the click
    drag_label: str | None = None    # name of what is dragged, carried beside the cursor while the button is held
    hand: tuple | None = None        # (x0, y0, x1, y1) of the map canvas: there the cursor is QGIS's pan hand (fist when pressed)


# ---- sounds ---------------------------------------------------------------------------------------------------------
def _click(rng):
    n = int(0.035 * SR); t = np.arange(n) / SR
    s = (rng.standard_normal(n) * np.exp(-t * 260) * 0.5 + np.sin(2 * np.pi * 2300 * t) * np.exp(-t * 400) * 0.35)
    return s.astype(np.float32)


def _key(rng):
    n = int(0.05 * SR); t = np.arange(n) / SR; f = rng.uniform(1300, 1900)
    s = (rng.standard_normal(n) * np.exp(-t * 180) * 0.28 + np.sin(2 * np.pi * f * t) * np.exp(-t * 300) * 0.18)
    return s.astype(np.float32)


# ---- drawing --------------------------------------------------------------------------------------------------------
ARROW = [(0, 0), (0, 25), (6, 19), (10, 29), (14, 27), (10, 18), (18, 18)]


def _cursor(d, x, y, s=1.4, pressed=False):
    pts = [(x + a * s, y + b * s) for a, b in ARROW]
    d.polygon([(px + 2, py + 2) for px, py in pts], fill=(0, 0, 0, 70))       # soft shadow
    d.polygon(pts, fill="white" if not pressed else "#dfe8ff", outline="black", width=2)


_CUR = Path(__file__).resolve().parents[2] / "assets" / "cursors"   # real Qt cursors, saved from QGIS (tools/grab_qt_cursors.py)
_HANDS = {}


def _hand(img, x, y, closed=False, scale=1.3, name=None):
    """Paste a real cursor with its hotspot at (x, y): QGIS's pan hand (Qt's open hand, closed while pressed), or
    name="arrow" for the Windows 11 arrow (aero_arrow.cur, 48 px, the size Windows uses at 150 % scaling)."""
    name = name or ("closed_hand" if closed else "open_hand")
    if name not in _HANDS:
        im = Image.open(_CUR / f"{name}.png").convert("RGBA")
        hs = json.load(open(_CUR / "hotspots.json"))[name]
        im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
        _HANDS[name] = (im, hs[0] * scale, hs[1] * scale)
    im, hx, hy = _HANDS[name]
    img.paste(im, (round(x - hx), round(y - hy)), im)


def _fit(img, W, H):
    img = img.convert("RGB")
    if img.size == (W, H): return img, 1.0, 0, 0
    s = min(W / img.width, H / img.height); im = img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)
    out = Image.new("RGB", (W, H), "white"); ox, oy = (W - im.width) // 2, (H - im.height) // 2; out.paste(im, (ox, oy))
    return out, s, ox, oy


def _ease(t): return t * t * (3 - 2 * t)


def render(shots, out, size=(1920, 1080), fps=30, caption_h=118, seed=1):
    W, H = size; rng = random.Random(seed); nrng = np.random.default_rng(seed)
    f_cap, f_note, f_term, f_type = (ImageFont.truetype(SANS, 34), ImageFont.truetype(SANS, 26),
                                    ImageFont.truetype(SANS_B, 28), ImageFont.truetype(SANS, 30))
    ff = shutil.which("ffmpeg") or "ffmpeg"
    tmp = Path(tempfile.mkdtemp(prefix="screenfilm_")); vid = tmp / "v.mp4"
    proc = subprocess.Popen([ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps),
                             "-i", "-", "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(vid)],
                            stdin=subprocess.PIPE)
    events = []                     # (time in s, "click" | "key")
    nframe = [0]
    cur = [W * 0.5, H * 0.45]
    prev_base = None

    Hc = H - caption_h
    hand_rect = [None]               # map-canvas rect of the shot being drawn, in frame pixels

    def cam(base, z, cx, cy):
        """Zoomed view of the picture area: z x magnification centred near (cx, cy); returns image and point mapper."""
        if z <= 1.001: return base.copy(), (lambda px, py: (px, py))
        w, h = W / z, Hc / z; x0 = min(max(cx - w / 2, 0), W - w); y0 = min(max(cy - h / 2, 0), Hc - h)
        img = base.copy(); img.paste(base.crop((int(x0), int(y0), int(x0 + w), int(y0 + h))).resize((W, Hc), Image.LANCZOS), (0, 0))
        return img, (lambda px, py: ((px - x0) * z, (py - y0) * z))

    def emit(base, x, y, cap, note=None, pressed=False, ripple=None, typed=None, typed_at=None, busy=None, zoom=None, ghost=None):
        img, mp = cam(base, *zoom) if zoom else (base.copy(), (lambda px, py: (px, py)))
        x, y = mp(x, y); d = ImageDraw.Draw(img, "RGBA")
        if zoom and zoom[0] > 1.2 and typed is None:     # highlight the field about to be typed into
            d.rounded_rectangle([x - 170, y - 30, x + 170, y + 30], 10, outline=(10, 96, 255, 200), width=4)
        if typed is not None and typed_at == "auto":      # the text appears in the field itself, under the cursor
            typed_at = (max(8, x - 170), y - 25)
        if typed is not None and typed_at:
            tx, ty = typed_at; w = max(340, f_type.getlength(typed) + 40)
            d.rounded_rectangle([tx, ty, tx + w, ty + 50], 8, fill=(255, 255, 255, 245), outline="#0a60ff", width=3)
            d.text((tx + 16, ty + 8), typed, font=f_type, fill="#111")
            cx = tx + 16 + f_type.getlength(typed)
            if (nframe[0] // 15) % 2 == 0: d.line([cx + 2, ty + 10, cx + 2, ty + 40], fill="#111", width=2)
        if ripple is not None:
            k = ripple; r = 10 + 34 * k; a = int(150 * (1 - k))
            d.ellipse([x - r, y - r, x + r, y + r], outline=(10, 96, 255, a), width=4)
        if note:
            term, expl = note; bx = W - 560
            lines, line = [], ""
            for wd in expl.split():
                if f_note.getlength(line + " " + wd) > 500: lines.append(line); line = wd
                else: line = (line + " " + wd).strip()
            lines.append(line); h = 64 + 34 * len(lines)
            d.rounded_rectangle([bx, 24, W - 24, 24 + h], 12, fill=(255, 251, 235, 245), outline="#c9a227", width=2)
            d.text((bx + 20, 38), term, font=f_term, fill="#6b4e00")
            d.multiline_text((bx + 20, 76), "\n".join(lines), font=f_note, fill="#222", spacing=8)
        if cap:
            d.text((60, H - caption_h / 2), cap, font=f_cap, fill="white", anchor="lm")
        if busy is not None:
            for i in range(8):
                ang = busy * 6 + i * math.pi / 4; c = int(60 + 190 * i / 8)
                d.ellipse([x + 26 + 12 * math.cos(ang) - 3, y + 26 + 12 * math.sin(ang) - 3, x + 26 + 12 * math.cos(ang) + 3,
                           y + 26 + 12 * math.sin(ang) + 3], fill=(c, c, c, 255))
        if ghost:
            gw = f_type.getlength(ghost) + 36
            d.rounded_rectangle([x + 22, y + 26, x + 22 + gw, y + 74], 8, fill=(232, 240, 255, 225), outline="#0a60ff", width=2)
            d.text((x + 40, y + 34), ghost, font=f_type, fill="#0a3a99")
        hr = hand_rect[0]
        if hr and hr[0] <= x <= hr[2] and hr[1] <= y <= hr[3] and not ghost: _hand(img, x, y, closed=pressed)
        else: _hand(img, x, y, name="arrow", scale=0.95)
        proc.stdin.write(img.tobytes()); nframe[0] += 1

    def now(): return nframe[0] / fps

    def move(base, tx, ty, cap, note, pressed=False, ghost=None):
        x0, y0 = cur; dist = math.hypot(tx - x0, ty - y0)
        n = max(1, int(fps * min(0.95, 0.35 + dist / 2400)))
        for i in range(1, n + 1):
            e = _ease(i / n); emit(base, x0 + (tx - x0) * e, y0 + (ty - y0) * e, cap, note, pressed=pressed, ghost=ghost)
        cur[:] = [tx, ty]

    for sh in shots:
        pic, s, ox, oy = _fit(Image.open(sh.image), W, H - caption_h)
        base = Image.new("RGB", (W, H), (24, 24, 28)); base.paste(pic, (0, 0))
        to = (sh.to[0] * s + ox, sh.to[1] * s + oy) if sh.to else None
        hand_rect[0] = tuple(v * s + o for v, o in zip(sh.hand, (ox, oy, ox, oy))) if sh.hand else None
        if sh.drag_from and prev_base is not None and to:
            fx, fy = sh.drag_from[0] * s + ox, sh.drag_from[1] * s + oy
            move(prev_base, fx, fy, sh.caption, sh.note)
            events.append((now(), "click"))
            for i in range(int(0.35 * fps)): emit(prev_base, fx, fy, sh.caption, sh.note, pressed=True, ghost=sh.drag_label)   # press and lift
            move(prev_base, to[0], to[1], sh.caption, sh.note, pressed=True, ghost=sh.drag_label)
            events.append((now(), "click"))
        elif to:
            move(prev_base if prev_base is not None else base, to[0], to[1], sh.caption, sh.note)
        x, y = cur
        if sh.click:
            events.append((now(), "click"))
            for i in range(int(0.3 * fps)): emit(base, x, y, sh.caption, sh.note, pressed=i < 4, ripple=i / (0.3 * fps))
        if sh.busy:
            for i in range(int(sh.busy * fps)): emit(base, x, y, sh.caption, sh.note, busy=i / fps)
        if sh.type_text:
            Z = 2.2; nz = int(0.5 * fps)
            for i in range(1, nz + 1): emit(base, x, y, sh.caption, sh.note, zoom=(1 + (Z - 1) * _ease(i / nz), x, y))
            t = ""
            for ch in sh.type_text:
                t += ch; events.append((now(), "key"))
                for _ in range(max(1, int(fps * rng.uniform(0.05, 0.11)))):
                    emit(base, x, y, sh.caption, sh.note, typed=t, typed_at="auto", zoom=(Z, x, y))
            for _ in range(int(0.6 * fps)): emit(base, x, y, sh.caption, sh.note, typed=t, typed_at="auto", zoom=(Z, x, y))
            for i in range(1, nz + 1): emit(base, x, y, sh.caption, sh.note, zoom=(Z - (Z - 1) * _ease(i / nz), x, y))
        for _ in range(int(sh.hold * fps)): emit(base, x, y, sh.caption, sh.note)
        prev_base = base
    proc.stdin.close(); proc.wait()

    total = nframe[0] / fps; audio = np.zeros(int(total * SR) + SR, np.float32)
    for t, kind in events:
        s = _click(nrng) if kind == "click" else _key(nrng); i = int(t * SR); audio[i:i + len(s)] += s
    audio = np.clip(audio * 0.8, -1, 1); wav = tmp / "a.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((audio * 32767).astype(np.int16).tobytes())
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(vid), "-i", str(wav), "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                    "-shortest", str(out)], check=True)
    shutil.rmtree(tmp, ignore_errors=True)
    return out
