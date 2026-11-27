"""Browser steps for tutorials: a separate, empty Chrome profile driven by Playwright, captured as whole windows.

    from research_helpers.browser_tutor import Browser
    with Browser(r"C:/.../scratch/chrome_tutorial") as b:
        b.go("https://browser.dataspace.copernicus.eu")
        b.mark("text=Login")                       # numbered red rings drawn on the next shot
        b.shot("figs/cop_home.png")              # the whole Chrome window (title bar, tabs, address bar)

Rules this module keeps (Nov 2026):
- Never the user's own browser profile: a throw-away user-data-dir, so no account is logged out or read.
- Registration forms are filled with placeholders (reader@example.org) and never submitted (`fill` refuses
  anything that looks like a real address or password unless placeholder=True is explicitly overridden).
- Pictures are whole windows (research_helpers.wincap), the house style of the guides.
"""
import time
from pathlib import Path

from . import wincap

PLACEHOLDER = {"email": "reader@example.org", "first": "Reader", "last": "Example", "password": "Example-Passw0rd!",
               "org": "Example University", "country": "Pakistan"}


class Browser:
    def __init__(self, profile_dir, width=1600, height=1000):
        self.profile, self.size, self._marks = str(profile_dir), (width, height), []

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        Path(self.profile).mkdir(parents=True, exist_ok=True)
        self.pw = sync_playwright().start()
        self.ctx = self.pw.chromium.launch_persistent_context(
            self.profile, channel="chrome", headless=False, no_viewport=True, accept_downloads=True,
            ignore_default_args=["--no-sandbox", "--enable-automation"],   # no warning bars in the pictures
            args=[f"--window-size={self.size[0]},{self.size[1]}", "--window-position=40,20", "--no-first-run",
                  "--no-default-browser-check", "--disable-features=Translate"])
        self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
        return self

    def __exit__(self, *a):
        self.ctx.close(); self.pw.stop()

    def go(self, url, wait=4.0):
        self.page.goto(url, wait_until="domcontentloaded", timeout=90000); time.sleep(wait)

    def dismiss(self):
        """Close guided tours, cookie banners and welcome pop-ups so they do not cover the steps being taught."""
        for _ in range(4):
            hit = False
            for t in ("Skip", "Skip tour", "Close", "Got it", "I decline", "Decline", "Reject all", "Accept all", "Accept", "OK", "No thanks"):
                loc = self.page.get_by_role("button", name=t, exact=True)
                try:
                    if loc.count() and loc.first.is_visible():
                        loc.first.click(timeout=2000); hit = True; time.sleep(0.8)
                except Exception:  # noqa: BLE001
                    pass
            if not hit:
                self.page.keyboard.press("Escape"); break

    def press(self, text, exact=True):
        """Click the last visible control showing this text (buttons, links, input buttons, styled divs). Older
        portals (EarthExplorer) use controls Playwright's roles do not see; returns the text clicked or None."""
        js = """([t, exact]) => { const ok = e => { const v = (e.value || e.textContent || '').trim();
              return e.offsetParent !== null && (exact ? v === t : v.startsWith(t)) && v.length < 40 };
            const els = [...document.querySelectorAll('button, input[type=button], input[type=submit], a, [role=button], div, span')].filter(ok);
            if (!els.length) return null; const e = els[els.length - 1]; e.click(); return (e.value || e.textContent).trim() }"""
        r = self.page.evaluate(js, [text, exact]); time.sleep(1.0); return r

    def mark(self, *selectors):
        """Controls to ring on the next shot (Playwright selectors such as 'text=Login' or '#email')."""
        self._marks += list(selectors)

    def fill(self, selector, value):
        if value not in PLACEHOLDER.values():
            raise ValueError("tutorial forms take placeholder values only")
        self.page.fill(selector, value)

    def _title(self):
        return self.page.title() or "Chrome"

    def shot(self, path, settle=1.0):
        """Whole Chrome window, with numbered rings on the marked controls."""
        from PIL import ImageDraw, ImageFont
        time.sleep(settle)
        boxes = []
        for s in self._marks:
            try:
                bb = self.page.locator(s).first.bounding_box(timeout=3000)
            except Exception:  # noqa: BLE001
                bb = None
            boxes.append(bb)
        self._marks = []
        h = next((hw for hw, t in wincap.find(self._title()) if "Chrome" in t), None) or wincap.find("Google Chrome")[0][0]
        wincap.capture(h, path)
        if any(boxes):
            from PIL import Image
            im = Image.open(path); d = ImageDraw.Draw(im)
            # page coordinates -> window picture: offset of the page inside the window, scaled by the DPI factor
            dpr = self.page.evaluate("window.devicePixelRatio")
            ox = self.page.evaluate("(window.outerWidth - window.innerWidth) / 2") * dpr
            oy = im.height - self.page.evaluate("window.innerHeight") * dpr - ox
            try:
                f = ImageFont.truetype("arialbd.ttf", int(15 * dpr))
            except OSError:
                f = ImageFont.load_default()
            for n, bb in enumerate(boxes, 1):
                if not bb:
                    continue
                x0, y0 = ox + bb["x"] * dpr - 5, oy + bb["y"] * dpr - 4
                x1, y1 = x0 + bb["width"] * dpr + 10, y0 + bb["height"] * dpr + 8
                d.rounded_rectangle((x0, y0, x1, y1), radius=8, outline="#e8202a", width=int(3 * dpr))
                r = 12 * dpr; cx, cy = x1 - 4, y0 - 2
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#e8202a")
                d.text((cx, cy), str(n), fill="white", font=f, anchor="mm")
            im.save(path)
        return path
