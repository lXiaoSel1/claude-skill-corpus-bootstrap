#!/usr/bin/env python3
"""Author standards -- the author's own writing rules, OFF unless field-config lists them.

register.md §9. A standard is the AUTHOR's rule for one manuscript, not the
corpus's: the corpus may use every form a standard flags (the parent corpus put
a comma insertion between a subject and its verb in 107 of its 108 papers). A
hit is reported as "author standard" with the corpus count beside it, never as
a register fault, and never as "the literature does not write this".

Turned on in THIS skill's references/field-config.yaml, one item per standard
(the -draft and -polish siblings read the same file through this module):

    author_standards:
      - so_connective        # A1
      - comma_insertions     # A2
    max_commas: auto         # A2: auto = the style-safe corpus P90 (--measure)

  A1 so_connective       ", so" / "and so" / sentence-initial "So": relation first;
                         a consequence takes thus / therefore / as a result
  A2 comma_insertions    no comma insertion between a subject and its verb; no
                         sentence over max_commas commas (scripts/commas.py)
  A3 no_repeat_citation  a paper cited earlier in the same paragraph is not cited
                         again, nor listed for the author
  A4 keep_long_sentences a long sentence the author keeps: grammar only, never
                         split, no content word added
  A5 uniform_counts_ok   equal sentence counts over a run of paragraphs: one line
                         in the record, never proposed for change
  A6 results_own_voice   results readings in the author's voice: own tables and
                         data, then the hypothesis section, then the literature

A1 and A2 are mechanical (para_check, draftcheck para, the polish sweep and
scan_appositive list their hits); A3-A6 are judgment rules the SKILL.md files
apply when the standard is on.

RUN
    py -3 scripts/author_std.py --list          # which standards are on, and max_commas
    py -3 scripts/author_std.py --set so_connective,comma_insertions   # or --set none
                                                # writes BOTH field-config copies (lit, draft)
    py -3 scripts/author_std.py --measure       # corpus counts -> references/author-standards.json
    py -3 scripts/author_std.py "<paragraph>"   # A1 and A2 hits (only the standards that are on)
    py -3 scripts/author_std.py --selftest
"""
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
MEASURED = os.path.join(SKILL, "references", "author-standards.json")
sys.path.insert(0, HERE)
import _cfgparse as cp  # noqa: E402
import _fieldconfig  # noqa: E402

STANDARDS = [
    ("so_connective", "A1", "', so' / 'and so' / sentence-initial 'So': relation first; "
                            "a consequence takes thus / therefore / as a result"),
    ("comma_insertions", "A2", "no comma insertion between a subject and its verb; "
                               "no sentence over max_commas commas"),
    ("no_repeat_citation", "A3", "a paper cited earlier in the same paragraph is not cited again, "
                                 "nor listed for the author"),
    ("keep_long_sentences", "A4", "a long sentence the author keeps: grammar only, never split, "
                                  "no content word added"),
    ("uniform_counts_ok", "A5", "equal sentence counts over a run of paragraphs: recorded, "
                                "never proposed for change"),
    ("results_own_voice", "A6", "results readings in the author's voice: own tables and data, "
                                "then the hypothesis section, then the literature"),
]
NAMES = [n for n, _, _ in STANDARDS]
LABEL = {n: a for n, a, _ in STANDARDS}

# A1: "so" joining two clauses (after , or ;), "and so", and a sentence-initial "So".
# One table of the words after a "so" that is not a connective, shared by the check
# and --measure: purpose ("so that", "so as to"), "so far / much / many / long",
# "so called", "and so on / forth", and an inversion ("so did prices" = also).
# "do so" and degree "so" ("so large that") never follow a comma, "and" or a sentence start.
_NOT_AFTER_SO = (r"(?!(?:that|far|much|many|long|called|on|forth|as|to|do|does|did|is|are|was|were|"
                 r"has|have|had|can|could|will|would|should|must|may|might)\b)")
SO_JOIN = re.compile(r"[,;]\s+so\s+" + _NOT_AFTER_SO)
SO_AND = re.compile(r"\band so\s+" + _NOT_AFTER_SO)
SO_INITIAL = re.compile(r"\s*So(?:,|\s+" + _NOT_AFTER_SO + ")")


def listed(cfg=None):
    """The names field-config lists under author_standards (unknown ones too)."""
    data = _fieldconfig.raw() if cfg is None else cfg
    return [x.strip().lower().replace("-", "_") for x in cp.as_list(data.get("author_standards"))]


def unknown(cfg=None):
    return [x for x in listed(cfg) if x not in NAMES]


def enabled(name, cfg=None):
    """True when field-config lists the standard. Off by default."""
    if name not in NAMES:
        raise KeyError("no author standard %r (known: %s)" % (name, ", ".join(NAMES)))
    return name in listed(cfg)


def measured():
    try:
        with open(MEASURED, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def max_commas(cfg=None, meas=None):
    """(threshold or None, where it came from) for A2's comma count. auto = this field's
    measured corpus P90; before --measure there is no threshold: another corpus's number
    is an illustration, never a stand-in."""
    data = _fieldconfig.raw() if cfg is None else cfg
    v = cp.as_str(data.get("max_commas"), "auto").strip().lower()
    if v.isdigit():
        return int(v), "field-config max_commas"
    m = (measured() if meas is None else meas).get("commas_p90")
    if isinstance(m, int):
        return m, "corpus P90"
    return None, "not measured yet; run author_std.py --measure"


def so_hits(sentence):
    """A1 matches in one plain-text sentence, in order."""
    hits = list(SO_JOIN.finditer(sentence)) + list(SO_AND.finditer(sentence))
    first = SO_INITIAL.match(sentence)
    return sorted(hits + ([first] if first else []), key=lambda m: m.start())


def review_items(tex, split_sentences, cfg=None):
    """[(sentence number, kind, detail, sentence)] for the mechanical standards
    that are ON (A1 so, A2 split / commas) in a LaTeX paragraph. Empty when
    neither is on. Sentences are numbered as para_check's MAP numbers them."""
    so_on = enabled("so_connective", cfg)
    commas_on = enabled("comma_insertions", cfg)
    if not (so_on or commas_on):
        return []
    import commas
    found = {i: f for i, _, f in commas.scan(tex, split_sentences, cfg=cfg)} if commas_on else {}
    out = []
    for i, s in enumerate(commas.sentences(tex, split_sentences), 1):
        if so_on:
            for m in so_hits(s):
                out.append((i, "so", "...%s..." % s[max(0, m.start() - 30):m.end() + 25].strip(), s))
        for kind, det in found.get(i, []):
            out.append((i, kind, det, s))
    return out


def summary_line(cfg=None):
    on = [n for n in NAMES if enabled(n, cfg)]
    return "author standards on: %s" % (", ".join("%s %s" % (LABEL[n], n) for n in on) or "none")


# ---- turning standards on ----------------------------------------------------------
def config_paths():
    """This lit skill's field-config and the draft sibling's copy (check_drift
    requires the two to agree), the second only when it exists."""
    paths = [_fieldconfig.CONFIG]
    draft = cp.as_str(_fieldconfig.raw().get("draft_instance"))
    if draft:
        p = os.path.normpath(os.path.join(SKILL, "..", draft, "references", "field-config.yaml"))
        if os.path.isfile(p):
            paths.append(p)
    return paths


TOP_KEY = re.compile(r"^[a-z][a-z0-9_\-]*:")      # a key at column 0, as _cfgparse reads it


def write_list(path, names):
    """Replace the author_standards list of one field-config: every item up to the next
    key goes (blank lines and comments between items stay), then the file is read back.
    A config stamped before 1.7.0 gets the block, and max_commas, appended."""
    with open(path, encoding="utf-8-sig") as fh:
        lines = fh.read().split("\n")
    block = ["author_standards:"] + ["  - %s" % n for n in names]
    out, i, done = [], 0, False
    while i < len(lines):
        if re.match(r"^author_standards:", lines[i]):
            out += block
            i += 1
            while i < len(lines) and not TOP_KEY.match(lines[i]):
                if not re.match(r"^\s+-\s", lines[i]):
                    out.append(lines[i])
                i += 1
            done = True
            continue
        out.append(lines[i])
        i += 1
    if not done:
        while out and not out[-1].strip():
            out.pop()
        out += ["", "# Author standards (1.7.0): the -lit skill's register.md §9; author_std.py --list"] + block
    if not any(re.match(r"^max_commas:", x) for x in out):
        out.append("max_commas: auto")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(out).rstrip("\n") + "\n")
    back = listed(cp.parse(path))
    if back != list(names):
        sys.exit("%s: author_standards reads back as %s, not %s -- fix the block by hand"
                 % (path, back or "(none)", list(names) or "(none)"))


def set_standards(arg):
    names = [] if arg.strip().lower() in ("", "none", "off") else \
        [x.strip().lower().replace("-", "_") for x in arg.split(",") if x.strip()]
    bad = [n for n in names if n not in NAMES]
    if bad:
        sys.exit("not a standard: %s (known: %s)" % (", ".join(bad), ", ".join(NAMES)))
    names = [n for n in NAMES if n in names]          # the documented order, no repeats
    for p in config_paths():
        write_list(p, names)
        print("wrote %s: author_standards = %s" % (p, ", ".join(names) or "(none)"))
    if {"so_connective", "comma_insertions"} & set(names) and not measured():
        print("next: py -3 scripts/author_std.py --measure   (this field's counts; max_commas: auto)")


# ---- measurement -------------------------------------------------------------------
SO_FAMILY = [                                   # the first two are A1's own patterns
    ("clause-joining ', so'", SO_JOIN.pattern, False),
    ("'and so' (as A1 reads it)", SO_AND.pattern, False),
    ("thus", r"\bthus\b", True),
    ("therefore", r"\btherefore\b", True),
    ("as a result", r"\bas a result\b", True),
    ("'so that' (purpose)", r"\bso that\b", True),
]


def _q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * (len(xs) - 1) + 0.5))] if xs else 0


def measure():
    import measure_register as mr
    import commas
    from textseg import split_sentences, clean_prose
    texts = {}
    for k in mr.load_scope("style"):
        p = os.path.join(mr.CORPUS, k + ".txt")
        if os.path.exists(p):
            with open(p, encoding="utf-8", errors="replace") as fh:
                texts[k] = clean_prose(fh.read())
    words = sum(len(t.split()) for t in texts.values())
    if not words:
        sys.exit("no style-safe text to measure -- build Tier 0-1 first (corpus_meta.yaml)")
    so, n_comma, split_n, split_papers, initial = {}, [], 0, 0, [0, 0]
    for label, rx, ci in SO_FAMILY:
        r = re.compile(rx, re.I if ci else 0)
        hits = [len(r.findall(t)) for t in texts.values()]
        so[label] = {"papers": sum(1 for h in hits if h), "hits": sum(hits),
                     "per10k": round(sum(hits) / words * 10000, 2)}
    for t in texts.values():
        sents = split_sentences(t)
        k_init = sum(1 for s in sents if SO_INITIAL.match(s))
        initial[0] += k_init
        initial[1] += bool(k_init)
        k_split = 0
        for s in sents:
            if len(s.split()) < 10:
                continue
            # citations are masked on the manuscript side (commas.normalize): mask them here too
            s = mr.BRACKET.sub(" CITE ", mr.PAREN.sub(" CITE ", s))
            n_comma.append(s.count(","))
            k_split += len(commas.splits(s))
        split_n += k_split
        split_papers += bool(k_split)
    so["sentence-initial 'So'"] = {"papers": initial[1], "hits": initial[0],
                                   "per10k": round(initial[0] / words * 10000, 2)}
    p90 = _q(n_comma, 0.90)
    out = {
        "measured": datetime.date.today().isoformat(),
        "scope": "style_safe", "papers": len(texts), "words": words,
        "sentences_10plus": len(n_comma),
        "commas_p50": _q(n_comma, 0.50), "commas_p75": _q(n_comma, 0.75),
        "commas_p90": p90, "commas_p95": _q(n_comma, 0.95),
        "share_at_or_over_p90": round(sum(1 for c in n_comma if c >= p90) / max(1, len(n_comma)), 3),
        "split_per_1000_sentences": round(split_n / max(1, len(n_comma)) * 1000, 1),
        "split_papers": split_papers,
        "so_family": so,
    }
    with open(MEASURED, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, indent=1)
    print("style-safe corpus: %d papers, %s words, %s sentences of 10+ words (%s)"
          % (len(texts), format(words, ","), format(len(n_comma), ","), out["measured"]))
    print("\nA1 so and its alternatives")
    print("| form | papers | per 10k words |\n|---|---|---|")
    for label, v in so.items():
        print("| %s | %d | %.2f |" % (label, v["papers"], v["per10k"]))
    print("\nA2 commas")
    print("| measure | corpus |\n|---|---|")
    print("| commas per sentence | P50 %d · P75 %d · P90 **%d** · P95 %d |"
          % (out["commas_p50"], out["commas_p75"], p90, out["commas_p95"]))
    print("| sentences with >= P90 commas | %.1f%% |" % (100 * out["share_at_or_over_p90"]))
    print("| subject and verb split by a comma insertion | %.1f per 1,000 sentences · %d of %d papers |"
          % (out["split_per_1000_sentences"], split_papers, len(texts)))
    print("\nwritten: %s (max_commas: auto now reads commas_p90 = %d)" % (os.path.relpath(MEASURED, SKILL), p90))


# ---- selftest ----------------------------------------------------------------------
def _selftest():
    bad = 0

    def ok(name, cond):
        nonlocal bad
        bad += not cond
        print("%s  %s" % ("ok  " if cond else "FAIL", name))

    off, on = {}, {"author_standards": ["so_connective", "Comma-Insertions", "typo_name"]}
    ok("every standard is off when field-config lists none", not any(enabled(n, off) for n in NAMES))
    ok("listed names are case- and hyphen-insensitive", enabled("comma_insertions", on))
    ok("an unknown name is reported, never silently ignored", unknown(on) == ["typo_name"])
    ok("max_commas: a number in field-config wins", max_commas({"max_commas": "5"}, {})[0] == 5)
    ok("max_commas: auto reads the measured corpus P90", max_commas({}, {"commas_p90": 3})[0] == 3)
    ok("max_commas: auto before --measure is no ceiling, never another corpus's number",
       max_commas({"max_commas": "auto"}, {})[0] is None)
    so_yes = ["The rule binds, so firms hire more.", "Prices rose; so firms cut output.",
              "Prices rose, and so firms cut output.", "So the effect is larger for small firms."]
    so_no = ["We weight firms so that each year counts once.", "Few studies do so.",
             "The so-called output gap widened.", "Taxes, fees, and so on rose.",
             "So far, no study has measured it.", "The effect is so large that it dominates.",
             "Prices fell, and so far no study has measured it.", "Output rose, and so much of it was sold.",
             "Output rose and so did prices.", "Output rose, so did prices."]
    ok("A1 finds the clause-joining (, or ;), 'and so' and sentence-initial forms",
       all(so_hits(s) for s in so_yes))
    ok("A1 leaves purpose, 'do so', 'so-called', 'and so on / far / much', degree 'so' and "
       "'so did' (= also) alone", not any(so_hits(s) for s in so_no))
    split = lambda t: [x for x in re.split(r"(?<=\.)\s+(?=[A-Z])", t) if x]   # noqa: E731
    para = "The rule binds, so firms hire more. The remaining controls, $X$ and $W$, are as before."
    both = {"author_standards": ["so_connective", "comma_insertions"]}
    ok("review_items is empty when no standard is on", review_items(para, split, off) == [])
    kinds = {k for _, k, _, _ in review_items(para, split, both)}
    ok("review_items lists so and split when both are on", kinds == {"so", "split"})
    ok("review_items numbers sentences as para_check does (a 2-word sentence gets none)",
       [i for i, _, _, _ in review_items("As follows. " + para, split, both)] == [1, 2])
    print("selftest: %s" % ("all passed" if not bad else "%d failed" % bad))
    return bad == 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    a = sys.argv[1:]
    if a and a[0] == "--selftest":
        sys.exit(0 if _selftest() else 1)
    if a and a[0] == "--measure":
        measure()
        sys.exit(0)
    if a and a[0] == "--set":
        if len(a) < 2:
            sys.exit("--set takes a comma-separated list of standards, or none")
        set_standards(a[1])
        sys.exit(0)
    if a and a[0] == "--list":
        for n, lab, desc in STANDARDS:
            print("%-3s %-20s %-3s  %s" % (lab, n, "ON" if enabled(n) else "off", desc))
        mc, src = max_commas()
        print("max_commas: %s (%s)" % ("none" if mc is None else mc, src))
        for u in unknown():
            print("WARNING: field-config author_standards lists %r, which is not a standard" % u)
        sys.exit(1 if unknown() else 0)
    if not a:
        sys.exit(__doc__)
    from textseg import split_sentences
    rows = review_items(" ".join(a), split_sentences)
    print(summary_line())
    for i, kind, det, s in rows:
        print("S%d [%s] %s   | %s" % (i, kind, det, s[:110]))
    print("%d item(s) (author standard, not a corpus norm)" % len(rows))
