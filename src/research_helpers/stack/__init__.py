"""One way to build documents and sites from LaTeX, on top of latexmk, Pandoc and Zensical.

A project holds a document.toml. Everything else is shared:

    python -m research_helpers.stack layouts
    python -m research_helpers.stack pdf  <project> [layout ...]     PDFs, one per layout
    python -m research_helpers.stack web  <project>                  chapters, one long page, embedded PDF, through Zensical
    python -m research_helpers.stack check <project>                 names, and things a build depends on
    python -m research_helpers.stack snapshot <project>              pictures of each output, kept with dates

Example document.toml:

    name = "sar_reading_manual"
    title = "Reading radar images"
    subtitle = "A working manual"
    author = "Ahmad Ammar"
    layouts = ["manual"]
    source = "tex"
    chapters = ["ch_science", "ch_basics"]
    figures = "figures"
    [web]
    site_name = "Reading radar images"
    pdf_name = "Reading_radar_images_Ahmad_Ammar.pdf"
"""
import datetime
import json
import functools
import http.server
import os
import re
import shutil
import subprocess
import sys
import threading
import tomllib
from pathlib import Path

HERE = Path(__file__).parent
LATEX = HERE / "latex"
TEMPLATES = Path(os.environ.get("RH_TEMPLATES", Path.home() / "research-templates"))

SNIPPET = "\\newcommand{\\snippetcaption}[1]{\\textbf{From the code:} \\texttt{#1}}\n\\providecommand{\\nbprompt}[1]{\\par #1\\par}"
PANDOC_SITE = ("markdown-smart-raw_tex-raw_attribute+tex_math_dollars-fenced_divs-bracketed_spans-native_divs-native_spans"
               "+pipe_tables-grid_tables-simple_tables-multiline_tables-fenced_code_attributes")
PACKAGES = r"\usepackage[T1]{fontenc}" + "\n" + r"\usepackage{lmodern,xurl}" + "\n"
BOOK = PACKAGES + "\\usepackage[margin=24mm]{geometry}\n\\usepackage{rhcommon}\n\\usepackage[authoryear,round]{natbib}\n"
PAPER = PACKAGES + "\\usepackage{amsmath,amssymb,booktabs,graphicx,float,listings,tabularx}\n\\usepackage[hidelinks]{hyperref}\n\\providecommand{\\snippetcaption}[1]{\\texttt{#1}}\n"
ARTICLE_TOKENS = "\\usepackage[margin=25mm]{geometry}\n\\usepackage{rhcommon}\n\\usepackage[authoryear,round]{natbib}\n"


def _authors_elsevier(d):
    """Elsevier author and affiliation commands."""
    out, seen = [], {}
    for a in d.get("authors", [dict(name=d.get("author", ""))]):
        k = a.get("affiliation", "")
        seen.setdefault(k, f"a{len(seen) + 1}")
        out.append(f"\\author[{seen[k]}]{{{a['name']}{chr(92) + 'corref{cor}' if a.get('corresponding') else ''}}}" + (f"\n\\ead{{{a['email']}}}" if a.get("email") else ""))
    out.append("\\cortext[cor]{Corresponding author.}")
    out += [f"\\affiliation[{v}]{{organization={{{k}}}}}" for k, v in seen.items() if k]
    return "\n".join(out)


def _authors_ieee(d):
    """IEEE author block."""
    return "\\author{" + "\\and ".join(f"\\IEEEauthorblockN{{{a['name']}}}\\IEEEauthorblockA{{{a.get('affiliation', '')}}}" for a in d.get("authors", [dict(name=d.get("author", ""))])) + "}"


def _elsevier(options, d):
    """Front matter of an Elsevier article."""
    keys = " \\sep ".join(d.get("keywords", []))
    return f"""\\documentclass[{options}]{{elsarticle}}
{PAPER}{d['_extra']}\\journal{{{d.get('journal', 'Journal')}}}
\\begin{{document}}
\\begin{{frontmatter}}
\\title{{{d['title']}}}
{_authors_elsevier(d)}
\\begin{{abstract}}
\\input{{{d.get('abstract', 'abstract')}}}
\\end{{abstract}}
\\begin{{keyword}}
{keys}
\\end{{keyword}}
\\end{{frontmatter}}
{d['_body']}
{d['_bib']('elsarticle-harv')}
\\end{{document}}
"""


def _ieee(d):
    """Front matter of an IEEE article."""
    keys = ", ".join(d.get("keywords", []))
    return f"""\\documentclass[conference]{{IEEEtran}}
{PAPER}\\usepackage[numbers,sort&compress]{{natbib}}
{d['_extra']}\\begin{{document}}
\\title{{{d['title']}}}
{_authors_ieee(d)}
\\maketitle
\\begin{{abstract}}
\\input{{{d.get('abstract', 'abstract')}}}
\\end{{abstract}}
\\begin{{IEEEkeywords}}
{keys}
\\end{{IEEEkeywords}}
{d['_body']}
{d['_bib']('IEEEtranN')}
\\end{{document}}
"""


PRINT = r"""
\usepackage{etoolbox}\geometry{margin=13mm,top=12mm,bottom=14mm,footskip=6mm}
\makeatletter
\patchcmd{\chapter}{\if@openright\cleardoublepage\else\clearpage\fi}{\par\addvspace{1.2em}}{}{}
\renewcommand\part[1]{\par\addvspace{1.6em}\refstepcounter{part}\addcontentsline{toc}{part}{\thepart\hspace{1em}#1}%
  {\noindent\large\bfseries\MakeUppercase{Part \thepart: #1}\par}\nobreak\vspace{0.4em}\hrule\nobreak\vspace{0.6em}}
\def\@makechapterhead#1{{\noindent\Large\bfseries\ifnum\c@secnumdepth>\m@ne\thechapter\hspace{0.6em}\fi#1\par\nobreak\vspace{0.5em}}}
\def\@makeschapterhead#1{{\noindent\Large\bfseries#1\par\nobreak\vspace{0.5em}}}
\renewcommand*\l@section{\@dottedtocline{1}{1.5em}{2.8em}}
\makeatother
\AtBeginDocument{\selectcolormodel{gray}\hypersetup{allcolors=black}}
\setlength{\parskip}{0.25em}\setlength{\textfloatsep}{6pt}\setlength{\intextsep}{6pt}\setlength{\floatsep}{6pt}
\setlength{\abovecaptionskip}{3pt}\setlength{\belowcaptionskip}{0pt}
\usepackage{enumitem}\setlist{topsep=2pt,itemsep=1pt,parsep=0pt}
\usepackage{titlesec}\titlespacing*{\section}{0pt}{0.9em}{0.35em}\titlespacing*{\subsection}{0pt}{0.7em}{0.25em}\titlespacing*{\paragraph}{0pt}{0.5em}{0.6em}
"""


def _book(style, klass="report", compact=False):
    """Front matter maker for a book-like layout."""
    def make(d):
        """Title, contents and front matter of a book-like document."""
        toc = "\\tableofcontents\n" if d.get("contents", True) else ""
        date = d.get("date", datetime.date.today().strftime("%d %B %Y").lstrip("0"))
        return f"""\\documentclass[{'10pt' if compact else '11pt'},a4paper]{{{klass}}}
{BOOK}{d['_extra']}{PRINT if compact else ''}\\graphicspath{{{d['_graphics']}}}
\\begin{{document}}
\\rhtitle{style}{{{d['title']}}}{{{d.get('subtitle', '')}}}{{{d.get('author', '')}}}{{{date}}}
{toc}{d['_body']}
{d['_bib']('plainnat')}
\\end{{document}}
"""
    return make


BOOK_LAYOUTS = ("manual", "print", "pamphlet", "report")


def _derive(d):
    """Read title, abstract, body, bibliography and macros from the manuscript's own main file, without changing it."""
    from .. import tex_web as T
    root = d["_src"]
    s = T.read(root / d["derive"])
    pre, _, rest = s.partition("\\begin{document}")
    d.setdefault("title", re.sub(r"\s+", " ", T.command_arg(rest, "title")[2] if T.command_arg(rest, "title") else (T.command_arg(pre, "title") or (0, 0, d["name"]))[2]))
    ab = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", rest, re.S)
    gen = d["_root"] / "build/derived"
    gen.mkdir(parents=True, exist_ok=True)
    (gen / "abstract_derived.tex").write_text(ab[1] if ab else "", encoding="utf8")
    start = rest.find("\\end{frontmatter}")
    start = start + len("\\end{frontmatter}") if start >= 0 else (ab.end() if ab else (rest.find("\\maketitle") + len("\\maketitle")))
    ends = [i for i in (rest.find("\\bibliographystyle"), rest.find("\\end{document}")) if i >= 0]
    body = re.sub(r"\\begin\{IEEEkeywords\}.*?\\end\{IEEEkeywords\}", "", rest[start:min(ends)], flags=re.S)
    (gen / "body_derived.tex").write_text(body, encoding="utf8")
    d["abstract"], d["body"] = "abstract_derived", "body_derived"
    bib = re.search(r"\\bibliography\{([^}]+)\}", rest)
    if bib and not d.get("bibliography"):
        d["bibliography"] = bib[1].split(",")[0].strip() + ".bib"
    if "authors" not in d:
        names = re.findall(r"\\author(?:\[[^\]]*\])?\{([^{}]+)", rest + pre)
        d["authors"] = [dict(name=re.sub(r"\\[a-zA-Z]+", "", n).strip()) for n in names] or [dict(name="Author")]
    keep = [pre[a:b] for a, b in T.def_spans(pre)]
    skip = {"natbib", "hyperref", "geometry", "fontspec", "fontenc", "inputenc", "lmodern", "mathptmx", "times", "babel", "titlesec", "fancyhdr", "authblk", "cite", "newtxtext", "newtxmath"}
    for m in re.finditer(r"\\usepackage(\[[^\]]*\])?\{([^}]+)\}", pre):
        wanted = [x.strip() for x in m[2].split(",") if x.strip() not in skip]
        if wanted:
            keep.append(f"\\usepackage{m[1] or ''}{{{','.join(wanted)}}}")
    keep += [x for x in pre.splitlines() if re.match(r"\s*\\(DeclareMathOperator|newcolumntype|input|graphicspath)\b", x) and not any(Path(v).name in x for v in d.get("defines", []))]
    d["_derived_preamble"] = keep
    d["_gen"] = gen


LAYOUTS = {
    "elsevier": (lambda d: _elsevier("preprint,12pt,authoryear", d), "Journal review copy, single column", ["elsarticle"]),
    "elsevier-print": (lambda d: _elsevier("final,5p,times,twocolumn,authoryear", d), "Two columns, as it would look in print", ["elsarticle"]),
    "ieee": (_ieee, "IEEE conference, two columns, numbered citations", ["ieeetran"]),
    "manual": (_book("manual"), "Guide, tutorial or documentation", []),
    "print": (_book("manual", compact=True), "The same guide set compact for printing in black and white: small margins, no page breaks between chapters", []),
    "pamphlet": (_book("pamphlet"), "Long essay with a centred title page; chapters become its web pages", []),
    "report": (_book("plain", "article"), "Working record, with a compact title", []),
    "own": (None, "The project's own main file, for a required template such as a thesis class", []),
}


def load(project):
    """A document project's settings (document.toml) with defaults."""
    project = Path(project).resolve()
    d = tomllib.loads((project / "document.toml").read_text(encoding="utf8"))
    d["_root"] = project
    d["_src"] = project / d.get("source", "paper")
    return d


def font_commands():
    """Fonts for xelatex books. The open-licence files shipped in stack/fonts (Caladea, metric-compatible with
    Cambria; Inconsolata) are loaded by path, so a PDF comes out the same on Windows, macOS and a clean Linux
    machine such as GitHub Actions. tokens.toml [type] may name other installed fonts instead."""
    ty = tokens()["type"]
    fonts = (HERE / "fonts").as_posix() + "/"
    main, mono = ty.get("font_main", "Caladea"), ty.get("font_mono", "Inconsolata")
    m = (f"\\setmainfont{{Caladea}}[Path={fonts},Extension=.ttf,UprightFont=*-Regular,BoldFont=*-Bold,"
         f"ItalicFont=*-Italic,BoldItalicFont=*-BoldItalic]" if main == "Caladea" else f"\\setmainfont{{{main}}}")
    t = (f"\\setmonofont{{Inconsolata.ttf}}[Path={fonts},Scale=MatchLowercase]" if mono == "Inconsolata"
         else f"\\setmonofont{{{mono}}}")
    from .. import fonts                   # Urdu Nastaliq for \urdu{} (rhurdu.sty), the same font as slides and maps
    return m + t + fonts.latex_urdu()


def tokens():
    """The shared design tokens (tokens.toml)."""
    return tomllib.loads((HERE / "tokens.toml").read_text(encoding="utf8"))


def write_tokens(folder):
    """Write the design tokens (colours, spacing, code size) as LaTeX definitions to rhtokens.tex in a folder."""
    t = tokens()
    c, s, ty = t["colour"], t["spacing"], t["type"]
    lines = [f"\\definecolor{{rh{k.replace('_', '')}}}{{HTML}}{{{v}}}" for k, v in c.items()]
    lines += [f"\\newcommand{{\\rh{k.replace('_', '')}}}{{{v}}}" for k, v in s.items()]
    lines.append(f"\\newcommand{{\\rhcodesize}}{{\\{ty['code_size_pdf']}}}")
    (Path(folder) / "rhtokens.tex").write_text("\n".join(lines) + "\n", encoding="utf8")


def _template_files(names, dest):
    """Copy the named template files into dest."""
    for name in names:
        latest = sorted((TEMPLATES / name / "files").glob("*")) if (TEMPLATES / name / "files").exists() else []
        roots = latest or [TEMPLATES / name]
        for f in Path(roots[-1]).rglob("*"):
            if f.suffix in (".cls", ".bst", ".sty") and f.is_file():
                shutil.copy2(f, dest / f.name)


def pdf(project, *wanted):
    """Write a thin wrapper for each layout and compile it. The project's own files are only read."""
    d = load(project)
    from .notebooks import build as run_notebooks
    run_notebooks(d)
    results = {}
    if d.get("derive"):
        _derive(d)
    for name in wanted or d.get("layouts", ["manual"]):
        make, _, templates = LAYOUTS[name]
        out = d["_root"] / "build" / name
        out.mkdir(parents=True, exist_ok=True)
        if name == "own":
            results[name] = _own(d, out)
            print(name, results[name], flush=True)
            continue
        write_tokens(out)
        for sty in LATEX.glob("*.sty"):          # rhcommon, rhtutorial, rhurdu: shared by every layout
            shutil.copy2(sty, out)
        _template_files(templates, out)
        fig = (d["_root"] / d.get("figures", "figures")).as_posix()
        d["_graphics"] = "{" + fig + "/}"
        extra = [f"\\graphicspath{{{d['_graphics']}}}"]
        src = d["_src"]
        extra += [f"\\input{{{v}}}" for v in d.get("defines", [])]
        extra += d.get("_derived_preamble", [])
        if name in BOOK_LAYOUTS:
            extra.append(f"\\lstset{{inputpath={{{src.as_posix()}}}}}")
        engine = d.get("engine", "xelatex" if name in BOOK_LAYOUTS else "pdflatex")
        if engine == "xelatex":                  # Urdu (fonts.py) for every XeLaTeX layout, not only books
            extra.insert(0, font_commands())
        # one chapter file serves every layout: where the class has no \chapter (article), it becomes \section
        extra.insert(0, r"\makeatletter\@ifundefined{chapter}{\let\chapter\section}{}\makeatother")
        d["_extra"] = "\n".join(extra) + "\n"
        parts = d.get("chapters") if name in ("manual", "print") and d.get("chapters") else [d["body"]] if d.get("body") else d.get("chapters", ["body"])
        d["_body"] = "\n".join(f"\\input{{{c}}}" for c in parts)
        bibfile = d.get("bibliography")
        if bibfile:
            shutil.copy2(src / bibfile, out / Path(bibfile).name)
            d["_bib"] = lambda style, b=bibfile: f"\\bibliographystyle{{{style}}}\n\\bibliography{{{Path(b).stem}}}"
        else:
            d["_bib"] = lambda style: ""
        text = make(d)
        if engine == "xelatex":
            text = text.replace("\\usepackage[T1]{fontenc}\n\\usepackage{lmodern,xurl}", "\\usepackage{fontspec,xurl}")
        (out / "main.tex").write_text(text, encoding="utf8")
        env = dict(os.environ, TEXINPUTS=os.pathsep.join([str(out), str(src), str(d.get("_gen", src)), *[str((src / x).resolve()) for x in d.get("shared", [])], ""]))
        # LaTeX runs from the source folder, so a manuscript's relative paths to figures keep working
        rel = os.path.relpath(out, src).replace(os.sep, "/")
        tex = lambda: subprocess.run([engine, "-interaction=nonstopmode", f"-output-directory={rel}", f"{rel}/main.tex"], cwd=src, capture_output=True, env=env)
        for _ in range(2):
            tex()
        if bibfile:
            subprocess.run(["bibtex", "main"], cwd=out, capture_output=True, env=env)
            tex()
        tex()
        log = (out / "main.log").read_text(encoding="latin1", errors="replace")
        errors = sorted(set(re.findall(r"^! .*", log, re.M)))[:6]
        final = d["_root"] / "build" / f"{d['name']}_{name}.pdf"
        if (out / "main.pdf").exists():
            shutil.copy2(out / "main.pdf", final)
        results[name] = dict(pdf=str(final), errors=errors, undefined=sorted(set(re.findall(r"(?:Citation|Reference) [`']([^']+)'[^\n]*undefined", log)))[:6])
        print(name, results[name], flush=True)
    return results


def _own(d, out):
    """Compile the project's own driver, leaving its files in place and its by-products in build/own."""
    main = d.get("main", "main.tex")
    if d.get("command"):    # a project with its own multi-stage build, which already writes beside its source
        subprocess.run([sys.executable if c == "python" else c for c in d["command"]], cwd=d["_src"], capture_output=True)
        stem = Path(main).stem
        for suffix in (".pdf", ".aux", ".log"):
            if (d["_src"] / (stem + suffix)).exists():
                shutil.copy2(d["_src"] / (stem + suffix), out / (stem + suffix))
    uses_xe = d.get("engine") == "xelatex" or any("fontspec" in f.read_text(encoding="utf8", errors="replace") for f in [*d["_src"].glob("*.tex"), *d["_src"].glob("*.sty"), *d["_src"].glob("*.cls")])
    if not d.get("command"):
        args = ["latexmk", "-xelatex" if uses_xe else "-pdf", "-interaction=nonstopmode", "-e", "$bibtex_fudge=0", f"-outdir={out}", main]
        # BibTeX runs inside the output folder, so the source folder must come first on its search path; otherwise a
        # same-named file in the TeX distribution (MiKTeX ships several references.bib) is read instead
        here = os.pathsep.join([str(d["_src"]), *[str((d["_src"] / x).resolve()) for x in d.get("shared", [])], ""])
        env = dict(os.environ, BIBINPUTS=here, BSTINPUTS=here)
        subprocess.run(args, cwd=d["_src"], capture_output=True, env=env)
        log = out / (Path(main).stem + ".log")
        if log.exists() and "undefined references" in log.read_text(encoding="latin1", errors="replace"):
            # latexmk can stop one pass early when a label comes from a generated file read after its first use
            subprocess.run(args[:1] + ["-g"] + args[1:], cwd=d["_src"], capture_output=True, env=env)
    made = out / (Path(main).stem + ".pdf")
    xdv = out / (Path(main).stem + ".xdv")
    if xdv.exists():
        # from the source folder, so that pictures named relative to the source are found
        rel = os.path.relpath(out, d["_src"]).replace(os.sep, "/")
        subprocess.run(["xdvipdfmx", "-o", f"{rel}/{made.name}", f"{rel}/{xdv.name}"], cwd=d["_src"], capture_output=True)
    final = d["_root"] / "build" / f"{d['name']}_own.pdf"
    if made.exists():
        shutil.copy2(made, final)
    log = out / (Path(main).stem + ".log")
    text = log.read_text(encoding="latin1", errors="replace") if log.exists() else ""
    errors = sorted(set(re.findall(r"^! .*", text, re.M)))[:6] if log.exists() else ["no log"]
    undefined = sorted(set(re.findall(r"(?:Citation|Reference) [`']([^']+)'[^\n]*undefined", text)))[:6]
    return dict(pdf=str(final) if made.exists() else None, errors=errors, undefined=undefined)


def _project_from_module(d, spec):
    """Use a project's own tex_web settings, for books with their own discovery of chapters."""
    import importlib.util
    file, attr = spec.split(":")
    sp = importlib.util.spec_from_file_location("rh_web_project", d["_src"] / file)
    mod = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(mod)
    return getattr(mod, attr)


def _aux(d):
    """Path of the LaTeX .aux file of the first layout."""
    first = d["layouts"][0]
    if first == "own":
        return d["_root"] / "build/own" / (Path(d.get("main", "main.tex")).stem + ".aux")
    return d["_root"] / "build" / first / "main.aux"


def web(project, build=True):
    """Chapters, one long page and an embedded PDF, as a Zensical site in build/site."""
    from .. import tex_web as T
    from .notebooks import build as run_notebooks
    d = load(project)
    run_notebooks(d)
    w = d.get("web", {})
    root, src = d["_root"], d["_src"]
    docs = root / "build/site_src"
    _empty(docs)
    (docs / "fig").mkdir(parents=True, exist_ok=True)
    front = ["---", f"title: {json_str(d['title'])}", "slug: index", "---", ""]
    if w.get("intro_tex"):
        front.append(_tex_to_md(src / w["intro_tex"]))
    else:
        front.append(w.get("intro", d.get("subtitle", "")))
    front.append("")
    if w.get("project"):
        p = _project_from_module(d, w["project"])
        p.url, p.out, p.figures, p.to = "/", docs, docs / "fig", PANDOC_SITE
        if w.get("intro") or w.get("intro_tex"):
            p.index_head = front
        if _aux(d).exists():
            p.aux = _aux(d)
    else:
        defines = d.get("defines", [])
        macros = "".join((src / (m if m.endswith(".tex") else m + ".tex")).read_text(encoding="utf8") + "\n" for m in defines) + SNIPPET + "\n"
        slugs = w.get("slugs", {})
        p = T.Project(
            root=src, aux=_aux(d), url="/", out=docs, figures=docs / "fig", to=PANDOC_SITE,
            chapters=[T.Chapter(slugs.get(c, c.replace("_", "-")), src / f"{c}.tex") for c in d["chapters"]],
            preamble=["\\documentclass[11pt,a4paper]{report}", "\\usepackage[T1]{fontenc}", "\\usepackage{lmodern,caption,amsmath,graphicx,booktabs,xcolor,listings,float,tabularx}", "\\usepackage[margin=24mm]{geometry}", f"\\graphicspath{{{{{(root / d.get('figures', 'figures')).as_posix()}/}}}}", *[f"\\input{{{m}}}" for m in defines], SNIPPET],
            macros=macros, search=[src, *[(src / x).resolve() for x in d.get("shared", [])]], definition_inputs=tuple(Path(m).name for m in defines), inline_generated=tuple(w.get("inline", ["snip_", "table_"])) + ("nb_",),
            description="{label}: " + d["title"], index_head=front,
            bibliography=(src / d["bibliography"]) if d.get("bibliography") else None,
        )
    print("figures", T.build_figures(p)[:2], flush=True)
    T.build_pages(p)
    out = _site(d, docs, build)
    if build:
        audit(out)
    return out


def audit(site, max_kb=800):
    """Checks every build runs on its pages (after The Turing Way's CI): images without alternative text,
    images larger than max_kb, pages without a top heading. Reports only; changes nothing."""
    site = Path(site)
    problems = []
    for page in site.rglob("*.html"):
        if "assets" in page.parts:
            continue
        html = page.read_text(encoding="utf8", errors="replace")
        rel = page.relative_to(site).as_posix()
        for tag in re.findall(r"<img[^>]*>", html):
            alt = re.search(r'alt="([^"]*)"', tag)
            if not alt or alt.group(1).strip().lower() in ("", "image", "figure", "img"):
                problems.append(f"no alt text: {rel}: {tag[:90]}")
        if "<h1" not in html and rel not in ("404.html", "search.html"):
            problems.append(f"no top heading: {rel}")
    for img in site.rglob("*"):
        if img.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp") and img.stat().st_size > max_kb * 1024:
            problems.append(f"large image ({img.stat().st_size // 1024} KB): {img.relative_to(site).as_posix()}")
    print("audit:", len(problems), "to look at" if problems else "nothing to fix", flush=True)
    for x in problems[:25]:
        print("  ", x, flush=True)
    return problems


def _empty(folder):
    """Remove a folder's contents. Sync tools such as OneDrive can lock a folder itself, so a locked folder is kept
    empty instead of removed."""
    if not folder.exists():
        return
    for f in sorted(folder.rglob("*"), key=lambda x: len(x.parts), reverse=True):
        try:
            f.unlink() if f.is_file() else f.rmdir()
        except OSError:
            pass


def _tex_to_md(path):
    """A LaTeX file converted to Markdown."""
    tex = Path(path).read_text(encoding="utf8")
    tex = re.sub(r"(\\href\{[^{}]*\}\{(?:[^{}]|\{[^{}]*\})*\})\\footnote\{\\texttt\{[^{}]*\}\}", r"\1", tex)
    r = subprocess.run([shutil.which("pandoc"), "-f", "latex", "-t", PANDOC_SITE, "--wrap=none"], input=tex.encode("utf8"), capture_output=True)
    return r.stdout.decode("utf8").replace("\r\n", "\n")


def deploy(project, dest):
    """Copy the built site into a larger site. Files already there that the build does not make are kept."""
    d = load(project)
    site = d["_root"] / "build/site"
    shutil.copytree(site, dest, dirs_exist_ok=True)
    print("deployed", dest, flush=True)


def from_markdown(folder, dest, code_root="."):
    """One-time move of a Markdown guide (NN-slug.md with front matter) to LaTeX chapters. Writes only into dest."""
    folder, dest = Path(folder), Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    chapters = {}
    for path in sorted(folder.glob("[0-9]*.md")):
        _, head, body = path.read_bytes().decode("utf8").replace("\r\n", "\n").split("---\n", 2)
        meta = dict(x.split(": ", 1) for x in head.strip().splitlines() if ": " in x)
        title, slug = meta["title"].strip('"'), meta["slug"]
        blocks = []

        def stash(tex):
            blocks.append(tex)
            return f"CODEBLOCK{len(blocks) - 1}END"

        body = re.sub(r"(?m)^!include (\S+) (\w+)$", lambda m: f"**{Path(m[1]).name}**\n\n" + stash(f"\\lstinputlisting{{{code_root}/{m[1]}}}"), body)

        def fence(m):
            lang, code = m[3].strip().split(" ")[0], m[4]
            pad = m[1]
            code = "\n".join(x[len(pad):] if x.startswith(pad) else x for x in code.split("\n"))
            opt = f"[language={lang}]" if lang else ""
            return pad + stash(f"\\begin{{lstlisting}}{opt}\n{code}\n\\end{{lstlisting}}")
        body = re.sub(r"(?ms)^([ \t]*)(`{3,})([^\n`]*)\n(.*?)\n[ \t]*\2[ \t]*$", fence, body)
        r = subprocess.run([shutil.which("pandoc"), "-f", "markdown-smart", "-t", "latex", "--wrap=none", "--shift-heading-level-by=-1", f"--id-prefix={slug}-"], input=body.encode("utf8"), capture_output=True, check=True)
        tex = r.stdout.decode("utf8").replace("\r\n", "\n")
        tex = re.sub(r"\\pandocbounded\{\\includegraphics(?:\[[^\]]*\])?\{([^}]*)\}\}", r"\\includegraphics[width=\\linewidth]{\1}", tex)
        parts = re.split(r"(\\begin\{figure\}.*?\\end\{figure\})", tex, flags=re.S)
        tex = "".join(x if x.startswith("\\begin{figure}") else re.sub(r"(\\includegraphics\[[^\]]*\]\{[^}]*\})", r"\\begin{figure}[H]\\centering \1\\end{figure}", x) for x in parts)
        tex = re.sub(r"CODEBLOCK(\d+)END", lambda m: blocks[int(m[1])], tex)
        name = "intro" if slug == "index" else slug.replace("-", "_")
        head_tex = "" if slug == "index" else f"\\chapter{{{title}}}\n\\label{{ch:{slug}}}\n\n"
        (dest / f"{name}.tex").write_text(head_tex + tex + "\n", encoding="utf8", newline="\n")
        if slug != "index":
            chapters[name] = slug
    return chapters


def site_css():
    """The shared web style with this installation's tokens filled in."""
    t = tokens()
    head = ":root{" + "".join(f"--rh-{k.replace('_', '-')}:{v};" for k, v in t["spacing"].items()) + f"--rh-body:{t['type']['body_web']}" + "}\n"
    return head + (HERE / "site.css").read_text(encoding="utf8").replace("TOKEN_ACCENT_DARK", t["colour"]["accent_dark"]).replace("TOKEN_ACCENT", t["colour"]["accent"])


def _front(text):
    """Markdown without its front matter."""
    return text.split("---\n", 2)[2] if text.startswith("---") else text


def _clean(text):
    """What Zensical needs: display maths on its own lines, and links and pictures relative to the site."""
    text = re.sub(r"\s*\$\$(.+?)\$\$\s*", lambda m: "\n\n$$\n" + m[1].strip() + "\n$$\n\n", text, flags=re.S)
    text = re.sub(r"\]\(/fig/", "](fig/", text)
    # pandoc wraps centred material in <div class="...">; Zensical reads Markdown inside a block only when told to
    text = re.sub(r'(?m)^<div((?:\s+(?!markdown=)[\w-]+="[^"]*")*)>$', lambda m: f'<div{m[1]} markdown="1">', text)
    # pandoc writes a table caption as ": text" after the table; Zensical has no such syntax, so it becomes a captioned paragraph
    text = re.sub(r"(?m)^: (.+)$", r'\1\n{: .table-caption }', text)
    # notebook prompts: "In [3]" and "Out [3]" lines above code and output become small labels
    text = re.sub(r"(?m)^(In|Out) \\?\[(\d+)\\?\]$", r'<div class="nb-prompt nb-\1">\1 [\2]</div>', text)
    # a table must start after a blank line, or it is read as a paragraph of pipes
    text = re.sub(r"(?m)^([^|\n].*)\n(\|.*\|)$", r"\1\n\n\2", text)
    return text


def _local_links(text, slugs, parent, site=""):
    """Links written for the old one-folder-per-page site, made into links between the Markdown pages: slug/ and
    ../slug/ point at a page of this guide, and ../../name/ at another guide beside it under parent."""
    def page(m):
        """A link to another chapter rewritten for the site."""
        up, slug, anchor = m[1], m[2], m[3] or ""
        if slug in slugs or slug in ("full", "pdf"):
            return f"]({slug}.md{anchor})"
        if up == "/":    # an address on the wider site; Zensical would otherwise make it relative
            return f"]({site}/{slug}/{anchor})" if site else m[0]
        if up and parent:
            return f"]({parent}{slug}/{anchor})"
        return m[0]
    return re.sub(r"\]\(((?:\.\./)*|/)([a-z0-9_-]+)/(#[^)]*)?\)", page, text)


def _site(d, docs, build):
    """Build the web pages of a document."""
    root, w = d["_root"], d.get("web", {})
    nav, whole = [], []
    pages = sorted(docs.glob("[0-9]*.md"))
    index = docs / "00-index.md"
    slugs = set()
    for p in pages:
        head = p.read_text(encoding="utf8").split("---\n")[1]
        slugs |= {x.split(": ", 1)[1].strip() for x in head.splitlines() if x.startswith("slug: ")}
    for p in pages:
        raw = p.read_text(encoding="utf8")
        head = dict(x.split(": ", 1) for x in raw.split("---\n")[1].strip().splitlines() if ": " in x)
        title = head["title"].strip('"')
        body = _local_links(_clean(_front(raw)), slugs, w.get("parent_url", ""), w.get("site_url", "").rstrip("/"))
        slug = head["slug"]
        p.unlink()
        if slug == "index":
            (docs / "index.md").write_text(f"# {d['title']}\n\n{body}\n\n- [The whole {w.get('kind', {'pamphlet': 'essay'}.get(d['layouts'][0], 'guide'))} on one page](full.md)\n- [Read or download the PDF](pdf.md)\n", encoding="utf8")
            continue
        (docs / f"{slug}.md").write_text(f"# {title}\n\n{body}", encoding="utf8")
        nav.append((title, f"{slug}.md"))
        whole.append(f"# {title}\n\n{re.sub(r'(?m)^(#+) ', lambda m: m[1] + '# ', body)}")
    refs = _references(d)
    if refs:
        (docs / "references.md").write_text("# References\n\n" + refs, encoding="utf8")
        whole.append("# References\n\n" + refs)
    kind = w.get("kind", {"pamphlet": "essay"}.get(d["layouts"][0], "guide"))
    (docs / "full.md").write_text(f"# The whole {kind} on one page\n\n" + "\n\n".join(re.sub(r"(?m)^(#+) ", lambda m: m[1] + "# ", x) for x in whole), encoding="utf8")
    pdf_name = w.get("pdf_name", f"{d['name']}.pdf")
    made = root / "build" / f"{d['name']}_{d['layouts'][0]}.pdf"
    pdf_url = w.get("pdf_url")
    if pdf_url:
        pdf_name = pdf_url
    elif made.exists():
        shutil.copy2(made, docs / pdf_name)
    nb_tail = []
    nbs = d.get("notebooks")
    if nbs and (root / "build/notebooks").exists():
        (docs / "notebooks").mkdir(exist_ok=True)
        rows = []
        for name in nbs.get("sources", []):
            f = root / "build/notebooks" / f"{name}.ipynb"
            if f.exists():
                shutil.copy2(f, docs / "notebooks" / f.name)
                colab = f" · [Open in Colab](https://colab.research.google.com/github/{nbs['colab']}/{f.name})" if nbs.get("colab") else ""
                rows.append(f"- **{name}.ipynb**: [download](notebooks/{f.name}){colab}")
        (docs / "notebooks.md").write_text("# Run it yourself: the notebooks\n\n"
            "Each notebook holds every step of this document with its outputs, already run. Download it and open it in "
            "Jupyter, VS Code or Google Colab, then run the cells from the top. The data each one needs is downloaded by "
            "its first cells.\n\n" + "\n".join(rows) + "\n", encoding="utf8")
        nb_tail = [("Notebooks", "notebooks.md")]
    (docs / "pdf.md").write_text(f"# Read or download the PDF\n\n[Download the PDF]({pdf_name})\n\n<div id=\"rh-pdf\" class=\"rh-pdf\" data-src=\"{pdf_name if pdf_url else '../' + pdf_name}\"></div>\n", encoding="utf8")
    (docs / "rh.css").write_text(site_css(), encoding="utf8")
    skin = write_skin(root / "build/skin", docs)
    (docs / "mathjax.js").write_text('window.MathJax={tex:{inlineMath:[["\\\\(","\\\\)"]],displayMath:[["\\\\[","\\\\]"]]},options:{ignoreHtmlClass:".*|",processHtmlClass:"arithmatex"}};document$&&document$.subscribe(()=>{if(window.MathJax&&MathJax.typesetPromise){MathJax.typesetClear&&MathJax.typesetClear();MathJax.typesetPromise()}});\n', encoding="utf8")
    shutil.copy2(HERE / "pdfview.js", docs / "pdfview.js")
    tail = [(w["home_label"], w["home"])] if w.get("home") else []
    top = [("Home", "index.md"), (f"The whole {kind} on one page", "full.md"), ("PDF", "pdf.md"), *nb_tail]
    chapters = "\n".join(f"      - {json_str(a)}: {b}" for a, b in [*nav, *([("References", "references.md")] if refs else [])])
    entries = "\n".join(f"  - {json_str(a)}: {b}" for a, b in top) + "\n  - Chapters:\n" + chapters + "".join(f"\n  - {json_str(a)}: {b}" for a, b in tail)
    (root / "build/mkdocs.yml").write_text(f"""site_name: {json_str(w.get('site_name', d['title']))}
docs_dir: site_src
site_dir: site
theme:
  name: material
  custom_dir: skin
  font: false
  features: [navigation.instant, navigation.top, navigation.footer, toc.follow, search.highlight]
  palette:
    - scheme: default
      toggle: {{icon: material/weather-night, name: Dark}}
    - scheme: slate
      toggle: {{icon: material/weather-sunny, name: Light}}
extra_css: [theme.css, rh.css]
extra:
  skin: {json.dumps(skin_settings(d))}
extra_javascript:
  - mathjax.js
  - site.js
  - pdfview.js
  - https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-chtml.js
markdown_extensions:
  - attr_list
  - md_in_html
  - tables
  - toc: {{permalink: true}}
  - pymdownx.superfences
  - pymdownx.arithmatex: {{generic: true}}
nav:
{entries}
""", encoding="utf8")
    if build:
        exe = os.environ.get("RH_ZENSICAL") or shutil.which("zensical") or str(Path(sys.prefix) / "Scripts" / "zensical.exe")
        r = subprocess.run([exe, "build", "--clean"], cwd=root / "build", capture_output=True, text=True, encoding="utf8", errors="replace")
        print("zensical exit code", r.returncode, flush=True)
        if r.returncode:
            raise RuntimeError(r.stdout + r.stderr)
    return root / "build/site"


def skin_settings(d):
    """The wider site's bar and footer for one document: tokens.toml [site], with the document's [web] section
    (the site heading it belongs under, such as Teaching) and source link."""
    site, w = tokens().get("site", {}), d.get("web", {})
    section = w.get("section", "Teaching")
    nav = [{"label": a, "url": b} for a, b in site.get("nav", [])]
    return {
        "brand_first": site.get("brand_first", ""), "brand_second": site.get("brand_second", ""), "brand_url": site.get("brand_url", "/"),
        "owner": w.get("owner", site.get("owner", d.get("author", ""))), "year": datetime.date.today().year,
        "nav": nav, "section": section, "section_url": w.get("section_url", next((x["url"] for x in nav if x["label"] == section), "/")),
        "links": [{"label": a, "url": b} for a, b in site.get("links", [])], "source": w.get("source", ""), "edit": w.get("edit_url", ""), "rename": w.get("rename_url", ""),
        **_edit_targets(d, w),
    }


def _edit_targets(d, w):
    """Per-page edit links: each chapter page opens its own .tex file, on this laptop in VS Code (LaTeX Workshop
    gives the live PDF preview) or in the browser editor. Pages that are not chapters open the first chapter."""
    src, chapters = d.get("_src"), d.get("chapters", [])
    if not src or not chapters:
        return {}
    try:
        top = Path(subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=src, capture_output=True, text=True).stdout.strip())
        rel = Path(src).resolve().relative_to(top.resolve()).as_posix()
    except (ValueError, OSError):
        return {}
    slugs = w.get("slugs", {})
    files = {slugs.get(c, c.replace("_", "-")): f"{rel}/{c}.tex" for c in chapters}
    m = re.match(r"https://github\.dev/([^/]+/[^/]+)/", w.get("edit_url", ""))
    if not m:  # no edit_url set: take the repository from its GitHub remote, so every project gets the links
        remote = subprocess.run(["git", "remote", "get-url", "origin"], cwd=src, capture_output=True, text=True).stdout.strip()
        m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", remote)
    return {"tex_files": files, "tex_first": f"{rel}/{chapters[0]}.tex",   # repository-relative: no machine paths in pages
            "web_editor": f"https://github.dev/{m.group(1)}/blob/main/" if m else "", "repo": m.group(1) if m else ""}


def write_skin(folder, docs):
    """Copy the shared skin: templates into folder (Zensical's custom_dir), theme and script into the pages."""
    _empty(folder)
    shutil.copytree(HERE / "skin", folder, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.css", "*.js"))
    shutil.copy2(HERE / "skin/theme.css", docs / "theme.css")
    shutil.copy2(HERE / "skin/site.js", docs / "site.js")
    return folder


def refresh_skin(templates, stylesheets, scripts):
    """For a site that keeps its own mkdocs.yml (built where this package is not installed, such as in CI): copy
    the shared templates, theme, spacing and script into its folders, so it looks and behaves like every other build.
    Its mkdocs.yml names them and carries extra.skin (see skin_settings)."""
    templates, stylesheets, scripts = Path(templates), Path(stylesheets), Path(scripts)
    shutil.copytree(HERE / "skin", templates, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.css", "*.js"))
    shutil.copy2(HERE / "skin/theme.css", stylesheets / "site-theme.css")
    (stylesheets / "rh_spacing.css").write_text(site_css(), encoding="utf8")
    shutil.copy2(HERE / "skin/site.js", scripts / "site.js")
    print("skin copied to", templates, stylesheets, scripts, flush=True)


def _references(d):
    """Markdown list of every work cited in the document's chapters, formatted by pandoc citeproc, DOIs as links."""
    bib = d.get("bibliography")
    if not bib:
        return ""
    src = d["_src"]
    keys = []
    for c in d.get("chapters", []):
        f = src / f"{c}.tex"
        if f.exists():
            for m in re.finditer(r"\\[a-zA-Z]*cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]+)\}", f.read_text(encoding="utf8")):
                keys += [k.strip() for k in m[1].split(",") if k.strip() not in keys]
    if not keys:
        return ""
    md = "---\nnocite: |\n  " + ", ".join(f"@{k}" for k in keys) + "\n---\n"
    r = subprocess.run([shutil.which("pandoc"), "-f", "markdown", "-t", PANDOC_SITE, "--wrap=none", "--citeproc", f"--bibliography={src / bib}"],
                       input=md.encode("utf8"), capture_output=True, check=True)
    text = r.stdout.decode("utf8").replace("\r\n", "\n")
    text = re.sub(r"(?m)^:::.*$|^<div[^>]*>$|^</div>$", "", text)
    text = re.sub(r"<(https?://[^>]+)>", r"[\1](\1)", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def json_str(s):
    """A JSON string literal."""
    return '"' + str(s).replace('"', '\\"') + '"'


NAME_RULES = [("figures", r"^(map|fig|story)_[a-z0-9_]+(\.map)?\.(png|pdf|svg|json|pptx)$|^story_[a-z0-9_]+_(full|map)\.png$"), ("code", r"^(\d\d_)?[a-z0-9_]+\.(py|sh|js|R|csv|md)$"), ("src", r"^(\d\d_)?[a-z0-9_]+\.(py|sh|js|R)$")]


def check(project):
    """Report names that break the rules, and files the document needs but lacks. Changes nothing."""
    d = load(project)
    problems = []
    for folder, rule in NAME_RULES:
        for f in (d["_root"] / folder).glob("*") if (d["_root"] / folder).exists() else []:
            if f.is_file() and not re.match(rule, f.name):
                problems.append(f"name: {folder}/{f.name}")
    for c in [*d.get("chapters", []), *([d["body"]] if d.get("body") else [])]:
        if not (d["_src"] / f"{c}.tex").exists():
            problems.append(f"missing: {c}.tex")
    for v in re.findall(r"_v\d+\b|\bfinal\b", " ".join(p.name for p in d["_root"].rglob("*.tex") if "build" not in p.parts)):
        problems.append(f"iteration in a file name: {v}")
    print(d["name"], "problems", len(problems))
    for p in problems[:40]:
        print(" ", p)
    return problems


def layouts():
    """Print the available layouts."""
    for k, (_, about, _t) in LAYOUTS.items():
        print(f"{k:16} {about}")


def _browser():
    """Path of an installed Chromium-based browser."""
    for b in ("msedge", "chrome", "chromium", "google-chrome", r"C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe"):
        found = shutil.which(b)
        if found:
            return found


def _shoot_site(site, out, stem):
    """Pictures of the built site at desktop and phone width, through a local server."""
    browser = _browser()
    if not browser or not site.exists():
        return
    class Quiet(http.server.SimpleHTTPRequestHandler):
        """HTTP handler without request logging."""
        def log_message(self, *a):
            """Do not log requests."""
            pass

    handler = functools.partial(Quiet, directory=str(site))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    pages = ["", "full/", "pdf/"] + sorted(f"{x.name}/" for x in site.glob("ch-*"))[:1]
    for page in pages:
        for label, size in (("desktop", "1300,1000"), ("phone", "500,900")):
            name = (page.strip("/") or "home") + "_" + label
            subprocess.run([browser, "--headless=new", "--disable-gpu", "--virtual-time-budget=30000", f"--window-size={size}", f"--screenshot={out / f'{stem}_web_{name}.png'}", f"http://127.0.0.1:{server.server_port}/{page}"], capture_output=True)
    server.shutdown()


def snapshot(project, pages=2):
    """Keep dated pictures of what each build produced in snapshots/<date>, with a page to look through them."""
    d = load(project)
    day = datetime.date.today().isoformat()
    out = d["_root"] / "snapshots" / day
    out.mkdir(parents=True, exist_ok=True)
    for pdf_file in (d["_root"] / "build").glob(f"{d['name']}_*.pdf"):
        subprocess.run(["pdftoppm", "-r", "60", "-f", "1", "-l", str(pages), "-png", str(pdf_file), str(out / pdf_file.stem)], check=False)
    _shoot_site(d["_root"] / "build/site", out, d["name"])
    cards = "".join(f'<figure><a href="{f.name}"><img src="{f.name}" loading="lazy"></a><figcaption>{f.stem}</figcaption></figure>' for f in sorted(out.glob("*.png")))
    (out / "index.html").write_text(f'<!doctype html><meta charset="utf-8"><title>{d["name"]} {day}</title><style>body{{font:14px sans-serif;margin:16px}}main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:16px}}img{{width:100%;border:1px solid #ccc}}figcaption{{overflow-wrap:anywhere}}</style><h1>{d["name"]}, {day}</h1><main>{cards}</main>', encoding="utf8")
    print(out, len(list(out.glob("*.png"))), "pictures", flush=True)
    return out
