"""Fast codecast frames: the same editor-and-result layout as codecast.py, drawn with PIL instead of matplotlib.

Why: matplotlib re-lays out every text item on every frame (about 0.15 s a frame at 1920x1080). Here the static
window chrome and each result panel are drawn once; a frame only pastes them and draws the visible code rows
(about 5-10 ms). Frames whose picture does not change are written once and repeated by the encoder pipe.

Comment layouts (`comments=`):
  "inline"  : as written: code, then # comment on the same line.
  "aligned" : trailing comments start at one column, in a lighter grey; any that would not fit move above the line.
  "above"   : every trailing comment moves to its own line above the code it explains (same indent).
"""
from __future__ import annotations
import io, re, tokenize
from dataclasses import dataclass
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from .codecast import Step, THEME, _code_lines, open_writer, concat, workers, keep_iteration

MONO = "C:/Windows/Fonts/consola.ttf"
SANS, SANS_B = "C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"


# ---- comment layouts ------------------------------------------------------------------------------------------------
def _split_trailing(line):
    """(code, comment) for a line with code and a trailing # comment, else (line, None). Uses the tokenizer, so a #
    inside a string is not a comment."""
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(line + "\n").readline))
    except (tokenize.TokenError, IndentationError):
        return line, None
    for t in toks:
        if t.type == tokenize.COMMENT:
            code = line[:t.start[1]].rstrip()
            return (code, t.string) if code.strip() else (line, None)
    return line, None


def restyle(src, mode="inline", column=None):
    """Rewrite a block's comments for the chosen layout. Returns the new source (it still runs unchanged)."""
    if mode == "inline":
        return src
    out = []
    for ln in src.split("\n"):
        code, com = _split_trailing(ln)
        if com is None:
            out.append(ln); continue
        indent = re.match(r"\s*", code).group(0)
        if mode == "aligned" and column and len(code) + 2 <= column and column + len(com) <= column + 200:
            out.append(code.ljust(column) + com)
        else:
            out.append(indent + com); out.append(code)
    return "\n".join(out)


# ---- drawing --------------------------------------------------------------------------------------------------------
@dataclass
class Layout:
    W: int = 1920
    H: int = 1080
    font_px: int = 21
    title: str = "lab.py"
    out_title: str = "output"
    header: str = ""
    footer: str = ""
    code_x0: int = 44
    code_w: int = 880
    pane_y0: int = 78
    pane_y1: int = 1028
    split_y: int | None = None           # vertical (9:16) layout: code above this y, output below
    comment_col: int | None = None       # "aligned": the column comments start at (characters)


def _font(path, px): return ImageFont.truetype(path, px)


def _window(d, x0, y0, x1, y1, title, f):
    T = THEME
    d.rounded_rectangle([x0, y0, x1, y1], 14, fill=T["win"], outline=T["edge"], width=2)
    d.rounded_rectangle([x0, y0, x1, y0 + 46], 14, fill=T["bar"], outline=T["edge"], width=2)
    d.rectangle([x0 + 2, y0 + 30, x1 - 2, y0 + 46], fill=T["bar"])
    d.line([x0, y0 + 46, x1, y0 + 46], fill=T["edge"], width=2)
    for i, c in enumerate(("red", "yellow", "green")):
        cx = x0 + 28 + i * 28; d.ellipse([cx - 9, y0 + 14, cx + 9, y0 + 32], fill=T[c])
    d.text(((x0 + x1) / 2, y0 + 23), title, font=f, fill=T["dim"], anchor="mm")


def _wrap_row(ln, maxc):
    """Soft-wrap one tokenised line at word boundaries (space, comma, operator), never mid-word when avoidable."""
    flat = "".join(t for t, _ in ln)
    if len(flat) <= maxc + 3:                 # a closing bracket or two may overhang rather than wrap alone
        return [ln]
    cuts, start = [], 0
    while len(flat) - start > maxc:
        seg = flat[start:start + maxc]
        k = max(seg.rfind(" "), seg.rfind(","), seg.rfind("("), seg.rfind("+"))
        k = k + 1 if k > maxc // 3 else maxc
        cuts.append(start + k); start += k; maxc_cont = maxc - 6; maxc = maxc_cont
    bounds = [0] + cuts + [len(flat)]
    rows = []
    for a, b in zip(bounds[:-1], bounds[1:]):
        row, pos = [], 0
        for txt, col in ln:
            s, e = max(a, pos), min(b, pos + len(txt))
            if s < e: row.append((txt[s - pos:e - pos], col))
            pos += len(txt)
        if rows: row = [("      ", THEME["dim"])] + [(t.lstrip() if i == 0 else t, c) for i, (t, c) in enumerate(row)]
        rows.append(row)
    return rows


class Painter:
    def __init__(self, L: Layout):
        self.L = L
        self.mono = _font(MONO, L.font_px)
        self.cw = self.mono.getlength("M")
        self.lh = int(L.font_px * 1.42)
        if L.split_y:
            self.cbox = (L.code_x0, L.pane_y0, L.W - L.code_x0, L.split_y)
            self.obox = (L.code_x0, L.split_y + 24, L.W - L.code_x0, L.pane_y1)
        else:
            self.cbox = (L.code_x0, L.pane_y0, L.code_x0 + L.code_w, L.pane_y1)
            self.obox = (L.code_x0 + L.code_w + 32, L.pane_y0, L.W - L.code_x0, L.pane_y1)
        self.maxc = int((self.cbox[2] - self.cbox[0] - 70) / self.cw)
        self.max_rows = (self.cbox[3] - self.cbox[1] - 70) // self.lh
        base = Image.new("RGB", (L.W, L.H), THEME["bg"]); d = ImageDraw.Draw(base)
        small = _font(SANS, 18)
        if L.header: d.multiline_text((L.code_x0, 40 - 19 * L.header.count("\n") - 19), L.header, font=_font(SANS_B, 30), fill=THEME["text"], spacing=6)
        if L.footer: d.multiline_text((L.code_x0, L.H - 44 - 11 * L.footer.count("\n")), L.footer, font=_font(SANS, 17), fill="#6b6b70", spacing=4)
        _window(d, *self.cbox, L.title, small)
        self.rx0 = self.obox[0]
        _window(d, *self.obox, L.out_title, small)
        self.base = base
        o = self.obox; self.result_box = (o[0] + 18, o[1] + 60, o[2] - 18, o[3] - 120)

    def result_panel(self, res, step_label=""):
        """Pre-draw a result (text or image) plus its caption into the right pane, once."""
        L = self.L; x0, y0, x1, y1 = self.result_box
        o = self.obox; panel = Image.new("RGB", (o[2] - o[0] - 4, o[3] - o[1] - 50), THEME["win"])
        d = ImageDraw.Draw(panel); ox, oy = o[0] + 2, o[1] + 48
        if res is not None:
            kind, payload, note = res
            if kind == "text":
                d.multiline_text((x0 - ox + 8, y0 - oy + 8), payload, font=self.mono, fill=THEME["text"], spacing=8)
            else:
                im = Image.fromarray(payload).convert("RGB")
                bw, bh = x1 - x0, y1 - y0; s = min(bw / im.width, bh / im.height)
                im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
                panel.paste(im, (x0 - ox + (bw - im.width) // 2, y0 - oy + (bh - im.height) // 2))
            if note:
                d.line([x0 - ox, y1 - oy + 14, x1 - ox, y1 - oy + 14], fill=THEME["edge"], width=1)
                f = _font(SANS, 22); words, lines, cur = note.split(), [], ""
                for w in words:
                    if f.getlength(cur + " " + w) > (x1 - x0): lines.append(cur); cur = w
                    else: cur = (cur + " " + w).strip()
                lines.append(cur)
                d.multiline_text((x0 - ox, y1 - oy + 26), "\n".join(lines), font=f, fill=THEME["text"], spacing=6)
        if step_label:
            d.text((panel.width - 22, 12), step_label, font=_font(SANS_B, 18), fill="#b5562b", anchor="ra")
        return panel

    def frame(self, rows, panel, cursor_row=None, cursor_x=None):
        img = self.base.copy(); d = ImageDraw.Draw(img); L = self.L
        if panel is not None: img.paste(panel, (self.obox[0] + 2, self.obox[1] + 48))
        y = self.cbox[1] + 62; xc = self.cbox[0] + 64
        for num, row in rows[-self.max_rows:]:
            if row is None:
                d.line([xc, y + self.lh // 2, self.cbox[2] - 24, y + self.lh // 2], fill=THEME["edge"], width=1)
                y += self.lh; continue
            if num: d.text((xc - 14, y), f"{num}", font=self.mono, fill="#b0b0b4", anchor="ra")
            x = xc
            for txt, col in row:
                d.text((x, y), txt, font=self.mono, fill=col); x += self.cw * len(txt)
            y += self.lh
        if cursor_row is not None:
            yy = self.cbox[1] + 62 + min(len(rows), self.max_rows) * self.lh - self.lh
            d.rectangle([cursor_x, yy + 2, cursor_x + 2, yy + self.lh - 4], fill=THEME["cursor"])
        return img


def _lighten_comments(lines, mode):
    if mode != "aligned": return lines
    return [[(t, "#9aa3ab" if c == THEME["com"] and not "".join(x for x, _ in ln).lstrip().startswith("#") else c) for t, c in ln]
            for ln in lines]


def _rows(painter, typed, partial):
    rows = []
    for n, ln in enumerate(typed + ([partial] if partial is not None else [])):
        if ln is None: rows.append((None, None)); continue
        for j, r in enumerate(_wrap_row(ln, painter.maxc)):
            rows.append((n + 1 if j == 0 else 0, r))
    return rows


def still(steps, out, L: Layout, upto=None, comments="inline"):
    """One frame: all code of steps[:upto] typed, the last step's result shown. For comparing layouts."""
    import matplotlib; matplotlib.use("Agg")
    from .codecast import _result_image
    import matplotlib.pyplot as plt
    p = Painter(L); ns, typed, res = {}, [], None
    steps = steps[:upto] if upto else steps
    for st in steps:
        code = restyle(st.code, comments, L.comment_col)
        if typed: typed.append(None)
        typed += _lighten_comments(_code_lines(code), comments)
        exec(st.code, ns)
        if st.show:
            probe = plt.figure(); r = st.show(ns, probe.add_subplot()); plt.close(probe)
            res = ("text", r, st.note) if isinstance(r, str) else ("plot", _img(st.show, ns, p), st.note)
    p.frame(_rows(p, typed, None), p.result_panel(res, f"{len(steps)} / {len(steps)}")).save(out)
    return out


def _img(show, ns, p):
    import numpy as np, matplotlib.pyplot as plt
    x0, y0, x1, y1 = p.result_box; dpi = 150
    fig = plt.figure(figsize=((x1 - x0) / dpi * 1.5, (y1 - y0) / dpi * 1.5), dpi=dpi, facecolor="white")
    ax = fig.add_axes([0.01, 0.01, 0.98, 0.91]); show(ns, ax)
    for sp in ax.spines.values(): sp.set_visible(False)
    ax.title.set_fontsize(15); ax.title.set_fontweight("bold")
    fig.canvas.draw(); a = np.asarray(fig.canvas.buffer_rgba())[..., :3].copy(); plt.close(fig); return a


def ROOTED(path): return str(Path(path).resolve())


def _video_frames(path, p, fps):
    """Decode a video at the codecast frame rate, sized to the result box, as RGB arrays."""
    import subprocess, numpy as np
    x0, y0, x1, y1 = p.result_box; w, h = (x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-vf",
                          f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:white",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)
    return list(a)


def _chunk(args):
    L, typed_all, panels, plan, out = args
    p = Painter(L); proc = open_writer(out, (L.W, L.H), L_fps(L))
    for k, partial, r, cursor, rep in plan:
        rows = _rows(p, typed_all[:k], partial)
        cx = None
        if cursor and partial is not None and rows:
            cx = L.code_x0 + 64 + p.cw * sum(len(t) for t, _ in rows[-1][1])
        img = p.frame(rows, panels[r] if r is not None else None, cursor if cx else None, cx)
        buf = img.convert("RGBA").tobytes()
        for _ in range(rep): proc.stdin.write(buf)
    proc.stdin.close(); proc.wait(); return out


def L_fps(L): return getattr(L, "fps", 30)


def render(steps, out, L: Layout, fps=30, chars_per_frame=4, comments="above", n_workers=None, comment_pause_s=0.7):
    """Run the steps (shared namespace), plan the typing, then draw and encode in parallel chunks, joined losslessly."""
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt, multiprocessing as mp, tempfile, shutil
    L.fps = fps; p = Painter(L)
    ns, typed, panels, plan, cur = {}, [], [], [], None
    for i, st in enumerate(steps):
        if typed: typed.append(None)
        if st.think_s: plan.append((len(typed), None, cur, True, int(st.think_s * fps)))
        for ln in _lighten_comments(_code_lines(restyle(st.code, comments, L.comment_col)), comments):
            flat = "".join(t for t, _ in ln); n = 0
            while True:
                n = min(len(flat), n + chars_per_frame); part, left = [], n
                for txt, col in ln:
                    if left <= 0: break
                    part.append((txt[:left], col)); left -= len(txt)
                plan.append((len(typed), part, cur, True, 1))
                if n >= len(flat): break
            typed.append(ln)
            if flat.lstrip().startswith("#") and comment_pause_s:
                plan.append((len(typed), None, cur, False, int(comment_pause_s * fps)))
        exec(st.code, ns)
        if st.show is not None and isinstance(st.show, str):          # a video file: play it in the result pane
            for fr in _video_frames(ROOTED(st.show), p, fps):
                panels.append(p.result_panel(("plot", fr, st.note), f"{i + 1} / {len(steps)}"))
                plan.append((len(typed), None, len(panels) - 1, False, 1))
            cur = len(panels) - 1
        elif st.show is not None:
            probe = plt.figure(); r = st.show(ns, probe.add_subplot()); plt.close(probe)
            res = ("text", r, st.note) if isinstance(r, str) else ("plot", _img(st.show, ns, p), st.note)
            panels.append(p.result_panel(res, f"{i + 1} / {len(steps)}")); cur = len(panels) - 1
        plan.append((len(typed), None, cur, False, int(st.hold_s * fps)))
    nw = workers(n_workers); cuts = [round(i * len(plan) / nw) for i in range(nw + 1)]
    tmp = Path(tempfile.mkdtemp(prefix="codecastf_"))
    jobs = [(L, typed, panels, plan[a:b], tmp / f"part{i:02d}.mp4") for i, (a, b) in enumerate(zip(cuts[:-1], cuts[1:])) if b > a]
    with mp.get_context("spawn").Pool(len(jobs)) as pool:
        parts = pool.map(_chunk, jobs)
    concat(parts, out); shutil.rmtree(tmp, ignore_errors=True); keep_iteration(out)
    return out
