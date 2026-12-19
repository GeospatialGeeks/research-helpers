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
        ds = iface.mainWindow().findChildren(QDockWidget); t = title.lower()
        return (next((d for d in ds if d.objectName().lower() == t.replace(" ", "")), None)   # the real panel by object name
                or next((d for d in ds if d.windowTitle().lower() == t and d.objectName()), None)  # a nameless twin may share the title
                or next((d for d in ds if d.windowTitle().lower() == t), None)          # exact title first: "Browser",
                or next((d for d in ds if d.windowTitle().lower().startswith(t) and d.isVisible()), None)   # not "Browser (2)"
                or next((d for d in ds if d.windowTitle().lower().startswith(t) or d.objectName().lower().startswith(t)), None))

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
        self.centre(builtins._dlg.window())             # the window, not its inner form; standard size and place (setMinimumSize sticks; resize alone not)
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
            txt = str(ix.data() or "")                     # a list row is wide: the target is its icon and text
            if txt and r.width() > 200:
                r = QRect(r.left(), r.top(), min(r.width(), v.fontMetrics().horizontalAdvance(txt) + 48), r.height())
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

    # ---------- the house style: the whole application window, dialogs on top where they really are
    TITLE_H = 32

    def _titled(self, w):
        """w.grab() plus a Windows 11-style title bar (Qt cannot grab the native frame without the screen)."""
        from qgis.PyQt.QtGui import QPixmap
        g = w.grab(); dpr = g.devicePixelRatio() or 1.0
        if isinstance(w, QMenu):
            return g, 0
        H = self.TITLE_H
        pm = QPixmap(int(g.width()), int(g.height() + H * dpr)); pm.setDevicePixelRatio(dpr); pm.fill(QColor("#f3f3f3"))
        p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W = g.width() / dpr
        ic = w.windowIcon() if not w.windowIcon().isNull() else iface.mainWindow().windowIcon()
        p.drawPixmap(10, 8, ic.pixmap(16, 16))
        f = QFont("Segoe UI"); f.setPointSizeF(9); p.setFont(f); p.setPen(QColor("#1a1a1a"))
        p.drawText(QRect(34, 0, int(W) - 180, H), int(Qt.AlignmentFlag.AlignVCenter), w.windowTitle())
        p.setPen(QPen(QColor("#333333"), 1))
        x = W - 46 * 3
        p.drawLine(int(x + 18), H // 2, int(x + 28), H // 2)                       # minimise
        p.drawRect(int(x + 46 + 18), H // 2 - 5, 10, 10)                           # maximise
        p.drawLine(int(x + 92 + 18), H // 2 - 5, int(x + 92 + 28), H // 2 + 5)     # close
        p.drawLine(int(x + 92 + 28), H // 2 - 5, int(x + 92 + 18), H // 2 + 5)
        p.drawPixmap(0, H, g); p.end()
        return pm, H

    @staticmethod
    def _preview(base, H):
        """View > Preview Mode is a QGraphicsEffect, which QWidget.grab() leaves out. Re-apply QGIS's own effect
        (QgsPreviewEffect, same mode) to the canvas part of the picture, so the simulation shown is QGIS's."""
        # Rendering QgsPreviewEffect off-screen through a QGraphicsScene left the pixels unchanged (Nov 2026), so the
        # same arithmetic as QGIS's qgspreviewEffect.cpp (RGB -> LMS, drop one cone, back) is applied with NumPy.
        import numpy as np
        from qgis.gui import QgsPreviewEffect
        from qgis.PyQt.QtGui import QImage
        c = iface.mapCanvas()
        mode = getattr(builtins, "T_PREVIEW", None)      # QGIS 4 reports previewModeEnabled() False even when set
        if mode is None:
            return
        cp = c.grab(); dpr = cp.devicePixelRatio() or 1.0
        img = cp.toImage().convertToFormat(QImage.Format.Format_RGB888)
        w, h, bpl = img.width(), img.height(), img.bytesPerLine()
        a = np.frombuffer(img.constBits().asstring(bpl * h) if hasattr(img.constBits(), "asstring") else bytes(img.constBits()), np.uint8)
        a = a.reshape(h, bpl)[:, :w * 3].reshape(h, w, 3).astype(float)
        M = QgsPreviewEffect.PreviewMode
        if mode in (M.PreviewGrayscale, M.PreviewMono):
            g = a @ np.array([11, 16, 5]) / 32.0                          # qGray weights
            out = np.repeat((g if mode == M.PreviewGrayscale else np.where(g > 127, 255, 0))[..., None], 3, 2)
        else:
            rgb2lms = np.array([[17.8824, 43.5161, 4.11935], [3.45565, 27.1554, 3.86714], [0.0299566, 0.184309, 1.46709]])
            lms2rgb = np.array([[0.0809444479, -0.130504409, 0.116721066], [-0.0102485335, 0.0540193266, -0.113614708],
                                [-0.000365296938, -0.00412161469, 0.693511405]])
            lms = a @ rgb2lms.T
            if mode == M.PreviewProtanope:
                lms[..., 0] = 2.02344 * lms[..., 1] - 2.52581 * lms[..., 2]
            elif mode == M.PreviewDeuteranope:
                lms[..., 1] = 0.494207 * lms[..., 0] + 1.24827 * lms[..., 2]
            else:
                lms[..., 2] = -0.395913 * lms[..., 0] + 0.801109 * lms[..., 1]
            out = lms @ lms2rgb.T
        out = np.ascontiguousarray(np.clip(out, 0, 255).astype(np.uint8))
        img = QImage(out.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy(); img.setDevicePixelRatio(dpr)
        at = c.mapTo(iface.mainWindow(), QPoint(0, 0)) + QPoint(0, H)
        p = QPainter(base); p.drawImage(at, img); p.end()

    def _compose(self, target):
        """The house-style picture: main window (or the target if it is itself a full window, such as the Layout
        Designer), the target dialog/menu pasted on top at its real place. Returns (pixmap, origin) where origin maps
        a point in target coordinates to picture coordinates."""
        mw = iface.mainWindow()
        top = target.window() if target is not None else mw
        from qgis.PyQt.QtWidgets import QMainWindow
        if top is not mw and isinstance(top, QMainWindow):        # Layout Designer and other full windows
            base, H = self._titled(top); return base, (top, QPoint(0, H))
        base, H = self._titled(mw)
        self._preview(base, H)
        if top is mw:
            return base, (mw, QPoint(0, H))
        dpr = base.devicePixelRatio() or 1.0
        if isinstance(top, QMenu):                    # a submenu: draw the menus it hangs from first
            p = QPainter(base)
            for m in [w for w in QApplication.topLevelWidgets() if isinstance(w, QMenu) and w.isVisible() and w is not top]:
                p.drawPixmap(m.mapToGlobal(QPoint(0, 0)) - mw.mapToGlobal(QPoint(0, 0)) + QPoint(0, H), m.grab())
            p.end()
        ov, h2 = self._titled(top)
        at = top.mapToGlobal(QPoint(0, 0)) - mw.mapToGlobal(QPoint(0, 0)) + QPoint(0, H - h2)
        W, Hh = int(base.width() / dpr), int(base.height() / dpr)
        ow, oh = int(ov.width() / dpr), int(ov.height() / dpr)
        at = QPoint(max(0, min(W - ow, at.x())), max(H, min(Hh - oh, at.y())))  # keep the dialog inside the frame
        p = QPainter(base)
        for k in range(6, 0, -1):                                                   # soft shadow
            p.fillRect(QRect(at.x() - k, at.y() - k + 2, ow + 2 * k, oh + 2 * k), QColor(0, 0, 0, 10))
        p.drawPixmap(at, ov); p.setPen(QPen(QColor("#9a9a9a"), 1)); p.drawRect(QRect(at, ov.size() / dpr)); p.end()
        return base, (top, at + QPoint(0, h2))

    def shot(self, name, target=None, marks=(), caption="", width=r"\linewidth", style="window", film=False):
        """style="window" (house style): the whole QGIS window with the target on top; "crop": the target alone.
        film=True: a clean frame for research_helpers.retro_cursor: no markers drawn; the centre of each mark (in
        picture pixels) is saved in the chapter's json as "points", where the animated cursor will click."""
        if isinstance(target, str):
            target = self.dock(target) or self.top(target)
        iface.messageBar().clearWidgets()            # a stale warning bar from an earlier step must not be in the picture
        import time
        c = iface.mapCanvas(); t0 = time.time()
        while c.isDrawing() and time.time() - t0 < 30:   # never photograph a half-drawn map
            QApplication.processEvents(); time.sleep(0.1)
        QApplication.processEvents()
        if style == "window":
            pm, (frame, origin) = self._compose(target)
            target = frame
        else:
            target = target or iface.mainWindow(); pm = target.grab(); origin = QPoint(0, 0)
        dpr = pm.devicePixelRatio() or 1.0; self._dpr = dpr
        p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = QFont("Arial"); f.setBold(True); f.setPointSizeF(10); p.setFont(f)
        missing = []; points = []
        for n, m in enumerate(marks, 1):
            r = self._rect(target, m)
            if r is None:
                missing.append(str(m)); continue
            if not (isinstance(m, tuple) and len(m) == 2 and isinstance(m[0], (int, float))):
                r = r.translated(origin)                     # widget marks move with their window; (x, y) are picture pixels
            r = r.adjusted(-4, -3, 4, 3)
            points.append([round(r.center().x() * dpr), round(r.center().y() * dpr)])   # saved-PNG pixels
            if film: continue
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
        self.s["shots"].append({"name": name, "caption": caption, "marks": len(marks), "missing": missing, "points": points,
                               "size": [pm.width(), pm.height()]})
        return missing


    # ---------- plan, then capture in one go
    def run(self, steps, done=None):
        """Capture a planned shot list in one call, without blocking: each step is a dict with
            name, caption, width (optional), and callables setup(), target() -> widget or None,
            marks() -> list, teardown(); wait (ms, default 1200) between setup and the picture.
        A step may open a modal dialog in setup (e.g. iface.showLayerProperties): the picture is taken from a timer
        inside the dialog's own event loop, and teardown closes it. Progress is in builtins.T_RUN
        ({"done": n, "of": N, "errors": [...], "missing": {...}, "finished": bool}); check it with a later call."""
        builtins.T_RUN = st = {"done": 0, "of": len(steps), "errors": [], "missing": {}, "finished": False}
        it = iter(steps)

        def call(step, key, default=None):
            f = step.get(key)
            return f() if callable(f) else (f if f is not None else default)

        def nxt():
            s = next(it, None)
            if s is None:
                st["finished"] = True
                if done:
                    done()
                return
            def setup(s=s):
                try:                                         # errors inside a timer are otherwise silent
                    s["setup"]()
                except Exception as e:                       # noqa: BLE001
                    st["errors"].append(f"{s['name']} setup: {type(e).__name__}: {e}")
            if s.get("setup"):
                QTimer.singleShot(0, setup)                  # a modal dialog opened here keeps its own loop running
            QTimer.singleShot(s.get("wait", 1200), lambda s=s: capture(s))

        def capture(s):
            from qgis.PyQt.QtWidgets import QDialog
            try:
                t = call(s, "target")
                t = t.window() if t is not None else None
                if isinstance(t, QDialog) and s.get("centre", True) and not s.get("_centred"):
                    self.centre(t); s["_centred"] = True
                    QTimer.singleShot(700, lambda s=s: capture(s))   # let the window finish its new layout
                    return
            except Exception as e:                           # noqa: BLE001
                st["errors"].append(f"{s['name']} centre: {e}")
            try:
                miss = self.shot(s["name"], call(s, "target"), call(s, "marks", []) or [], s.get("caption", ""),
                                 s.get("width", r"\linewidth"), s.get("style", "window"))
                if miss:
                    st["missing"][s["name"]] = miss
            except Exception as e:                           # noqa: BLE001
                st["errors"].append(f"{s['name']} shot: {e}")
            try:
                call(s, "teardown")
            except Exception as e:                           # noqa: BLE001
                st["errors"].append(f"{s['name']} teardown: {e}")
            st["done"] += 1
            QTimer.singleShot(300, nxt)

        QTimer.singleShot(0, nxt)
        return st

    # ---------- recipes learnt so far (each returns the window to photograph)
    def layer_props(self, layer, page="Symbology"):
        """Open Layer Properties on a page (modal: use as a run() setup; target with T.top('Layer Properties'))."""
        iface.setActiveLayer(layer); iface.showLayerProperties(layer, {"Symbology": "mOptsPage_Style",
            "Labels": "mOptsPage_Labels", "Source": "mOptsPage_Source", "Information": "mOptsPage_Information",
            "Fields": "mOptsPage_SourceFields"}.get(page, page))

    def project_props(self, page="General"):
        """Project Properties on a page: opens it, then selects the page from a timer (it is modal)."""
        from qgis.PyQt.QtWidgets import QListView

        def pick():
            d = self.top("Project Properties")
            for v in (d.findChildren(QListView) if d else []):
                m = v.model()
                for r in range(m.rowCount()):
                    if m.index(r, 0).data() == page:
                        v.setCurrentIndex(m.index(r, 0))
        QTimer.singleShot(1500, pick)
        iface.actionProjectProperties().trigger()

    def browser_open(self, *path):
        """Expand Browser panel items by their visible names, e.g. browser_open('STAC', 'Earth Search (AWS)')."""
        from qgis.PyQt.QtWidgets import QTreeView
        br = self.dock("Browser"); br.show(); br.raise_()
        tv = next(v for v in br.findChildren(QTreeView) if v.isVisible()); m = tv.model(); ix = tv.rootIndex()
        for name in path:
            for _ in range(50):                                # children load asynchronously
                QApplication.processEvents()
                hit = next((m.index(r, 0, ix) for r in range(m.rowCount(ix)) if name.lower() in str(m.index(r, 0, ix).data()).lower()), None)
                if hit is not None:
                    break
                import time; time.sleep(0.1)
            if hit is None:
                return tv, None
            tv.expand(hit); ix = hit
        tv.scrollTo(ix); return tv, ix

    def designer(self, layout_name):
        """Open the Layout Designer window for a print layout; returns its window."""
        L = QgsProject.instance().layoutManager().layoutByName(layout_name)
        d = iface.openLayoutDesigner(L); w = d.window(); w.showMaximized(); QApplication.processEvents()
        return w

    @staticmethod
    def cast(window, object_name, cls):
        """A control inside a QGIS application dialog (Field Calculator, Raster Calculator, ...). Those dialogs are
        C++ classes Python does not wrap, so findChild(cls) returns None; find by object name and cast instead, e.g.
        T.cast(dlg, "builder", QgsExpressionBuilderWidget).setExpressionText(...)."""
        from qgis.PyQt import sip
        w = window.findChild(QWidget, object_name) if window else None
        return sip.cast(w, cls) if w is not None else None

    @staticmethod
    def frame_16x9(width=1280):
        """Size the main window (not maximised) so every grab, title bar included, is exactly 16:9 (1920 x 1080 at
        150 % scaling): films then fill the screen without side bars."""
        import time
        mw = iface.mainWindow(); mw.showNormal()
        for _ in range(5): QApplication.processEvents(); time.sleep(0.1)   # let hidden panels release their minimum size
        mw.setGeometry(0, 0, width, int(width * 9 / 16) - _Tutor.TITLE_H)
        for _ in range(5): QApplication.processEvents(); time.sleep(0.1)
        if mw.height() != int(width * 9 / 16) - _Tutor.TITLE_H:
            print("frame_16x9: window kept", mw.height(), "px; minimum", mw.minimumSizeHint().height(), "(hide tall panels)")

    @staticmethod
    def maximise():
        """The fixed frame for every picture: QGIS maximised, light theme, one Browser and one Layers panel."""
        from qgis.PyQt.QtGui import QGuiApplication
        QGuiApplication.styleHints().setColorScheme(Qt.ColorScheme.Light)      # startup.py's timer does not always
        QApplication.setStyle("Fusion"); QApplication.setPalette(QApplication.style().standardPalette())   # win
        mw = iface.mainWindow(); mw.showMaximized()
        for d in mw.findChildren(QDockWidget):
            if d.windowTitle().startswith("Browser (") or d.windowTitle() in ("Layer Styling", "Processing Toolbox", "Log Messages", "SCP Dock"):
                d.hide()
        QApplication.processEvents()

    @staticmethod
    def centre(dlg, frac=(0.62, 0.78)):
        """Give a dialog the standard size (a share of the QGIS window) and centre it, so every chapter matches."""
        mw = iface.mainWindow(); w, h = int(mw.width() * frac[0]), int(mw.height() * frac[1])
        dlg.setFixedSize(w, h)        # QGIS restores remembered dialog sizes; resize() and setMinimumSize() lose to it
        g = mw.geometry(); dlg.move(g.x() + (g.width() - w) // 2, g.y() + (g.height() - h) // 2)
        QApplication.processEvents()

    @staticmethod
    def wait(seconds=60):
        """Keep Qt's event loop turning until a run() finishes (QGIS does not process timers between MCP calls)."""
        import time
        for _ in range(int(seconds * 10)):
            QApplication.processEvents(); time.sleep(0.1)
            if getattr(builtins, "T_RUN", {}).get("finished"):
                break
        return getattr(builtins, "T_RUN", None)


T = _Tutor()
