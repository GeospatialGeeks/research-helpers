"""House style for manuscripts, learned from supervisor tracked edits (review paper, Nov 2026).

scan(paths) flags sentences in LaTeX sources that break a rule and suggests the house wording.
The rules are listed in docs/house_style.md; add new ones to RULES as more edits come in.
"""
import re
from pathlib import Path

# (id, regex, applies_to ("all" or "methods"), suggestion)
RULES = [
    ("tense", r"\b(is|are) (searched|screened|extracted|included|excluded|recorded|reported|coded|decided|applied|counted|considered|retained)\b",
     "methods", "Methods report what was done: past tense ('were screened', 'was applied')."),
    ("tense-present", r"\b(The rules rate|Each candidate is|inclusion is decided|are eligible)\b",
     "methods", "Past tense in Methods."),
    ("but", r"[^,;] but (it|they|this|these|the)\b",
     "all", "Contrast with '; however,' or 'whereas', not a bare 'but'."),
    ("zero", r"(?<![\d.,])\b0 (studies|of|records|papers)\b|\band 0\b",
     "all", "Write 'none' or 'no', not '0', in running text."),
    ("vague-it", r"(?:^|\. )(It|This|These|They|Them) (is|are|was|were|can|shows?)\b",
     "all", "Name the subject ('This loss', 'These studies'); avoid a bare 'it/this/they'."),
    ("strong-claim", r"\b(weakest|strongest|never|precisely|every|no study|none of the studies|always|clearly|proves?)\b",
     "all", "Hedge: 'a noticeable weakness', 'rarely', 'few studies'; claim only what the evidence shows."),
    ("informal", r"\b(turned into|age quickly|so that|uncritically|how far|grew by|lots of|a lot of|big)\b",
     "all", "Formal register: 'translated into', 'become outdated', 'to avoid', 'reliably', 'the extent to which', 'an annual growth of'."),
    ("documents", r"\bdocuments\b",
     "all", "Say 'research publications' or 'studies', not 'documents'."),
    ("field", r"\b(the|this) field\b",
     "all", "Name the field (e.g. 'building energy performance assessment')."),
    ("bare-qualifier", r"\b(certificate data|certificate fields|rating scales|the stock|existing ones|performance metrics)\b",
     "all", "Add the domain qualifier: 'building energy performance certificate', 'building stock', 'energy efficiency'."),
    ("paren-note", r"\((?:Scopus|search|n =)[^)]*\d[^)]*;[^)]*\)",
     "all", "Turn bracketed shorthand into a full sentence."),
    ("colon-list", r"\w: (the|a|which|whether)\b",
     "all", "Prefer a new sentence ('These include ...') over a colon run-on."),
    ("observes", r"\b(observes|illuminate|judged|deliberately)\b",
     "all", "Plainer academic verb: 'captures', 'provide insights into', 'considered'."),
    ("uses", r"\buses of\b|\bthe uses\b",
     "all", "Say what is used: 'applications of EO-based estimates'."),
]

_cmd = re.compile(r"\\(?:cite[tp]?|cref|Cref|ref|label)\{[^}]*\}")


def _sentences(tex):
    text = re.sub(r"(?m)%.*$", "", tex)
    text = _cmd.sub("", text)
    text = re.sub(r"\\[a-zA-Z]+\*?(\[[^]]*\])?", " ", text).replace("{", "").replace("}", "")
    text = re.sub(r"\s+", " ", text)
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", text) if len(s.split()) > 4]


def scan(paths, methods_names=("methods",)):
    """Return dicts {file, rule, sentence, match, suggestion} for every rule hit."""
    out = []
    for p in map(Path, paths):
        is_methods = any(m in p.stem for m in methods_names)
        for s in _sentences(p.read_text(encoding="utf-8")):
            for rid, rx, scope, tip in RULES:
                if scope == "methods" and not is_methods:
                    continue
                m = re.search(rx, s)
                if m:
                    out.append(dict(file=p.name, rule=rid, sentence=s, match=m.group(0).strip(), suggestion=tip))
    return out
