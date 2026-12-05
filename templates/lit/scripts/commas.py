#!/usr/bin/env python3
"""Comma insertions and comma-heavy sentences -- register.md §9 A2 (AUTHOR STANDARD).

Two findings per sentence of LaTeX prose:
  split    a comma-enclosed insertion of up to 12 words that separates a subject from its
           verb (", X and Y, are ...", ", scaled by lagged total assets, is ...");
  commas   more than max_commas commas in one sentence (field-config max_commas; auto =
           the style-safe corpus P90 that `author_std.py --measure` records).

The literature uses both forms (the parent corpus: subject-verb splits in 107 of 108
papers, 14 per 1,000 sentences). They are the author's standard, not a corpus norm:
report them with the corpus count beside them, never call them errors of register.
Math ($...$) becomes X and citations CITE before counting, so a comma inside an equation
or a citation list is not counted. Displayed equations are not prose and are dropped.

Used by author_std.py (A1 + A2 review items), which the -draft skill's para_check.py and
draftcheck.py para and the -polish skill's sweep.py and scan_appositive.py call when
field-config lists `comma_insertions`. Run directly, it checks a paragraph whatever
field-config says.

RUN
    py -3 scripts/commas.py "<paragraph>"       # findings for one paragraph
    py -3 scripts/commas.py --selftest
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import author_std  # noqa: E402

MAX_COMMAS, MAX_SOURCE = author_std.max_commas()
MAX_INSERT_WORDS = 12

VERB = (r"(?:is|are|was|were|has|have|had|can|could|will|would|may|might|must|should|does|do|did|"
        r"remain|remains|remained|equals|equal|captures|capture|measures|measure|reflects|reflect|"
        r"includes|include|shows|show|indicates|indicate|suggests|suggest|increases|decreases|"
        r"rises|falls|declines|becomes|appears|tends|seems)")
SPLIT = re.compile(r",\s+((?:[^,;.]|(?<=\d)\.(?=\d)){1,120}),\s+(" + VERB + r")\b")
# discourse adverbs set off by commas are parentheticals, not insertions in the sense of A2
DISCOURSE = re.compile(r"^(however|therefore|thus|though|moreover|furthermore|in turn|in fact|"
                       r"for example|for instance|in addition|in particular|e\.g\.|i\.e\.|"
                       r"that is|by contrast|in contrast|as a result|on average)$", re.I)
DISPLAY = re.compile(r"\\begin\{(equation|align|gather|multline|eqnarray|displaymath)(\*?)\}.*?"
                     r"\\end\{\1\2\}|\\\[.*?\\\]|\$\$.*?\$\$", re.S)
MATH = re.compile(r"\$[^$]*\$|\\\(.*?\\\)")
CITE = re.compile(r"\\(?:cite[a-zA-Z]*|citealp|citealt|citeauthor|citeyear)\*?(?:\[[^\]]*\])*\{[^}]*\}")
REF = re.compile(r"(?:equation|Equation|Eq\.|Table|Figure|Section)?~?\(?\\(?:eq)?ref\{[^}]*\}\)?")
CMD = re.compile(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])*")


def normalize(tex):
    """LaTeX -> plain prose for comma counting: math X, citations CITE, refs REF."""
    t = re.sub(r"(?<!\\)%.*", "", tex)
    t = DISPLAY.sub(" ", t)          # display equations are not prose
    t = MATH.sub(" X ", t)
    t = CITE.sub(" CITE ", t)
    t = REF.sub(" REF ", t)
    t = CMD.sub(" ", t)
    t = re.sub(r"[{}~]", " ", t).replace("---", " - ").replace("--", "-")
    return re.sub(r"\s+", " ", t).strip()


def splits(s):
    """The comma insertions between a subject and its verb in one plain sentence."""
    out = []
    for m in SPLIT.finditer(s):
        ins = m.group(1).strip()
        if DISCOURSE.match(ins) or len(ins.split()) > MAX_INSERT_WORDS:
            continue
        out.append(", %s, %s" % (ins, m.group(2)))
    return out


def check_sentence(s, max_commas=None):
    """Findings for one normalized sentence: [(kind, detail)]."""
    limit = MAX_COMMAS if max_commas is None else max_commas
    out = [("split", d) for d in splits(s)]
    n = s.count(",")
    if n > limit:
        out.append(("commas", "%d commas (over %d, %s)" % (n, limit, MAX_SOURCE if max_commas is None
                                                           else "given")))
    return out


def scan(tex, split_sentences, max_commas=None):
    """[(sentence number, sentence, findings)] for a LaTeX paragraph, findings only."""
    rows = []
    for i, s in enumerate(split_sentences(normalize(tex)), 1):
        f = check_sentence(s, max_commas)
        if f:
            rows.append((i, s, f))
    return rows


def _selftest():
    from textseg import split_sentences
    cases = [
        # (text, expected kinds) -- the threshold is fixed at 4 here, whatever field-config says
        (r"The year terms absorb common shocks, and the remaining controls, $X_i$ and $W_{it}$, are "
         r"those of equation~(\ref{eq:main}).", {"split"}),
        (r"The gap between the actual and predicted outcome, scaled by lagged total assets, "
         r"is the dependent variable.", {"split"}),
        ("Starting with the first sample, the coefficients on the main test variables, EXP1 and "
         "EXP2, are positive, as expected, and significant at the 0.05 level.", {"split", "commas"}),
        (r"We include the same control variables $X_i$ and $W_{it}$ as in equation~(\ref{eq:main}) "
         r"and add the group trend to absorb the average change of treated units.", set()),
        (r"We replace $Z_{it}$ with placebo indicators ($t = 2016, 2017, 2019$) \citep{A,B,C}.", set()),
        ("This result, however, is robust.", set()),
        ("\\begin{equation}\n\\begin{split}\nY = a + b_1, c + b_2, d + b_3, e + b_4, f + u,\n"
         "\\end{split}\n\\end{equation}", set()),
        ("In 2019, the firm, the lender, the auditor, the regulator, and the court agreed.", {"commas"}),
    ]
    bad = 0
    for text, want in cases:
        got = {k for _, _, f in scan(text, split_sentences, max_commas=4) for k, _ in f}
        ok = got == want
        bad += not ok
        print("%s  %-8s %s" % ("ok  " if ok else "FAIL", ",".join(sorted(got)) or "-", text[:70]))
    print("selftest: %d of %d passed" % (len(cases) - bad, len(cases)))
    return bad == 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        sys.exit(0 if _selftest() else 1)
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    from textseg import split_sentences
    rows = scan(" ".join(sys.argv[1:]), split_sentences)
    for i, s, f in rows:
        for kind, det in f:
            print("S%d [%s] %s   | %s" % (i, kind, det, s[:110]))
    print("%d sentence(s) flagged (register.md §9 A2, author standard; max %d commas: %s)"
          % (len(rows), MAX_COMMAS, MAX_SOURCE))
