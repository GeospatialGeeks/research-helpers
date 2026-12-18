"""Films of QGIS steps without touching the mouse: the whole window, the tool opening, each parameter typed character
by character, then the result drawn. Load inside QGIS after qgis_tutor.py (needs its T object):

    exec(open(".../qgis_tutor.py").read()); exec(open(".../qgis_film.py").read())
    F = Film(out_mp4, ffmpeg)            # frames are 1920 x 1080, white-padded
    F.hold(1.5)                          # the window as it is: the layer before the operation
    dlg = T.tool("native:buffer", {...full params...})
    F.type(dlg, "300", find="300")       # retype a field that already holds "300", grabbing as it grows
    F.run(lambda: processing.run(...))   # run, wait for the canvas, hold on the result
    F.save()

type() finds the widget whose text equals `find` (so prefill the dialog with the final value), clears it and types
it back `step` characters per frame. Works for QLineEdit, QPlainTextEdit, QgsCodeEditor/QsciScintilla and spin boxes.
"""
import os, shutil, subprocess, tempfile, time
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QImage, QPainter, QColor
from qgis.PyQt.QtWidgets import QApplication, QWidget


class Film:
    def __init__(self, out, ffmpeg="ffmpeg", fps=12, size=(1920, 1080)):
        self.out, self.ff, self.fps, self.size = out, ffmpeg, fps, size
        self.dir = tempfile.mkdtemp(prefix="qgisfilm_"); self.n = 0; self.target = None

    def _wait(self, s=0.3):
        c = iface.mapCanvas(); t0 = time.time()
        while time.time() - t0 < s or (c.isDrawing() and time.time() - t0 < 30):
            QApplication.processEvents(); time.sleep(0.03)

    def grab(self, repeat=1):
        QApplication.processEvents()
        pm, _ = T._compose(self.target)
        W, H = self.size
        img = QImage(W, H, QImage.Format.Format_RGB32); img.fill(QColor("white"))
        s = pm.scaled(W, H, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        p = QPainter(img); p.drawPixmap((W - s.width()) // 2, (H - s.height()) // 2, s); p.end()
        for _ in range(repeat):
            self.n += 1; img.save(os.path.join(self.dir, f"f{self.n:05d}.png"))

    def hold(self, seconds, target="keep"):
        if target != "keep": self.target = target
        self._wait(0.4); self.grab(max(1, int(seconds * self.fps)))

    def _widget(self, root, find):
        for w in root.findChildren(QWidget):
            for getter in ("text", "toPlainText"):
                g = getattr(w, getter, None)
                try:
                    if callable(g) and str(g()) == str(find) and w.isVisible():
                        return w
                except Exception:  # noqa: BLE001
                    pass
        return None

    def type(self, root, text, find=None, step=2, pause=1.0):
        self.target = root
        w = self._widget(root, find if find is not None else text)
        if w is None:
            self.hold(pause); return False
        setter = next((getattr(w, m) for m in ("setText", "setPlainText") if hasattr(w, m)), None)
        if setter is None:
            self.hold(pause); return False
        for k in range(0, len(text) + 1, step):
            setter(text[:k]); self.grab()
        setter(text); self.grab(int(pause * self.fps))
        return True

    def run(self, fn, hold=2.5, target=None):
        fn(); self.target = target; self._wait(1.0); self.grab(int(hold * self.fps))

    def save(self):
        subprocess.run([self.ff, "-y", "-loglevel", "error", "-framerate", str(self.fps), "-i",
                        os.path.join(self.dir, "f%05d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", self.out])
        shutil.rmtree(self.dir, ignore_errors=True)
        return self.out
