"""Tests of the studio review page (stack/review.py) and figure label spacing (figlabels.py)."""
import csv
import json
import threading
import urllib.request

import pytest

from research_helpers.stack.review import Review, _read
from research_helpers.figlabels import repel

SHEET = ["key", "doi", "study", "year", "title", "country", "metric", "value", "include_focused", "source_of_extraction", "notes"]
QCOLS = SHEET + ["pdf", "pages", "action", "status", "evidence"]


def _csv(path, cols, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


@pytest.fixture
def rv(tmp_path):
    sheet, queue = tmp_path / "sheet.csv", tmp_path / "queue.csv"
    _csv(sheet, SHEET, [{"key": "a", "doi": "10.1/A", "study": "Ali et al.", "country": "Ireland", "include_focused": "?", "notes": "keep"}])
    ev = json.dumps({"country": [{"value": "Ireland", "n": 3, "page": 2, "sentence": "In <Dublin> & Ireland"}]})
    _csv(queue, QCOLS, [
        {"key": "a", "doi": "https://doi.org/10.1/a", "study": "Ali et al.", "country": "Ireland", "metric": "Accuracy", "value": "0.88",
         "include_focused": "?", "source_of_extraction": "auto", "status": "proposed", "evidence": ev, "pdf": str(tmp_path / "a.pdf")},
        {"key": "new", "doi": "", "study": "New thesis", "title": "T", "status": "proposed", "evidence": "{}"}])
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.4 test")
    return Review(queue, sheet, "queue")


def test_page_shows_cards_current_values_and_escapes_evidence(rv):
    html = rv.page()
    assert html.count('class="card') == 2 and "updates existing row" in html and "new row" in html
    assert "&lt;Dublin&gt; &amp; Ireland" in html and "<Dublin>" not in html


def test_accept_updates_only_given_columns_and_backs_up_once(rv, tmp_path):
    assert rv.decide({"i": 0, "decision": "accept", "values": {"metric": "Accuracy", "value": "0.88", "bogus": "x"}}) == "accepted"
    S, cols = _read(rv.sheet)
    assert len(S) == 1 and S[0]["metric"] == "Accuracy" and S[0]["value"] == "0.88"
    assert S[0]["notes"] == "keep" and S[0]["include_focused"] == "?" and "bogus" not in cols
    rv.decide({"i": 0, "decision": "accept", "values": {"value": "0.88"}})
    assert len(list(tmp_path.glob("sheet.bak-*.csv"))) == 1
    assert _read(rv.queue)[0][0]["status"] == "accepted"


def test_accept_new_row_appends(rv):
    rv.decide({"i": 1, "decision": "accept", "values": {"study": "New thesis", "year": "2020"}})
    S, _ = _read(rv.sheet)
    assert len(S) == 2 and S[1]["study"] == "New thesis" and S[1]["year"] == "2020"


def test_reject_leaves_sheet_untouched(rv):
    before = rv.sheet.read_bytes()
    assert rv.decide({"i": 0, "decision": "reject"}) == "rejected"
    assert rv.sheet.read_bytes() == before and _read(rv.queue)[0][0]["status"] == "rejected"


def test_pdf_path(rv):
    assert rv.pdf(0).name == "a.pdf" and rv.pdf(1) is None


def test_served_by_studio(rv, monkeypatch):
    """The studio serves the page, the PDF and decisions under /x/<key>/."""
    import socket
    from research_helpers.stack import studio as st
    monkeypatch.setenv("RH_NO_BROWSER", "1")
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    servers = []
    real = st.ThreadingHTTPServer

    def keep(*a, **k):
        srv = real(*a, **k); servers.append(srv); return srv
    monkeypatch.setattr(st, "ThreadingHTTPServer", keep)
    monkeypatch.setattr(st, "documents", lambda extra=(): {})
    t = threading.Thread(target=st.studio, args=(None, str(port), {"queue": rv}), daemon=True)
    t.start()
    import time
    for _ in range(50):
        if servers:
            break
        time.sleep(0.1)
    base = f"http://127.0.0.1:{port}/x/queue/"
    try:
        for _ in range(50):
            try:
                page = urllib.request.urlopen(base, timeout=2).read().decode()
                break
            except OSError:
                time.sleep(0.1)
        assert "Accept into sheet" in page
        assert urllib.request.urlopen(base + "pdf?i=0").read().startswith(b"%PDF")
        req = urllib.request.Request(base + "decide", data=json.dumps({"i": 0, "decision": "reject"}).encode(), method="POST")
        assert urllib.request.urlopen(req).read() == b"rejected"
    finally:
        for srv in servers:
            srv.shutdown()


def test_repel_separates_labels():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(3, 3), dpi=100)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1)
    ts = [ax.text(0.5, 0.5, f"country {i}", ha="center", va="center") for i in range(8)]
    repel(ax, ts, [(0.5, 0.5)] * 8)
    fig.canvas.draw()
    bb = [t.get_window_extent() for t in ts]
    assert not any(bb[i].overlaps(bb[j]) for i in range(8) for j in range(i + 1, 8))
    plt.close(fig)


def test_repel_y_only_keeps_x():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots()
    ts = [ax.text(0.3, 0.5, "a"), ax.text(0.3, 0.5, "b")]
    repel(ax, ts, axis="y")
    assert all(abs(t.get_position()[0] - 0.3) < 1e-9 for t in ts)
    plt.close(fig)
