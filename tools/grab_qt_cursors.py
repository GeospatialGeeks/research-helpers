"""Save the real cursors QGIS shows (Qt's arrow, open hand, closed hand, I-beam, busy) as PNGs with transparency,
for screen films. Run inside QGIS:  qgis-bin.exe --noversioncheck --code tools/grab_qt_cursors.py
Writes research-helpers/assets/cursors/<name>.png and hotspots.json, then quits QGIS."""
import ctypes, json, os
from ctypes import wintypes
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtGui import QImage
from qgis.PyQt.QtWidgets import QApplication

OUT = "C:/Users/Owner/dev/research-helpers/assets/cursors"
os.makedirs(OUT, exist_ok=True)
u32 = ctypes.windll.user32


class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", wintypes.BOOL), ("xHotspot", wintypes.DWORD), ("yHotspot", wintypes.DWORD),
                ("hbmMask", wintypes.HBITMAP), ("hbmColor", wintypes.HBITMAP)]


u32.GetCursor.restype = wintypes.HANDLE
u32.GetIconInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(ICONINFO)]


def grab():
    log = []; hot = {}
    for name, shape in [("arrow", Qt.CursorShape.ArrowCursor), ("open_hand", Qt.CursorShape.OpenHandCursor),
                        ("closed_hand", Qt.CursorShape.ClosedHandCursor), ("ibeam", Qt.CursorShape.IBeamCursor),
                        ("busy", Qt.CursorShape.BusyCursor), ("pointing_hand", Qt.CursorShape.PointingHandCursor)]:
        QApplication.setOverrideCursor(shape); QApplication.processEvents()
        h = u32.GetCursor()
        try:
            img = QImage.fromHICON(int(h))
            ii = ICONINFO(); u32.GetIconInfo(h, ctypes.byref(ii))
            img.save(f"{OUT}/{name}.png"); hot[name] = [ii.xHotspot, ii.yHotspot, img.width(), img.height()]
            log.append(f"{name} {img.width()}x{img.height()} hot {ii.xHotspot},{ii.yHotspot}")
        except Exception as e:
            log.append(f"{name} failed: {e}")
        QApplication.restoreOverrideCursor(); QApplication.processEvents()
    # The arrow is the Windows system cursor, not a Qt bitmap: load it directly.
    u32.LoadCursorW.restype = wintypes.HANDLE
    h = u32.LoadCursorW(None, ctypes.c_void_p(32512))            # IDC_ARROW
    img = QImage.fromHICON(int(h)); ii = ICONINFO(); u32.GetIconInfo(h, ctypes.byref(ii))
    img.save(f"{OUT}/arrow.png"); hot["arrow"] = [ii.xHotspot, ii.yHotspot, img.width(), img.height()]
    log.append(f"arrow (system) {img.width()}x{img.height()} hot {ii.xHotspot},{ii.yHotspot}")
    json.dump(hot, open(f"{OUT}/hotspots.json", "w"), indent=1)
    open(f"{OUT}/grab_log.txt", "w").write("\n".join(log))
    QApplication.quit()


QTimer.singleShot(3000, grab)
