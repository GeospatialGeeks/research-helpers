"""Fonts for scripts other than Latin, shared by every output: LaTeX (stack, manuscripts, books), HTML and slide
renderers (azadi.asia carousels, notebooks), and QGIS maps.

One place decides which font draws Urdu, so a book, an essay, an Instagram slide and a map label look the same.

    from research_helpers import fonts
    fonts.urdu()            -> the best Urdu Nastaliq font installed here, e.g. "Jameel Noori Nastaleeq"
    fonts.latex_urdu()      -> XeLaTeX commands defining \\urdufont (used by rhurdu.sty through the stack)
    fonts.css_urdu()        -> a CSS font-family list with a Google Fonts fallback, for web pages and slide renderers
    fonts.check()           -> which candidates are installed, for `python -m research_helpers.fonts`

Lessons (Nov 2026):
- Nastaliq needs a shaping engine (XeLaTeX or LuaLaTeX with HarfBuzz; browsers; Qt). pdfLaTeX cannot set it.
- Jameel Noori Nastaleeq is the font Urdu readers expect, but it is freeware without an open licence, so it is used
  when installed and never shipped. Noto Nastaliq Urdu (SIL OFL) is the portable choice for CI and the web.
- Noto Naskh Arabic is a fallback that joins correctly but is Naskh, not Nastaliq: acceptable for map labels, not for
  body text Urdu readers will read at length.
- In HTML renderers, wait for document.fonts.ready before capturing, or the first render uses a fallback font and
  letters do not join (seen in the azadi.asia slide renderer).
- Urdu numerals (۰۱۲۳۴۵۶۷۸۹, the Extended Arabic-Indic digits) are separate characters; convert with to_urdu_digits().
- Keep Urdu text in UTF-8 source files and never pass it through pdfLaTeX; the stack switches such books to XeLaTeX.
"""
import os
from pathlib import Path

URDU = ["Jameel Noori Nastaleeq", "Noto Nastaliq Urdu", "Alvi Nastaleeq", "Noto Naskh Arabic"]
URDU_WEB = "https://cdn.jsdelivr.net/npm/@fontsource/noto-nastaliq-urdu@5.2.5/files/noto-nastaliq-urdu-arabic-400-normal.woff2"  # OFL, pinned; used by stack/site.css
SHIPPED = Path(__file__).parent / "stack" / "fonts"     # OFL files only
_DIRS = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", Path.home() / "AppData/Local/Microsoft/Windows/Fonts",
         Path("/usr/share/fonts"), Path.home() / ".fonts", Path.home() / "Library/Fonts", SHIPPED]


def _installed():
    names = set()
    for d in _DIRS:
        if d.exists():
            for f in d.rglob("*.[ot]tf"):
                names.add(f.stem.replace("-", " ").lower())
    return names


def check():
    """Each Urdu candidate and whether a file for it is installed or shipped."""
    have = _installed()
    return {n: any(n.lower().replace(" ", "") in h.replace(" ", "") for h in have) for n in URDU}


def urdu():
    """The first installed Urdu font from URDU (Nastaliq preferred), or the last entry as a name to request."""
    c = check()
    return next((n for n in URDU if c[n]), URDU[-1])


def path_of(name):
    """The file of an installed font, or None. XeLaTeX on Windows (MiKTeX) cannot find fonts in C:/Windows/Fonts by
    name, so the stack loads them by path."""
    key = name.lower().replace(" ", "")
    for d in _DIRS:
        if d.exists():
            for f in d.rglob("*.[ot]tf"):
                if f.stem.lower().replace(" ", "").replace("-", "") in (key, key + "regular"):
                    return f
    return None


def latex_urdu(size_scale=1.15):
    """XeLaTeX: \\urdufont, Arabic script shaping with Urdu letter and digit forms, a little larger because Nastaliq
    reads small. Loaded by file path when the font file is found (needed on Windows), else by name."""
    f = urdu(); p = path_of(f)
    opts = f"Script=Arabic,Language=Urdu,Scale={size_scale}"
    if p:
        return f"\\newfontfamily\\urdufont{{{p.stem}}}[Path={p.parent.as_posix()}/,Extension={p.suffix},{opts}]"
    return f"\\newfontfamily\\urdufont{{{f}}}[{opts}]"


def css_urdu():
    """CSS font-family list: the installed favourite first, then the OFL web font (load URDU_WEB), then Naskh."""
    return "'Jameel Noori Nastaleeq', 'Noto Nastaliq Urdu', 'Noto Naskh Arabic', serif"


def to_urdu_digits(s):
    """Western digits to Urdu (Extended Arabic-Indic) digits: 2026 -> ۲۰۲۶."""
    return str(s).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


if __name__ == "__main__":
    for k, v in check().items():
        print(f"{'yes' if v else ' no'}  {k}")
    print("chosen:", urdu())
