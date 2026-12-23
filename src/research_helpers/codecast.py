"""Code-cast videos: a script typed line by line in an editor window on the left, each step's real result on the right.

The code is really executed (one shared namespace, top to bottom, like running a file), so every number and plot on
the right comes from the code on the left. Frames are drawn with matplotlib and piped straight into ffmpeg: no screen
recording, no video editor, no GUI.

    from research_helpers.codecast import Step, render
    steps = [Step("import numpy as np\nx = np.linspace(0, 1, 50)", show=lambda ns, ax: ax.plot(ns["x"], ns["x"]**2),
                  note="A parabola, to check the pipeline")]
    render(steps, "cast.mp4", title="lab.py")

Step.show(ns, ax) draws on the right-hand axes; if it returns a string, that string is printed in the output window as
console text instead. Step.note is a one-line caption under the output (the intuition for the step).
"""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from typing import Callable

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch
from pygments.lexers import PythonLexer
from pygments.token import Token

# macOS-like light editor; colours close to Xcode's default theme
THEME = dict(bg="#e9e7e2", win="#ffffff", bar="#ececec", edge="#c9c6c0", text="#1f1f24", dim="#8a8a8e",
             kw="#9b2393", str="#c41a16", num="#1c00cf", com="#5d6c79", fn="#326d74", cursor="#0a60ff",
             red="#ff5f57", yellow="#febc2e", green="#28c840")


def _colour(tok):
    T = THEME
    if tok in Token.Keyword or tok in Token.Keyword.Namespace: return T["kw"]
    if tok in Token.Literal.String: return T["str"]
    if tok in Token.Literal.Number: return T["num"]
    if tok in Token.Comment: return T["com"]
    if tok in Token.Name.Function or tok in Token.Name.Builtin: return T["fn"]
    return T["text"]


@dataclass
class Step:
    code: str
    show: Callable | None = None
    note: str = ""
    hold_s: float = 3.0
    think_s: float = 0.6          # pause before typing the step: the coder reads the last result and thinks


def _window(fig, x, y, w, h, title):
    T = THEME
    fig.add_artist(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.012", transform=fig.transFigure,
                                      fc=T["win"], ec=T["edge"], lw=1))
    fig.add_artist(FancyBboxPatch((x, y + h - 0.045), w, 0.045, boxstyle="round,pad=0,rounding_size=0.012",
                                      transform=fig.transFigure, fc=T["bar"], ec=T["edge"], lw=1))
    for i, c in enumerate(("red", "yellow", "green")):
        fig.add_artist(Circle((x + 0.016 + i * 0.016, y + h - 0.0225), 0.0055, transform=fig.transFigure, fc=T[c], ec="none"))
    fig.text(x + w / 2, y + h - 0.0225, title, ha="center", va="center", fontsize=11, color=T["dim"], family="sans-serif")


def _code_lines(src):
    """Tokenise once; return a list of lines, each a list of (text, colour)."""
    lines, cur = [], []
    for tok, val in PythonLexer().get_tokens(src):
        parts = val.split("\n")
        for i, p in enumerate(parts):
            if i: lines.append(cur); cur = []
            if p: cur.append((p, _colour(tok)))
    lines.append(cur)
    if lines and not lines[-1]: lines.pop()
    return lines


_ENC = None


def encoder_args():
    """Fastest working H.264 encoder: Intel Quick Sync (h264_qsv) if the machine has it, else libx264 on the CPU.
    Tested once per process with a one-second clip."""
    global _ENC
    if _ENC is None:
        ff = shutil.which("ffmpeg") or "ffmpeg"
        ok = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                             "testsrc2=s=320x240:r=24", "-t", "1", "-c:v", "h264_qsv", "-f", "null", "-"],
                            capture_output=True).returncode == 0
        _ENC = (["-c:v", "h264_qsv", "-global_quality", "22", "-preset", "faster"] if ok
                else ["-c:v", "libx264", "-crf", "20", "-preset", "veryfast"])
    return list(_ENC)


def open_writer(out, size, fps):
    ff = shutil.which("ffmpeg") or "ffmpeg"
    W, H = size
    return subprocess.Popen([ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
                             "-r", str(fps), "-i", "-", *encoder_args(), "-pix_fmt", "yuv420p", str(out)],
                            stdin=subprocess.PIPE)


def concat(parts, out):
    """Join clips encoded with identical settings, without re-encoding."""
    import tempfile
    ff = shutil.which("ffmpeg") or "ffmpeg"
    lst = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
    lst.write("".join(f"file '{str(p).replace(chr(92), '/')}'\n" for p in parts)); lst.close()
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst.name, "-c", "copy", str(out)],
                   check=True)


def workers(n=None):
    import os
    return max(1, min(n or (os.cpu_count() or 2) - 1, 7))


def _draw(cfg, typed, k, partial, res, cursor):
    T = THEME
    W, H = cfg["size"]; font = cfg["font"]; max_lines = cfg["max_lines"]
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100, facecolor=T["bg"])
    if cfg["header"]: fig.text(0.03, 0.965, cfg["header"], fontsize=15, fontweight="bold", color=T["text"], va="center")
    if cfg["footer"]: fig.text(0.03, 0.022, cfg["footer"], fontsize=9, color=T["dim"], va="center")
    _window(fig, 0.03, 0.06, 0.45, 0.87, cfg["title"])
    _window(fig, 0.50, 0.06, 0.47, 0.87, cfg["out_title"])
    lines = typed[:k] + ([partial] if partial is not None else [])
    cw = font * 0.6 / (W / 100 * 72)                        # one monospace character, in figure width
    maxc = max(20, int((0.468 - 0.065) / cw) - 1)           # characters that fit before the right pane
    rows = []                                               # soft-wrap long lines: never cross into the result pane
    for n, ln in enumerate(lines):
        if ln is None: rows.append((None, None)); continue
        row, used, num = [], 0, n + 1
        for txt, col in ln:
            while used + len(txt) > maxc:
                cut = maxc - used; row.append((txt[:cut], col)); rows.append((num, row)); num = 0
                txt = txt[cut:]; row, used = [("    ", col)], 4    # continuation indented, no line number
            row.append((txt, col)); used += len(txt)
        rows.append((num, row))
    first = max(0, len(rows) - max_lines)
    lh = 0.80 / max_lines
    shown = rows[first:]
    for i, (num, ln) in enumerate(shown):
        yy = 0.87 - i * lh
        if ln is None:
            fig.add_artist(plt.Line2D([0.065, 0.465], [yy - lh * 0.45] * 2, transform=fig.transFigure, color=T["edge"], lw=0.8))
            continue
        if num: fig.text(0.04, yy, f"{num:>3}", fontsize=font, family="monospace", color=T["dim"], va="top")
        xx = 0.065
        for txt, col in ln:
            fig.text(xx, yy, txt, fontsize=font, family="monospace", color=col, va="top")
            xx += len(txt) * cw
        if cursor and partial is not None and i == len(shown) - 1:
            fig.text(xx, yy, "\u258F", fontsize=font, family="monospace", color=T["cursor"], va="top")
    if res is not None:
        kind, payload, note = res
        if kind == "text":
            fig.text(0.515, 0.87, payload, fontsize=font, family="monospace", color=T["text"], va="top")
        else:
            ax = fig.add_axes([0.505, 0.13, 0.46, 0.75], zorder=5); ax.imshow(payload); ax.axis("off")
        if note: fig.text(0.515, 0.10, note, fontsize=12, color=T["text"], va="center", wrap=True)
    fig.canvas.draw()
    buf = bytes(fig.canvas.buffer_rgba())
    plt.close(fig)
    return buf


def _chunk(args):
    cfg, typed, results, plan, out = args
    proc = open_writer(out, cfg["size"], cfg["fps"])
    for k, partial, r, cursor, rep in plan:
        buf = _draw(cfg, typed, k, partial, results[r] if r is not None else None, cursor)
        for _ in range(rep):
            proc.stdin.write(buf)
    proc.stdin.close(); proc.wait()
    return out


def _result_image(show, ns, size):
    """Draw a step's result once, as an image the frame workers can paste (they cannot run the step's code)."""
    import numpy as np
    W, H = size
    fig = plt.figure(figsize=(0.46 * W / 100, 0.75 * H / 100), dpi=100, facecolor="white")
    ax = fig.add_axes([0.11, 0.09, 0.86, 0.84])
    show(ns, ax)
    fig.canvas.draw()
    img = np.asarray(fig.canvas.buffer_rgba()).copy()
    plt.close(fig)
    return img


def render(steps, out, title="lab.py", fps=30, chars_per_frame=3, size=(1920, 1080), max_lines=34, font=12.5,
           out_title="output", header="", footer="", n_workers=None, comment_pause_s=0.7):
    """Run the steps in order (one shared namespace), then draw the frames in parallel worker processes, each encoding
    its own clip (Quick Sync if available), and join the clips losslessly."""
    import multiprocessing as mp, tempfile
    from pathlib import Path
    cfg = dict(size=size, font=font, max_lines=max_lines, header=header, footer=footer, title=title,
               out_title=out_title, fps=fps)
    ns: dict = {}
    typed: list = []
    results: list = []
    plan: list = []                                   # (typed count, partial line, result index, cursor, repeat)
    cur = None
    for st in steps:
        if typed:
            typed.append(None)
        if st.think_s: plan.append((len(typed), None, cur, True, int(st.think_s * fps)))
        for ln in _code_lines(st.code):
            flat = "".join(t for t, _ in ln)
            n = 0
            while True:
                n = min(len(flat), n + chars_per_frame)
                part, left = [], n
                for txt, col in ln:
                    if left <= 0: break
                    part.append((txt[:left], col)); left -= len(txt)
                plan.append((len(typed), part, cur, True, 1))
                if n >= len(flat): break
            typed.append(ln)
            if flat.lstrip().startswith("#") and comment_pause_s:     # pause after a comment: the plan before the code
                plan.append((len(typed), None, cur, True, int(comment_pause_s * fps)))
        exec(st.code, ns)
        cur = None
        if st.show is not None:
            probe = plt.figure(); ax = probe.add_subplot()
            r = st.show(ns, ax); plt.close(probe)
            results.append(("text", r, st.note) if isinstance(r, str) else ("plot", _result_image(st.show, ns, size), st.note))
            cur = len(results) - 1
        plan.append((len(typed), None, cur, False, int(st.hold_s * fps)))
    nw = workers(n_workers)
    cuts = [round(i * len(plan) / nw) for i in range(nw + 1)]
    tmp = Path(tempfile.mkdtemp(prefix="codecast_"))
    jobs = [(cfg, typed, results, plan[a:b], tmp / f"part{i:02d}.mp4") for i, (a, b) in enumerate(zip(cuts[:-1], cuts[1:])) if b > a]
    if len(jobs) == 1:
        parts = [_chunk(jobs[0])]
    else:
        with mp.get_context("spawn").Pool(len(jobs)) as pool:
            parts = pool.map(_chunk, jobs)
    concat(parts, out)
    shutil.rmtree(tmp, ignore_errors=True)
    keep_iteration(out)
    return out


def keep_iteration(out):
    """Copy a finished render to <dir>/iterations/<stem>_vNN<ext>, never overwriting, so every version stays
    comparable. Returns the iteration path."""
    from pathlib import Path
    out = Path(out); d = out.parent / "iterations"; d.mkdir(exist_ok=True)
    n = 1 + max([int(p.stem.rsplit("_v", 1)[1]) for p in d.glob(f"{out.stem}_v*{out.suffix}")
                 if p.stem.rsplit("_v", 1)[1].isdigit()] or [0])
    dst = d / f"{out.stem}_v{n:02d}{out.suffix}"
    shutil.copy2(out, dst)
    return dst
