"""Text and its position in an image, with the OCR built into Windows (Windows.Media.Ocr): nothing to install.
Runs winocr.ps1 under Windows PowerShell 5.1 (WinRT is not reachable from PowerShell 7).

    from research_helpers import winocr
    words = winocr.words("frame.png")            # [{"t": word, "l": its line, "x", "y", "w", "h"}, ...]
    winocr.find("frame.png", "Run")              # centre (x, y) of the best match, or None
    winocr.map_scale("frame.png")                # QGIS status bar scale denominator, e.g. 277397, or None
"""
import json, re, subprocess, tempfile
from pathlib import Path
from PIL import Image

PS = Path(__file__).with_name("winocr.ps1")


def words(path):
    o = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS), str(Path(path).resolve())],
                       capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    w = json.loads(o or "[]", strict=False)
    return w if isinstance(w, list) else [w]


def find(path, text):
    from rapidfuzz import fuzz
    best = None
    for w in words(path):
        sc = fuzz.ratio(text.lower(), w["l"].lower())
        if best is None or sc > best[0]: best = (sc, w)
    if not best or best[0] < 70: return None
    w = best[1]; return (int(w["x"] + w["w"] / 2), int(w["y"] + w["h"] / 2))


def map_scale(path, strip=40):
    """Read 'Scale 1:NNN' from the bottom status bar of a QGIS frame (cropped and enlarged first)."""
    im = Image.open(path); w, h = im.size
    tmp = Path(tempfile.gettempdir()) / "winocr_strip.png"
    im.crop((0, h - strip, w, h)).resize((w * 2, strip * 2)).save(tmp)
    line = " ".join(dict.fromkeys(x["l"] for x in words(tmp)))
    m = re.search(r"Scale\s*1?\s*:\s*([\d,.\s]{2,14})", line)
    return int(re.sub(r"\D", "", m.group(1))) if m and re.sub(r"\D", "", m.group(1)) else None
