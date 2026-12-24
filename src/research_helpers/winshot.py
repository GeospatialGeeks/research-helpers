"""Film frames of ordinary Windows windows (File Explorer, installers) without the user's mouse or keyboard.

The window is moved off-screen and sized to the film frame, captured with PrintWindow (PW_RENDERFULLCONTENT), and
driven through UI Automation (pywinauto, backend "uia"), which invokes buttons and selects items without focus.
So a capture never takes the screen from the person using the computer.

    from research_helpers import winshot as ws
    w = ws.explorer(r"C:\\Lahore\\data", select="pakistan-latest.osm.pbf")
    ws.grab(w, "frame.png"); ws.close(w)
"""
import ctypes, os, subprocess, time
from ctypes import wintypes

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)      # physical pixels, as the film frames are
except Exception:
    pass

OFF_X, OFF_Y = -4000, 0                                # off the visible desktop
SWP_NOACTIVATE, SWP_NOZORDER = 0x0010, 0x0004


def own_window(cmd_part, timeout=30):
    """The visible window of a process we started, found by a unique part of its command line (a temporary profile
    folder, say). Use this, not find(), for apps the person may also have open (Firefox, Explorer): a title match can
    take their own window off-screen."""
    import psutil
    key = cmd_part.replace("/", "\\").lower(); t0 = time.time()
    while time.time() - t0 < timeout:
        pids = {q.pid for q in psutil.process_iter(["cmdline"])
                if q.info["cmdline"] and key in " ".join(q.info["cmdline"]).replace("/", "\\").lower()}
        hits = []

        def cb(h, _):
            q = wintypes.DWORD(); user32.GetWindowThreadProcessId(h, ctypes.byref(q))
            if q.value in pids and user32.IsWindowVisible(h) and user32.GetWindowTextLengthW(h): hits.append(h)
            return True
        user32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(cb), 0)
        if hits:
            return hits[0]
        time.sleep(0.5)
    raise RuntimeError(f"no window of a process started with {cmd_part!r}")


def find(title_part, timeout=20, cls=None):
    """Top-level window whose title contains title_part. Only for windows nobody else has open (an installer); for
    browsers and Explorer use own_window()."""
    t0 = time.time()
    found = []
    while time.time() - t0 < timeout:
        found.clear()

        def cb(h, _):
            if user32.IsWindowVisible(h):
                n = user32.GetWindowTextLengthW(h)
                b = ctypes.create_unicode_buffer(n + 1); user32.GetWindowTextW(h, b, n + 1)
                c = ctypes.create_unicode_buffer(256); user32.GetClassNameW(h, c, 256)
                if title_part.lower() in b.value.lower() and (cls is None or c.value == cls):
                    found.append(h)
            return True
        user32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(cb), 0)
        if found:
            return found[0]
        time.sleep(0.3)
    return None


def park(h, w=1920, hgt=1080, x=OFF_X, y=OFF_Y):
    """Move a window off-screen without activating it; w=None keeps its own size (fixed-size dialogs)."""
    user32.ShowWindow(h, 4)                             # SW_SHOWNOACTIVATE (restores if maximised)
    if w is None:
        r = wintypes.RECT(); user32.GetWindowRect(h, ctypes.byref(r)); w, hgt = r.right - r.left, r.bottom - r.top
    user32.SetWindowPos(h, 0, x, y, w, hgt, SWP_NOACTIVATE | SWP_NOZORDER)
    time.sleep(0.6)


def grab(h, path, size=None):
    """Capture the window's own pixels (works off-screen and behind other windows)."""
    from PIL import Image
    r = wintypes.RECT(); user32.GetWindowRect(h, ctypes.byref(r))
    w, hh = r.right - r.left, r.bottom - r.top
    hdc = user32.GetWindowDC(h); mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, hh); gdi32.SelectObject(mdc, bmp)
    user32.PrintWindow(h, mdc, 2)                       # PW_RENDERFULLCONTENT
    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long), ("biYPelsPerMeter", ctypes.c_long),
                    ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]
    bi = BIH(); bi.biSize = ctypes.sizeof(BIH); bi.biWidth = w; bi.biHeight = -hh; bi.biPlanes = 1; bi.biBitCount = 32
    buf = ctypes.create_string_buffer(w * hh * 4)
    gdi32.GetDIBits(mdc, bmp, 0, hh, buf, ctypes.byref(bi), 0)
    gdi32.DeleteObject(bmp); gdi32.DeleteDC(mdc); user32.ReleaseDC(h, hdc)
    im = Image.frombuffer("RGBA", (w, hh), buf, "raw", "BGRA", 0, 1).convert("RGB")
    if size and im.size != size:
        canvas = Image.new("RGB", size, (243, 240, 232)); canvas.paste(im, ((size[0] - w) // 2, (size[1] - hh) // 2)); im = canvas
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True); im.save(path)
    return path


def explorer(folder, select=None, w=1920, h=1080):
    """Open a File Explorer window on folder, off-screen, with one item selected (by UI Automation)."""
    name = os.path.basename(folder.rstrip("\\/")) or folder
    subprocess.Popen(["explorer.exe", folder])
    hwnd = find(name, cls="CabinetWClass")
    if hwnd is None:
        raise RuntimeError("no Explorer window for " + folder)
    park(hwnd, w, h)
    if select:
        from pywinauto import Desktop
        win = Desktop(backend="uia").window(handle=hwnd)
        it = win.child_window(title=select, control_type="ListItem")
        it.wait("exists", timeout=10); it.select()
        time.sleep(0.8)
    return hwnd


def close(h):
    user32.PostMessageW(h, 0x0010, 0, 0)               # WM_CLOSE: only the window this module opened
