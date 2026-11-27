"""Screenshots of whole application windows on Windows, in the background.

    from research_helpers import wincap
    wincap.find("Copernicus Browser")          # -> [(hwnd, title), ...] visible top-level windows whose title matches
    wincap.capture("Copernicus Browser", "fig.png")   # the window with its own title bar, tabs and frame

Uses PrintWindow with PW_RENDERFULLCONTENT, which renders a window even when other windows cover it, so the user can
keep working; it does not work on minimised windows. The process is made DPI-aware so pictures have full resolution.
Works for Chrome, Firefox, RStudio, VS Code (Chromium/Electron need PW_RENDERFULLCONTENT) and classic apps.
Lessons (Nov 2026): Qt's QWidget.grab() covers only Qt apps and leaves out native title bars; Playwright screenshots
show only the page. Users asked for the whole window, so tutorials use this for browsers and RStudio.
"""
import ctypes
from ctypes import wintypes

user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:  # noqa: BLE001
    user32.SetProcessDPIAware()


def find(text):
    """Visible top-level windows whose title contains text (case-insensitive)."""
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        try:                                   # an exception here would silently stop the enumeration
            n = user32.GetWindowTextLengthW(h)
            if n and user32.IsWindowVisible(h):
                b = ctypes.create_unicode_buffer(n + 1); user32.GetWindowTextW(h, b, n + 1)
                if text.lower() in b.value.lower():
                    out.append((int(h), b.value))
        except Exception:  # noqa: BLE001
            pass
        return True
    user32.EnumWindows(cb, 0)
    return out


def _rect(h):
    """The visible frame (DWM extended bounds), without the invisible resize border Windows 10/11 adds."""
    r = wintypes.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        user32.GetWindowRect(h, ctypes.byref(r))
    w = wintypes.RECT(); user32.GetWindowRect(h, ctypes.byref(w))
    return r, w


def capture(window, path):
    """Save the whole window (a title substring or an hwnd) as PNG; returns (width, height)."""
    from PIL import Image
    h = window if isinstance(window, int) else find(window)[0][0]
    if user32.IsIconic(h):                              # minimised windows cannot be rendered: restore without
        user32.ShowWindow(h, 4)                         # activating (SW_SHOWNOACTIVATE), so focus stays with the user
        import time; time.sleep(1.0)
    vis, full = _rect(h)
    W, H = full.right - full.left, full.bottom - full.top
    hdc = user32.GetWindowDC(h); mdc = gdi32.CreateCompatibleDC(hdc); bmp = gdi32.CreateCompatibleBitmap(hdc, W, H)
    gdi32.SelectObject(mdc, bmp)
    user32.PrintWindow(h, mdc, 2)                       # PW_RENDERFULLCONTENT
    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                    ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]
    bi = BITMAPINFOHEADER(); bi.biSize = ctypes.sizeof(bi); bi.biWidth = W; bi.biHeight = -H; bi.biPlanes = 1; bi.biBitCount = 32
    buf = ctypes.create_string_buffer(W * H * 4)
    gdi32.GetDIBits(mdc, bmp, 0, H, buf, ctypes.byref(bi), 0)
    gdi32.DeleteObject(bmp); gdi32.DeleteDC(mdc); user32.ReleaseDC(h, hdc)
    im = Image.frombuffer("RGBA", (W, H), buf, "raw", "BGRA", 0, 1).convert("RGB")
    im = im.crop((vis.left - full.left, vis.top - full.top, vis.right - full.left, vis.bottom - full.top))
    im.save(path)
    return im.size


if __name__ == "__main__":              # python -m research_helpers.wincap "<title part>" out.png
    import sys
    hits = find(sys.argv[1])
    if not hits:
        sys.exit(f"no visible window with '{sys.argv[1]}' in its title")
    print(capture(hits[0][0], sys.argv[2]))
