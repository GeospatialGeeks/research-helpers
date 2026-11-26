"""Background tutorial pipeline for QGIS: screenshots with automatic numbered markers, and a LaTeX fragment per
chapter, without touching the mouse or the screen.

Load inside QGIS (QGIS MCP execute_code) with:
    exec(open(r"C:/Users/Owner/.claude/skills/gui-tutorial-builder/scripts/qgis_tutor.py", encoding="utf-8").read())
then run a chapter script, which calls:

    T.begin(out_dir, chapter_name)              start a chapter (figures go to out_dir/figs, text to out_dir/tex)
    T.text(r"LaTeX paragraph")                  narrative between screenshots
    T.shot(name, target, marks, caption)        grab target, draw numbered rings on marks, write \\shot{} in the tex
    T.end()                                     write out_dir/tex/<chapter>.tex

Targets: None (main window), a QWidget (dialog, dock, menu), or a dock/dialog title string.
Marks, numbered in order: a QWidget, a string (first visible child whose text/title/tooltip/objectName contains it),
a QAction (its toolbar button), or an (x, y) point in target pixels.
Helpers: T.dock(title), T.find(root, text), T.tool(alg_id, params) (pre-filled Processing dialog), T.later(fn),
T.top(title_prefix), T.close(title_prefix), T.menu(name) (opens a main-menu dropdown as a widget to grab).

Every execute_code call has a fresh namespace: re-run the exec line at the top of each call; state that must
persist (the open chapter) lives on builtins.T_STATE.
"""
import builtins
import json
import os
import re

from qgis.core import *  # noqa: F401,F403
from qgis.PyQt.QtCore import QPoint, QRect, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QFont, QPainter, QPen
from qgis.PyQt.QtWidgets import (QAbstractButton, QAction, QApplication, QComboBox, QDockWidget, QGroupBox, QLabel,
                                 QLineEdit, QMenu, QTabBar, QToolButton, QWidget)
from qgis.utils import iface

RED = QColor("#e8202a")


class _Tutor:
    def __init__(self):
        self.s = getattr(builtins, "T_STATE", None)

    # ---------- chapter bookkeeping
    def begin(self, out_dir, chapter):
        os.makedirs(os.path.join(out_dir, "figs"), exist_ok=True)
        os.makedirs(os.path.join(out_dir, "tex"), exist_ok=True)
        builtins.T_STATE = self.s = {"out": out_dir, "chapter": chapter, "parts": [], "shots": []}

    def text(self, latex):
        self.s["parts"].append(latex.strip() + "\n")

    def end(self):
        p = os.path.join(self.s["out"], "tex", f"{self.s['chapter']}.tex")
        open(p, "w", encoding="utf-8").write("\n".join(self.s["parts"]))
        json.dump(self.s["shots"], open(p.replace(".tex", ".json"), "w"), indent=1)
        return p

    # ---------- finding widgets
    def dock(self, title):
        for d in iface.mainWindow().findChildren(QDockWidget):
            if d.windowTitle().lower().startswith(title.lower()) or d.objectName().lower().startswith(title.lower()):
                return d
        return None

    def top(self, prefix):
        return next((w for w in QApplication.topLevelWidgets() if w.isVisible() and w.windowTitle().lstrip("*").startswith(prefix)), None)

    def close(self, prefix):
        for w in QApplication.topLevelWidgets():
            if w.isVisible() and w.windowTitle().startswith(prefix):
                w.close()

    @staticmethod
    def _label(w):
        for attr in ("text", "title", "windowTitle", "toolTip", "currentText"):
            f = getattr(w, attr, None)
            try:
                v = f() if callable(f) else None
            except Exception:
                v = None
            if v:
                yield re.sub(r"&", "", str(v))
        yield w.objectName()

    def find(self, root, text):
        """Find a visible control by what the reader sees, in this order: label/button/field text, tab titles, items
        in lists and trees (returned as (view, index)), other widgets' text, and object names last."""
        from qgis.PyQt.QtWidgets import QAbstractItemView
        root = root or iface.mainWindow(); t = text.lower(); vis = [w for w in root.findChildren(QWidget) if w.isVisible()]
        items_only = t.startswith("item:")
        if items_only:
            t = t[5:]
            vis = [w for w in vis if isinstance(w, QAbstractItemView)]
        def shown(w):
            for attr in ("text", "title", "currentText", "windowTitle"):
                f = getattr(w, attr, None)
                try:
                    v = f() if callable(f) else None
                except Exception:
                    v = None
                if v:
                    yield str(v).replace("&", "")
        for w in vis:
            if isinstance(w, (QLabel, QAbstractButton, QLineEdit, QComboBox, QGroupBox)) and any(t in s.lower() for s in shown(w)):
                return w
        for bar in [w for w in vis if isinstance(w, QTabBar)]:
            for i in range(bar.count()):
                if t in bar.tabText(i).lower():
                    return (bar, i)
        for v in [w for w in vis if isinstance(w, QAbstractItemView)]:
            mdl = v.model()
            if mdl is None:
                continue
            stack = [mdl.index(r, 0) for r in range(min(mdl.rowCount(), 500))]
            while stack:
                ix = stack.pop(0)
                if t in str(ix.data() or "").lower() and v.visualRect(ix).isValid():
                    return (v, ix)
                stack += [mdl.index(r, 0, ix) for r in range(min(mdl.rowCount(ix), 200))]
        for w in vis:
            if any(t in s.lower() for s in shown(w)) or t in (w.toolTip() or "").lower():
                return w
        return next((w for w in vis if t in w.objectName().lower()), None)

    def menu(self, name):
        """Open a main-menu dropdown (e.g. 'Plugins') without the mouse; returns the QMenu to grab."""
        bar = iface.mainWindow().menuBar()
        for a in bar.actions():
            if a.text().replace("&", "").lower() == name.lower():
                m = a.menu(); g = bar.actionGeometry(a)
                m.popup(bar.mapToGlobal(g.bottomLeft())); QApplication.processEvents()
                return m
        return None

    def action(self, text):
        """A main-window QAction by its menu text (object names change between QGIS versions)."""
        t = text.lower().rstrip(".…"); acts = iface.mainWindow().findChildren(QAction)
        name = lambda a: a.text().replace("&", "").lower().rstrip(".…")
        return next((a for a in acts if name(a) == t), None) or next((a for a in acts if name(a).startswith(t)), None) \
            or next((a for a in acts if t in name(a)), None)

    def tool(self, alg_id, params, size=(1150, 820)):
        import processing
        builtins._dlg = processing.createAlgorithmDialog(alg_id, params)
        builtins._dlg.show(); QApplication.processEvents()
        builtins._dlg.setMinimumSize(size[0], size[1])  # resize() is ignored by Processing dialogs; this sticks
        builtins._dlg.raise_(); QApplication.processEvents()
        return builtins._dlg

    @staticmethod
    def later(fn, ms=300):
        QTimer.singleShot(ms, fn)

    # ---------- screenshots
    def _rect(self, target, m):
        """Rectangle of mark m in target coordinates."""
        from qgis.PyQt.QtWidgets import QAbstractItemView
        if isinstance(m, tuple) and len(m) == 2 and isinstance(m[0], QAbstractItemView):
            v, ix = m; r = v.visualRect(ix); vp = v.viewport()
            return QRect(vp.mapTo(target, r.topLeft()) if target.isAncestorOf(vp) else target.mapFromGlobal(vp.mapToGlobal(r.topLeft())), r.size())
        if isinstance(m, tuple) and len(m) == 2 and isinstance(m[0], QTabBar):
            bar, i = m; r = bar.tabRect(i); return QRect(bar.mapTo(target, r.topLeft()), r.size())
        if isinstance(m, tuple):   # (x, y) in image pixels of the saved PNG
            d = getattr(self, "_dpr", 1.0)
            return QRect(int(m[0] / d) - 12, int(m[1] / d) - 12, 24, 24)
        if isinstance(m, QAction):
            for tb in iface.mainWindow().findChildren(QToolButton):
                if tb.defaultAction() is m and tb.isVisible():
                    m = tb; break
            else:
                return None
        if isinstance(m, str) and isinstance(target, QMenu):
            a = next((a for a in target.actions() if m.lower() in a.text().replace("&", "").lower()), None)
            return target.actionGeometry(a) if a else None
        if isinstance(m, str):
            m = self.find(target, m)
            return self._rect(target, m) if m is not None else None
        if isinstance(m, QWidget):
            tl = m.mapTo(target, QPoint(0, 0)) if (target is m or target.isAncestorOf(m)) else target.mapFromGlobal(m.mapToGlobal(QPoint(0, 0)))
            return QRect(tl, m.size())
        return None

    def shot(self, name, target=None, marks=(), caption="", width=r"\linewidth"):
        if isinstance(target, str):
            target = self.dock(target) or self.top(target)
        target = target or iface.mainWindow()
        QApplication.processEvents()
        pm = target.grab(); dpr = pm.devicePixelRatio() or 1.0; self._dpr = dpr
        p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = QFont("Arial"); f.setBold(True); f.setPointSizeF(10); p.setFont(f)
        missing = []
        for n, m in enumerate(marks, 1):
            r = self._rect(target, m)
            if r is None:
                missing.append(str(m)); continue
            r = r.adjusted(-4, -3, 4, 3)
            p.setPen(QPen(RED, 3)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawRoundedRect(r, 6, 6)
            W, H = int(pm.width() / dpr), int(pm.height() / dpr)
            big = r.width() * r.height() > 0.08 * W * H
            cx, cy = (r.left() + 8, r.top() + 8) if big else (r.right() - 9, r.top() - 15)
            c = QRect(max(2, min(W - 24, cx)), max(2, min(H - 24, cy)), 22, 22)
            p.setBrush(RED); p.setPen(Qt.PenStyle.NoPen); p.drawEllipse(c)
            p.setPen(QColor("white")); p.drawText(c, int(Qt.AlignmentFlag.AlignCenter), str(n))
        p.end()
        path = os.path.join(self.s["out"], "figs", f"{name}.png"); pm.save(path)
        line = f"\\shot{{{name}}}{{{caption}}}{{{width}}}\n"
        old = [k for k, q in enumerate(self.s["parts"]) if q.startswith("\\shot{" + name + "}")]
        for k in reversed(old[1:]):                        # retake: keep the first position, drop duplicates
            self.s["parts"].pop(k)
        if old:
            self.s["parts"][old[0]] = line
        else:
            self.s["parts"].append(line)
        self.s["shots"] = [r for r in self.s["shots"] if r["name"] != name]
        self.s["shots"].append({"name": name, "caption": caption, "marks": len(marks), "missing": missing})
        return missing


T = _Tutor()
