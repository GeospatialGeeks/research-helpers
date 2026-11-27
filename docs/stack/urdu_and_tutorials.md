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

## Screenshot books: plan, capture, check, write (Nov 2026)

1. **Plan**: one shot-list file per book (example: `AhmadAmmar.github.io/guides/study-area/qgis/book/shots/plan.py`).
   Each step names the view or dialog to set up (pre-filled), the controls to mark, and how to close it.
2. **Capture**: `T.run(steps)` then `T.wait()` takes the whole list in one QGIS call, in the background.
3. **Check**: `shots/contact.py` puts a chapter on one sheet; fix the plan, rerun only the failed steps.
4. **Write**: the text is written last, around verified pictures and numbers.

House style (`T.shot(..., style="window")`, the default): the whole QGIS window with a Windows title bar and no
taskbar; dialogs at a standard size (`T.centre`), centred, drawn on top; separate windows (Layout Designer, Model
Designer) as their own full window; open menus drawn with their submenus.

Lessons:
- Qt timers only run while the event loop turns; QGIS does not turn it between MCP calls, so `T.wait()` does.
- Errors inside a timer are silent unless caught; `T.run` records setup, capture and teardown errors.
- QGIS restores remembered dialog sizes; only `setFixedSize` on the dialog *window* wins. `createAlgorithmDialog`
  returns the inner form; use `.window()`.
- `QWidget.grab()` leaves out View > Preview Mode (a graphics effect) and off-screen QgsPreviewEffect rendering did
  not change pixels; `T._preview` applies the colour-vision arithmetic of qgspreviewEffect.cpp to the canvas part.
  QGIS 4 reports `previewModeEnabled()` False even when set; the plan records the mode in `builtins.T_PREVIEW`.
- Application dialogs (Field Calculator, Raster Calculator) are C++ classes Python does not wrap: `T.cast(dialog,
  "builder", QgsExpressionBuilderWidget)`.
- Wait for `mapCanvas().isDrawing()` to finish and for layouts to render before the picture.
- Panel lookup prefers the exact title ("Browser", not "Browser (2)").
- Opening an attribute table from a timer inside `T.run` once froze QGIS; open it before the run.

## Browser and RStudio books (Nov 2026)

Browsers: `research_helpers.browser_tutor` (separate empty Chrome profile; placeholder-only forms; markers) and
`research_helpers.wincap` (whole-window capture in the background with PrintWindow; restores a minimised window
without focus). The user's own logged-in browser (Firefox) is used only in short foreground bursts, announced
first, with personal names blurred in figures.

RStudio, driven through the `btw` MCP session (`r-session`) and `book/shots/rstudio_shots.R` in the habitat guide:
- Start RStudio with `--disable-backgrounding-occluded-windows --disable-renderer-backgrounding
  --disable-background-timer-throttling`; otherwise Electron stops repainting a covered window and captures show
  stale frames.
- Code goes to the Console with `rstudioapi::sendToConsole()`, so the reader sees it typed with its output. Steps
  are chained with `later::later()`; completion is detected with `addTaskCallback()` because some packages
  (ENMeval) run the event loop during long computations. Long computations are not filmed: run the script
  beforehand and show its saved results.
- Pane layout per step: code -> Zoom Source, wide output -> Zoom Console, plots -> Zoom Plots. Pause about 1 s after
  a layout change before printing, because R wraps output at the console width it had when printing.
- Scripts for screenshot books keep lines under 70 characters; set Global Options > Code > Display > margin 70 and
  soft-wrap. A narrow left column makes soft-wrapped code unreadable: widen it (drag the divider).
- Helpers live in a hidden environment (`.shots`) so the Environment pane shows only the reader's objects.
- On Windows `shQuote()` defaults to single quotes, which cmd passes literally (use `type = "cmd"`), and
  `system2(env = )` is ignored (use `Sys.setenv()`).
