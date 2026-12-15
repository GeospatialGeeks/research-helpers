"""Review page of the studio: accept, edit or reject proposed rows of an extraction sheet, one study at a time.

A queue is a CSV of proposed rows (same columns as the sheet, plus pdf, action, status and evidence; evidence is
JSON {column: [{value, n, page, sentence}]}). The page shows, for each study, the sheet's current value, the
proposed value (editable) and the sentence and page it was read from, with the PDF beside it.
Accept writes the row into the sheet (matched by doi, else by key; appended if new) after one timestamped backup
of the sheet per session; Reject only marks the queue. The sheet is never changed by anything else here.

Run: python -m research_helpers.stack review <queue.csv> <sheet.csv> [port]
"""
import csv
import json
import shutil
import time
from html import escape
from pathlib import Path

EXTRA = ("pdf", "pages", "action", "status", "evidence")
SHOWN = ("include_focused", "study", "year", "title", "country", "area", "data", "target", "target_type", "model_family", "validation",
         "validation_detail", "metric", "value", "metric_note", "code_data_open", "notes")


def _read(path):
    """Rows and column names of a CSV (UTF-8, optional BOM)."""
    with open(path, encoding="utf-8-sig", newline="") as fh:
        r = csv.DictReader(fh)
        return list(r), list(r.fieldnames or [])


def _write(path, rows, cols):
    """Write rows as UTF-8 CSV with BOM (opens cleanly in Excel)."""
    tmp = Path(str(path) + ".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def _doi(s):
    """DOI in lower case without resolver prefix."""
    return (s or "").lower().replace("https://doi.org/", "").strip()


class Review:
    """One queue and the sheet it feeds."""

    def __init__(self, queue, sheet, key):
        self.queue, self.sheet, self.key = Path(queue), Path(sheet), key
        self.backed_up = False

    def _find(self, rows, q):
        """Index of the sheet row matching a queue row, or None."""
        d, k = _doi(q.get("doi")), q.get("key")
        for i, r in enumerate(rows):
            if (d and _doi(r.get("doi")) == d) or (not d and k and r.get("key") == k):
                return i
        return None

    def page(self):
        """The review page."""
        Q, _ = _read(self.queue)
        S, _ = _read(self.sheet)
        cards, todo = [], 0
        for i, q in enumerate(Q):
            st = q.get("status") or "proposed"
            todo += st == "proposed"
            j = self._find(S, q)
            cur = S[j] if j is not None else {}
            ev = json.loads(q.get("evidence") or "{}")
            trs = []
            for c in SHOWN:
                hits = ev.get(c, [])
                e = "".join(f'<div class="ev"><b>p.{escape(str(h["page"]))}</b> ({h["n"]}×) {escape(h["sentence"])}</div>' for h in hits)
                if c == "value" and "metric" in ev:
                    e = ""
                trs.append(f'<tr><th>{c}</th><td class="cur">{escape(cur.get(c, "") or "")}</td>'
                           f'<td><input name="{c}" value="{escape(q.get(c, "") or "")}"></td><td>{e}</td></tr>')
            pdf = f'<a href="pdf?i={i}" target="pdf">open PDF ({escape(q.get("pages") or "?")} pp)</a>' if q.get("pdf") else "no PDF"
            cards.append(f'<section class="card {st}" id="r{i}" data-i="{i}"><h2>{escape(q.get("study") or "")} {escape((q.get("year") or "")[:4])}'
                         f' <span class="st">{st}</span> <span class="act">{"new row" if j is None else "updates existing row"}</span></h2>'
                         f'<p class="t">{escape(q.get("title") or "")} · {pdf}</p>'
                         f'<table><tr><th></th><th>now in sheet</th><th>proposed (edit before accepting)</th><th>read from</th></tr>{"".join(trs)}</table>'
                         f'<button class="ok">Accept into sheet</button> <button class="no">Reject</button></section>')
        return PAGE.replace("%TITLE%", escape(self.queue.name)).replace("%SHEET%", escape(str(self.sheet))) \
                   .replace("%N%", str(len(Q))).replace("%TODO%", str(todo)).replace("%CARDS%", "".join(cards))

    def pdf(self, i):
        """Path of the PDF of queue row i, if it exists."""
        Q, _ = _read(self.queue)
        p = Path(Q[int(i)].get("pdf") or "")
        return p if p.is_file() else None

    def decide(self, data):
        """Apply a decision: {"i": row, "decision": "accept"|"reject", "values": {column: value}}."""
        Q, qcols = _read(self.queue)
        i = int(data["i"])
        q = Q[i]
        if data["decision"] == "accept":
            S, scols = _read(self.sheet)
            if not self.backed_up:
                shutil.copy2(self.sheet, self.sheet.with_name(f"{self.sheet.stem}.bak-{time.strftime('%Y%m%d-%H%M%S')}{self.sheet.suffix}"))
                self.backed_up = True
            vals = {c: v for c, v in data.get("values", {}).items() if c in scols}
            j = self._find(S, q)
            if j is None:
                S.append({**{c: q.get(c, "") for c in scols if c not in EXTRA}, **vals})
            else:
                S[j].update(vals)
                if q.get("source_of_extraction"):
                    S[j]["source_of_extraction"] = q["source_of_extraction"]
            _write(self.sheet, S, scols)
            q.update(vals)
        q["status"] = "accepted" if data["decision"] == "accept" else "rejected"
        _write(self.queue, Q, qcols)
        return q["status"]


def review(queue, sheet, port="8771"):
    """Open the review page of one queue (its own server, so the documents hub on 8770 can keep running)."""
    from .studio import studio
    studio(None, port, {Path(queue).stem: Review(queue, sheet, Path(queue).stem)})


PAGE = """<!doctype html><meta charset=utf-8><title>Review %TITLE%</title><style>
body{font:14px/1.45 system-ui;margin:0;background:#fbfaf7;color:#1d1d1f}header{position:sticky;top:0;background:#fff;border-bottom:1px solid #ddd;padding:8px 16px;z-index:2}
main{display:grid;grid-template-columns:minmax(0,1fr) 42%;gap:0}#list{padding:12px 16px}iframe{position:sticky;top:44px;width:100%;height:calc(100vh - 44px);border:0;border-left:1px solid #ddd}
.card{background:#fff;border:1px solid #ddd;border-radius:8px;padding:10px 14px;margin:0 0 14px}.card.accepted{border-left:6px solid #2a8a4a;opacity:.6}.card.rejected{border-left:6px solid #b33;opacity:.45}
h2{font-size:15px;margin:0 0 4px}.st,.act{font-size:11px;font-weight:400;background:#eee;border-radius:4px;padding:1px 6px}.t{margin:0 0 6px;color:#555}
table{border-collapse:collapse;width:100%}th,td{border-top:1px solid #eee;padding:3px 6px;vertical-align:top;text-align:left}th{width:110px;font-weight:600;color:#555}
td.cur{width:18%;color:#666}input{width:100%;box-sizing:border-box;font:inherit;padding:2px 4px}.ev{font-size:12px;color:#444;max-height:4.5em;overflow:auto}
button{font:inherit;padding:4px 12px;margin-top:8px}.ok{background:#2a8a4a;color:#fff;border:0;border-radius:4px}.no{background:#fff;border:1px solid #b33;color:#b33;border-radius:4px}
label{margin-left:16px}@media(prefers-color-scheme:dark){body{background:#18181a;color:#e8e6e1}header,.card{background:#222;border-color:#444}.t,.cur,th,.ev{color:#bbb}input{background:#111;color:#eee}}
</style><header><b>%TITLE%</b> → <code>%SHEET%</code> · %N% studies, <span id="todo">%TODO%</span> to decide
<label><input type="checkbox" id="hide" style="width:auto"> hide decided</label></header>
<main><div id="list">%CARDS%</div><iframe name="pdf" title="PDF"></iframe></main><script>
const left=()=>document.getElementById('todo');
document.getElementById('hide').onchange=e=>document.querySelectorAll('.accepted,.rejected').forEach(c=>c.style.display=e.target.checked?'none':'');
document.querySelectorAll('.card').forEach(c=>{
 const go=async d=>{const values={};c.querySelectorAll('input[name]').forEach(x=>values[x.name]=x.value);
  const r=await fetch('decide',{method:'POST',body:JSON.stringify({i:c.dataset.i,decision:d,values})});
  if(!r.ok){alert(await r.text());return}const s=await r.text();
  if(c.classList.contains('proposed')||!c.classList.contains('accepted')&&!c.classList.contains('rejected'))left().textContent=+left().textContent-1;
  c.className='card '+s;c.querySelector('.st').textContent=s;
  if(document.getElementById('hide').checked)c.style.display='none';
  const n=c.nextElementSibling;if(n){n.scrollIntoView({behavior:'smooth'});const a=n.querySelector('a[target=pdf]');if(a)a.click()}};
 c.querySelector('.ok').onclick=()=>go('accept');c.querySelector('.no').onclick=()=>go('reject');
 c.querySelector('a[target=pdf]')?.addEventListener('click',()=>{});});
</script>"""
