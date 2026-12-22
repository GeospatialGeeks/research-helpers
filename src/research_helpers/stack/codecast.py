"""Notebook-style code chapters for LaTeX books: each cell is explained, run for real, and followed by its true output.

cells = [{"title": ..., "text": LaTeX before the code, "code": Python, "after": LaTeX after the output (optional)}]
build(cells, "tex/ch_code.tex", chapter="...", intro="...")   # runs every cell in order in one namespace, like a notebook
Needs \\usepackage{rhcode} (listings styles 'rhcode' and 'rhout'). Fails loudly if a cell raises: no invented output."""
import contextlib, io, pathlib, textwrap


def run(cells, ns=None):
    ns = {} if ns is None else ns; out = []
    for c in cells:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            exec(compile(textwrap.dedent(c["code"]).strip() + "\n", c["title"], "exec"), ns)
        out.append(buf.getvalue().rstrip())
    return out


def build(cells, path, chapter, intro="", label="ch:code", ns=None):
    outs = run(cells, ns)
    L = [f"\\chapter{{{chapter}}}\\label{{{label}}}", intro, ""]
    for n, (c, o) in enumerate(zip(cells, outs), 1):
        L += [f"\\section{{{c['title']}}}", c.get("text", ""), "", f"\\begin{{lstlisting}}[style=rhcode,title={{\\small In [{n}]}}]",
              textwrap.dedent(c["code"]).strip(), "\\end{lstlisting}"]
        if o: L += [f"\\begin{{lstlisting}}[style=rhout,title={{\\small Out [{n}]}}]", o, "\\end{lstlisting}"]
        L += [c.get("after", ""), ""]
    pathlib.Path(path).write_text("\n".join(L) + "\n", encoding="utf-8")
    return outs
