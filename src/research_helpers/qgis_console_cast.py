"""QGIS console cast: type a block into the real Python console editor, run it there, and film the result building up
on the map. Run inside QGIS after qgis_tutor.py (needs T, iface):

    exec(open(r".../qgis_console_cast.py", encoding="utf-8").read())
    cc_setup(out_dir, chapter)
    cc_block("e01_crs", code, "caption")        # one frame per block: editor shows the code, map shows the result
    cc_finish()

Each block really runs in the console's own interpreter (Editor.runScriptCode), so the code on screen is the code
that made the map. The console writes its output to the console pane, not to the caller's stdout.
"""
import time
import console as _console_mod
from qgis.PyQt.QtWidgets import QApplication, QDockWidget
from qgis.PyQt.QtCore import Qt
from research_helpers import frame_qc as qc

CC = {}


def _pump(n=20, dt=0.05):
    for _ in range(n):
        QApplication.processEvents(); time.sleep(dt)


def cc_setup(out_dir, chapter, console_width=560, layers_width=215, font_zoom=0):
    """Empty project; Layers panel narrow on the left, map in the middle, the Python console editor on the right
    (shell output hidden, a clean tab named after the chapter, larger font); 16:9 window."""
    from qgis.core import QgsProject
    QgsProject.instance().clear()
    mw = iface.mainWindow()
    for d in mw.findChildren(QDockWidget):
        if d.objectName() not in ("Layers", "PythonConsole"): d.hide()
    if not iface.actionShowPythonDialog().isChecked(): iface.actionShowPythonDialog().trigger()
    _pump()
    cw = _console_mod.console._console.console
    if not cw.tabEditorWidget.isVisible():
        cw.show_editor_action.trigger()
    cw.shell_output.clearConsole() if hasattr(cw.shell_output, "clearConsole") else cw.shell_output.clear()
    dock = next(d for d in mw.findChildren(QDockWidget) if d.objectName() == "PythonConsole")
    layers = next(d for d in mw.findChildren(QDockWidget) if d.objectName() == "Layers")
    mw.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock); dock.show()
    mw.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, layers); layers.show()
    T.frame_16x9(); _pump()
    mw.resizeDocks([dock, layers], [console_width, layers_width], Qt.Orientation.Horizontal); _pump()
    cw.splitter.setSizes([0, 1])                      # hide the shell pane: the editor is what we teach
    cw.splitterEditor.setSizes([0, 1]) if cw.splitterEditor.count() > 1 else None
    tabs = cw.tabEditorWidget
    tabs.newTabEditor(tabName=f"{chapter}.py"); _pump(5)
    for i in reversed(range(tabs.count() - 1)): tabs.removeTab(i)
    CC.update(cw=cw, out=out_dir, shots=[])
    ed = _editor()
    if font_zoom: ed.zoomIn(font_zoom)
    from qgis.PyQt.Qsci import QsciScintilla
    ed.setWhitespaceVisibility(QsciScintilla.WhitespaceVisibility.WsInvisible)
    ed.setWrapMode(QsciScintilla.WrapMode.WrapWord); ed.setWrapVisualFlags(QsciScintilla.WrapVisualFlag.WrapFlagByText)
    T.begin(out_dir, chapter)


def _editor():
    w = CC["cw"].tabEditorWidget.currentWidget()
    return next(ch for ch in w.findChildren(object) if type(ch).__name__ == "Editor")


def cc_block(name, code, caption, expect=None, wait=40):
    """Show the code in the editor, run it there, wait for the map, take one film frame and check it."""
    ed = _editor()
    sh = CC["cw"].shell_output
    before = sh.text() if hasattr(sh, "text") else ""
    ed.setText(code.strip() + "\n"); _pump(5)
    ed.runScriptCode()
    ed.setModified(False)                             # or the tab title gains a '*' per block
    _pump(wait)
    iface.mapCanvas().refresh(); _pump(wait)
    T.shot(name, None, [], caption, film=True)
    png = f"{CC['out']}/figs/{name}.png"
    e = {"size": (1920, 1080)}
    e.update(expect or {})
    issues = qc.check(png, e)
    new = (sh.text() if hasattr(sh, "text") else "")[len(before):]
    if "Error" in new or "Traceback" in new:                # the block failed inside the console
        issues.append("console error: " + new.strip().splitlines()[-1][:160])
    print(("OK   " if not issues else "FIX  ") + name + ("" if not issues else ": " + "; ".join(issues)),
          file=open(f"{CC['out']}/cc.log", "a", encoding="utf-8"))
    CC["shots"].append(png)
    return issues


def cc_finish():
    T.end()
    qc.sheet(CC["shots"], f"{CC['out']}/sheet.png")
