#!/usr/bin/env python3
r"""Comma insertions and comma-heavy sentences -- register.md §9 A2 (AUTHOR STANDARD).

Two findings per sentence of LaTeX prose:
  split    a comma-enclosed insertion of up to 12 words that separates a subject from its
           verb (", X and Y, are ...", ", scaled by lagged total assets, is ...");
  commas   more than max_commas commas in one sentence (field-config max_commas; auto =
           the style-safe corpus P90 that `author_std.py --measure` records). Until that
           measurement exists there is no ceiling and only `split` is listed: another
           corpus's P90 is never a stand-in.

The literature uses both forms (the parent corpus: subject-verb splits in 107 of 108
papers, 14 per 1,000 sentences). They are the author's standard, not a corpus norm:
report them with the corpus count beside them, never call them errors of register.
Math ($...$) becomes X and citations CITE before counting, so a comma inside an equation
or a citation list is not counted; an escaped \$ is a currency sign, and \, or {,} inside
a number is a thousands separator. Displayed equations are not prose and are dropped.
Sentences are numbered as the -draft skill's para_check numbers them: one of fewer than
3 words (citations not counted) gets no number.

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

MAX_INSERT_WORDS = 12
MIN_WORDS = 3            # a shorter "sentence" gets no number (para_check, draftcheck, para_lengths)

VERB = (r"(?:is|are|was|were|has|have|had|can|could|will|would|may|might|must|should|does|do|did|"
        r"remain|remains|remained|equals|equal|captures|capture|measures|measure|reflects|reflect|"
        r"includes|include|shows|show|indicates|indicate|suggests|suggest|increases|decreases|"
        r"rises|falls|declines|becomes|appears|tends|seems)")
SPLIT = re.compile(r",\s+((?:[^,;.]|(?<=\d)\.(?=\d)){1,120}),\s+(" + VERB + r")\b")
# discourse adverbs set off by commas are parentheticals, not insertions in the sense of A2
DISCOURSE = re.compile(r"^(however|therefore|thus|though|moreover|furthermore|in turn|in fact|"
                       r"for example|for instance|in addition|in particular|e\.g\.|i\.e\.|"
                       r"that is|by contrast|in contrast|as a result|on average|respectively)$", re.I)
DISPLAY = re.compile(r"\\begin\{(equation|align|gather|multline|eqnarray|displaymath)(\*?)\}.*?"
                     r"\\end\{\1\2\}|\\\[.*?\\\]|\$\$.*?\$\$", re.S)
MATH = re.compile(r"\$[^$]*\$|\\\(.*?\\\)")
CITE = re.compile(r"\\(?:cite[a-zA-Z]*|citealp|citealt|citeauthor|citeyear)\*?(?:\[[^\]]*\])*\{[^}]*\}")
REF = re.compile(r"(?:equation|Equation|Eq\.|Table|Figure|Section)?~?\(?\\(?:eq)?ref\{[^}]*\}\)?")
CMD = re.compile(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])*")


def normalize(tex):
    """LaTeX -> plain prose for comma counting: math X, citations CITE, refs REF."""
    t = re.sub(r"(?<!\\)%.*", "", tex)
    t = t.replace("\\$", "")         # a currency sign: never the start of math
    t = re.sub(r"(?<=\d)(?:\\,|\{,\})(?=\d)", "", t)     # 23\,198 and 10{,}000 are one number
    t = re.sub(r"\\[,;:!]", " ", t)  # the other thin spaces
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


def ceiling(max_commas="auto", cfg=None):
    """(limit or None, where it came from). "auto" asks field-config (author_std.max_commas);
    None is no ceiling; a number is used as given."""
    if max_commas == "auto":
        return author_std.max_commas(cfg)
    return max_commas, "given"


def describe_ceiling(cfg=None):
    """One phrase for a summary line: 'max 4 commas: corpus P90' or 'no comma ceiling: ...'."""
    limit, source = ceiling("auto", cfg)
    return ("max %d commas: %s" % (limit, source)) if limit is not None else ("no comma ceiling: %s" % source)


def _findings(s, limit, source):
    out = [("split", d) for d in splits(s)]
    n = s.count(",")
    if limit is not None and n > limit:
        out.append(("commas", "%d commas (over %d, %s)" % (n, limit, source)))
    return out


def check_sentence(s, max_commas="auto", cfg=None):
    """Findings for one normalized sentence: [(kind, detail)]."""
    return _findings(s, *ceiling(max_commas, cfg))


def sentences(tex, split_sentences):
    """The numbered sentences of a LaTeX paragraph, normalized; fewer than MIN_WORDS words
    (citations not counted) is not a sentence -- the numbering para_check's MAP uses."""
    return [s for s in split_sentences(normalize(tex))
            if len([w for w in s.split() if w.strip(".,;:") != "CITE"]) >= MIN_WORDS]


def scan(tex, split_sentences, max_commas="auto", cfg=None):
    """[(sentence number, sentence, findings)] for a LaTeX paragraph, findings only."""
    limit, source = ceiling(max_commas, cfg)          # read once per paragraph
    rows = []
    for i, s in enumerate(sentences(tex, split_sentences), 1):
        f = _findings(s, limit, source)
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
        # an escaped dollar is a currency sign, not math: the insertion after it is still found
        (r"The firms hold \$5 billion. The remaining firms, those with losses, are the largest group. "
         r"We let $x$ denote assets.", {"split"}),
        # \, and {,} inside a number are thousands separators, not commas (2 commas here, not 6)
        (r"The sample has 23\,198 firms, 19\,399 owners, 10{,}000 funds and 5\,000 banks.", set()),
        ("The mean and the median, respectively, are 3 and 2.", set()),
    ]
    bad = 0
    for text, want in cases:
        got = {k for _, _, f in scan(text, split_sentences, max_commas=4) for k, _ in f}
        ok = got == want
        bad += not ok
        print("%s  %-8s %s" % ("ok  " if ok else "FAIL", ",".join(sorted(got)) or "-", text[:70]))
    many = "In 2019, the firm, the lender, the auditor, the regulator, and the court agreed."
    ok = check_sentence(normalize(many), max_commas=None) == []
    bad += not ok
    print("%s  no ceiling (max_commas not measured): a comma count is never a finding" % ("ok  " if ok else "FAIL"))
    rows = scan("As follows. The remaining firms, those with losses, are the largest group.",
                split_sentences, max_commas=4)
    ok = [i for i, _, _ in rows] == [1]
    bad += not ok
    print("%s  a sentence of fewer than 3 words is not numbered (S1, as para_check's MAP)" % ("ok  " if ok else "FAIL"))
    print("selftest: %s" % ("all passed" if not bad else "%d failed" % bad))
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
    print("%d sentence(s) flagged (register.md §9 A2, author standard; %s)"
          % (len(rows), describe_ceiling()))
