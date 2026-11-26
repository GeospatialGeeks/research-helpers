# Urdu, accessible tutorials and screenshot books

Added November 2026 from the QGIS book ("Know your study area with QGIS") and the azadi.asia carousels.

## Urdu (Nastaliq) everywhere

`research_helpers.fonts` is the one place that decides which font draws Urdu:

| Output | How |
|---|---|
| Stack PDFs (manual, pamphlet, report) | XeLaTeX; the stack defines `\urdufont` from `fonts.latex_urdu()`; projects load `rhurdu.sty` and write `\urdu{کوئٹہ شہر}` or an `urdupara` environment |
| HTML pages and slide renderers (azadi.asia) | `fonts.css_urdu()` for `font-family`; load `fonts.URDU_WEB` (Noto Nastaliq Urdu) as a web font; wait for `document.fonts.ready` before capturing |
| QGIS labels | a font from `fonts.URDU` that is installed; Qt shapes Nastaliq |
| Urdu numerals | `fonts.to_urdu_digits(2026)` gives ۲۰۲۶ |

Lessons:
- pdfLaTeX cannot shape Nastaliq. Any document with Urdu builds with XeLaTeX (set `engine = "xelatex"`).
- MiKTeX's XeLaTeX cannot find fonts in `C:\Windows\Fonts` by name; `fonts.latex_urdu()` loads them by path.
- Jameel Noori Nastaleeq is what Urdu readers expect, but it has no open licence: used when installed, never
  shipped. Noto Nastaliq Urdu (OFL) is the portable choice for GitHub builds and the web.
- `Language=Urdu` gives Urdu letter and digit forms (otherwise some digits take Arabic shapes).
- `python -m research_helpers.fonts` lists which candidates are installed.

## Accessible tutorials: rhtutorial.sty

`\usepackage[accessible]{rhtutorial}` gives sans-serif ragged-right text and the boxes `\goal`, `\checkbox`,
`\question`, `\checklist{\item ...}`, plus `\shot{file}{caption}{width}` whose caption is also alt text.
Rules it encodes: one idea per box, the same Goal, Steps, Check rhythm in every chapter, never colour alone (each box
has a bold word), wide line spacing, and a caption for every image.

Not yet possible: a tagged PDF (PDF/UA). `\DocumentMetadata` needs the `pdfmanagement-testphase` package, which MiKTeX
failed to install (Nov 2026, "unknown archive file size"). Until then, provide an HTML version for screen-reader users.

## Screenshot books from QGIS: qgis_tutor.py

`research_helpers.qgis_tutor` runs inside QGIS (via the QGIS MCP `execute_code`, or the Python console) and needs no
mouse or screen: it opens dialogs pre-filled, grabs them with Qt, finds the controls to mark by their visible text,
draws numbered markers, and writes one LaTeX chapter per script for the stack. Use it with `research_helpers.qgis`
(`vec`, `add`, `single`, `cat`, `label`, `layout`) for styling and layouts. Full lessons are in
`~/.claude/skills/gui-tutorial-builder/SKILL.md` and in `docs/qgis.md`.

A book project is a normal stack project: `document.toml` with `layouts = ["manual"]`, `engine = "xelatex"`,
`defines = ["preamble_book"]` (which loads rhtutorial and rhurdu) and one `chapters` entry per chapter file.
Example: `AhmadAmmar.github.io/guides/study-area/qgis/book`.
