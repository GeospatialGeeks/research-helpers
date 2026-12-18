"""One local store for downloaded open data, shared by every project, so nothing is downloaded twice.

    from research_helpers import datastore as ds
    path = ds.fetch("etopo2022_60s", URL)            # returns the stored copy, or an existing copy found anywhere,
                                                     # and downloads only if neither exists
    python -m research_helpers.datastore index       # file index of all project data folders (names, sizes, quick hash)
    python -m research_helpers.datastore dups        # same file held in more than one place
    python -m research_helpers.datastore find NAME   # where a file or dataset already is

Store: ~/dev/data-store (override with the DATA_STORE environment variable), one folder per dataset key, not under
git. Every fetch is recorded in data-store/catalogue.csv (key, file, url, size, quick hash, date, projects).
The file index covers <project>/data, /inputs and /raw under ~/dev and any extra roots in DATA_STORE_ROOTS
(separated by ';'). Only names and sizes are read, plus the first and last MiB of a file for the quick hash.
Nothing is ever deleted or overwritten: duplicates are reported, not removed.
"""
import csv
import hashlib
import os
import sys
import urllib.request
from datetime import date
from pathlib import Path

DEV = Path.home() / "dev"
STORE = Path(os.environ.get("DATA_STORE", DEV / "data-store"))
CAT = STORE / "catalogue.csv"
INDEX = STORE / "file_index.csv"
ROOTS = ("data", "inputs", "raw")
SKIP = {".git", "__pycache__", "node_modules", ".venv", "site", "_site", ".ipynb_checkpoints"}
CAT_COLS = ["key", "file", "url", "bytes", "quickhash", "fetched", "projects", "note"]


def quickhash(p, block=1 << 20):
    """SHA-1 of size + first and last MiB: fast, and enough to spot the same download held twice."""
    p = Path(p); n = p.stat().st_size; h = hashlib.sha1(str(n).encode())
    with open(p, "rb") as f:
        h.update(f.read(block))
        if n > 2 * block: f.seek(-block, 2); h.update(f.read(block))
    return h.hexdigest()[:16]


def _rows(path):
    return list(csv.DictReader(open(path, encoding="utf-8"))) if Path(path).exists() else []


def _write(path, rows, cols):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(rows)


def record(key, file, url="", project="", note=""):
    """Add or update a catalogue row for a file in the store (or an existing copy elsewhere)."""
    rows = _rows(CAT); p = Path(file); qh = quickhash(p)
    for r in rows:
        if r["key"] == key and r["file"] == str(p):
            pr = set(filter(None, r["projects"].split(";"))) | ({project} if project else set())
            r["projects"] = ";".join(sorted(pr)); _write(CAT, rows, CAT_COLS); return r
    r = dict(key=key, file=str(p), url=url, bytes=p.stat().st_size, quickhash=qh, fetched=date.today().isoformat(),
             projects=project, note=note)
    rows.append(r); _write(CAT, rows, CAT_COLS); return r


def find(name):
    """Paths already on disk whose file name matches `name` (case-insensitive), from the store and the file index."""
    name = name.lower(); hits = [Path(r["file"]) for r in _rows(CAT) if Path(r["file"]).name.lower() == name or r["key"].lower() == name]
    hits += [Path(r["path"]) for r in _rows(INDEX) if r["name"].lower() == name]
    return [h for h in dict.fromkeys(hits) if h.exists()]


def fetch(key, url, filename=None, project="", note="", timeout=900):
    """Path to dataset `key`: the stored copy, else an existing copy anywhere (recorded, not copied), else download."""
    filename = filename or url.rstrip("/").split("/")[-1].split("?")[0]
    out = STORE / key / filename
    if out.exists() and out.stat().st_size > 0:
        record(key, out, url, project, note); return out
    for h in find(filename):
        print(f"reusing {h}"); record(key, h, url, project, note or "existing copy, not moved"); return h
    out.parent.mkdir(parents=True, exist_ok=True); tmp = out.with_suffix(out.suffix + ".part")
    print(f"downloading {key}: {url}", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "research-helpers-datastore/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp, "wb") as f:
        while (b := r.read(1 << 20)): f.write(b)
    tmp.replace(out); record(key, out, url, project, note); return out


def adopt(key, path, url="", project="", note=""):
    """Move a file a project already downloaded into the store (same drive: a rename) and record it."""
    src = Path(path); dst = STORE / key / src.name; dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if quickhash(dst) != quickhash(src): raise FileExistsError(f"{dst} exists and differs from {src}")
    else:
        src.replace(dst)
    return record(key, dst, url, project, note)


def index(extra=()):
    """Write data-store/file_index.csv: every file under project data folders, the store and extra roots."""
    roots = [STORE] + [p / r for p in DEV.iterdir() if p.is_dir() and p != STORE for r in ROOTS if (p / r).is_dir()]
    roots += [Path(x) for x in list(extra) + os.environ.get("DATA_STORE_ROOTS", "").split(";") if x]
    rows = []
    for root in roots:
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if d not in SKIP]
            for n in fn:
                p = Path(dp) / n
                try: s = p.stat().st_size
                except OSError: continue
                if s < 1 << 20 or n.endswith(".part"): continue          # small files are not worth deduplicating
                project = p.relative_to(DEV).parts[0] if DEV in p.parents else str(root)
                rows.append(dict(project=project, name=n, path=str(p), bytes=s, quickhash=""))
    sizes = {}
    for r in rows: sizes.setdefault(r["bytes"], []).append(r)
    for same in sizes.values():                                            # hash only files that share a size
        if len(same) > 1:
            for r in same:
                try: r["quickhash"] = quickhash(r["path"])
                except OSError: pass
    _write(INDEX, rows, ["project", "name", "path", "bytes", "quickhash"])
    return rows


def dups():
    """Groups of identical files (same size and quick hash) held in more than one place."""
    g = {}
    for r in _rows(INDEX):
        if r["quickhash"]: g.setdefault((r["bytes"], r["quickhash"]), []).append(r)
    return [v for v in g.values() if len(v) > 1]


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "index"
    if cmd == "index": print(len(index(sys.argv[2:])), "files indexed ->", INDEX)
    elif cmd == "dups":
        d = dups(); waste = sum(int(v[0]["bytes"]) * (len(v) - 1) for v in d)
        for v in sorted(d, key=lambda v: -int(v[0]["bytes"]) * len(v)):
            print(f'{int(v[0]["bytes"]) / 1e6:9.1f} MB x{len(v)}  ' + "  |  ".join(r["path"] for r in v))
        print(f"{len(d)} groups, {waste / 1e9:.2f} GB held more than once")
    elif cmd == "find": print("\n".join(map(str, find(sys.argv[2]))) or "not found")
