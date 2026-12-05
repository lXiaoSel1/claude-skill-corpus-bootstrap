#!/usr/bin/env python3
"""corpus-bootstrap factory self-test (added 2026-10-07).

Part 1 — unit checks for every 2026-10-07 fix, run against the TEMPLATE
scripts (no stamping needed).
Part 2 — integration: stamp a throwaway instance into a temp directory,
generate a 4-PDF fixture corpus with PLANTED defects, run Tier 0-1, and
assert each defect is caught:
    A  author-year paper: curly apostrophe "workers’ compensation", a phrase
       wrapped across a line, a reference list that also mentions the term
    B  numeric/superscript health paper: "reform.12,13 However, ..."
    C  image-only "scan" (no text layer)          -> must NOT be style-safe
    D  one-paragraph agency brief                  -> flagged SHORT
Part 3 — one-step onboarding, then every <field>-polish script (1.2.0).
Part 4 — Tier 4's writing canon: canon_ingest.py, check_canon_quotes.py and
the draft check_drift canon lines (1.3.0).
Part 5 — the inputs that broke 1.3.0 (1.3.1).
Part 6 — 1.4.0: parent text kept apart, the polish workflow's fixes, and the
draft and lit scripts nothing tested before.
Exit 0 only if every check passes. Writes nothing outside the temp dir.

    py -3 tests/run_selftest.py [--keep]
"""
import glob
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

# the in-process imports below load template modules; without this they
# leave __pycache__ folders in templates/ ("writes nothing outside the temp dir")
sys.dont_write_bytecode = True
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
FACTORY = os.path.dirname(HERE)
T_LIT = os.path.join(FACTORY, "templates", "lit", "scripts")
T_DRAFT = os.path.join(FACTORY, "templates", "draft")
PY = sys.executable

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print("  %s %-62s %s" % ("PASS" if ok else "FAIL", name, detail))


def fresh_import(name, path):
    if path not in sys.path:
        sys.path.insert(0, path)
    if name in sys.modules:
        del sys.modules[name]
    return importlib.import_module(name)


# ---------------------------------------------------------------- part 1
def unit_tests(tmp):
    print("part 1: unit checks against the templates")
    cp = fresh_import("_cfgparse", T_LIT)
    y = os.path.join(tmp, "cfg.yaml")
    with open(y, "w", encoding="utf-8") as fh:
        fh.write("a: [x, 'y, z', \"w\"]  # flow\n"
                 "b: 'Key\\s*words'  # comment\n"
                 "c:\n  - AGENCY2023  # report\n  - 'it''s'\n"
                 "d:\n# 中文注释\ne: plain # tail\n")
    d = cp.parse(y)
    check("config: quotes/comments/flow lists parsed",
          d == {"a": ["x", "y, z", "w"], "b": "Key\\s*words",
                "c": ["AGENCY2023", "it's"], "d": None, "e": "plain"}, str(d)[:60])
    check("config: quoted regex matches (a mathematics instance's dead markers)",
          re.search(d["b"], "Key words: workers' compensation") is not None)
    same = open(os.path.join(T_LIT, "_cfgparse.py"), encoding="utf-8").read() == \
        open(os.path.join(T_DRAFT, "pipeline", "_cfgparse.py"), encoding="utf-8").read()
    check("config: _cfgparse identical in lit and draft templates", same)

    ts = fresh_import("textseg", T_LIT)
    r = subprocess.run([PY, "-B", os.path.join(T_LIT, "textseg.py")],
                       capture_output=True, text=True)
    check("textseg built-in selftest", r.returncode == 0, r.stdout.strip()[:60])
    s = ts.split_sentences("Costs fell after the reform.12,13 However, use rose. "
                           "Claims declined.4 Moreover, denials grew.")
    check("superscript citations end sentences (4 sentences)", len(s) == 4, str(len(s)))
    check("decimal is not a citation ('0.05 The')",
          len(ts.split_sentences("The effect is significant at 0.05 The rest.")) == 1)
    c = ts.clean_prose("Body.\n" * 8 + "Table 2. Stats\nRESULTS\nTail body.\n"
                       "References\nSmith J. Workers compensation. 2019;12:3.")
    check("clean_prose drops captions, abstract labels, reference list",
          "Table 2" not in c and "RESULTS" not in c and "Smith J." not in c
          and "Tail body" in c)
    c2 = ts.clean_prose("Body.\n" * 8 + "RE F ER EN CES\nSmith J. Workers compensation. 2019;12:3.")
    check("clean_prose cuts a letter-spaced 'RE F ER EN CES' list", "Smith J." not in c2)
    col = "the workers in this sample were followed for %d months and"
    inter = "\n".join((col % i) + "\n" for i in range(150))              # mid-sentence line + blank
    normal = "\n".join((col % i) + ("." if i % 8 == 7 else "") + ("\n" if i % 8 == 7 else "")
                       for i in range(150))                              # blanks only after a stop
    caps = "\n".join("Analysis based on sample data provided by carriers %d\n" % i for i in range(150))
    ri, rn, rc = (ts.interleave_ratio(x)[0] for x in (inter, normal, caps))
    check("interleave_ratio: interleaved >= MIN; ordinary prose and captions+blank stay low",
          ri >= ts.INTERLEAVE_MIN and rn < 0.20 and rc < 0.20, "%.2f / %.2f / %.2f" % (ri, rn, rc))
    c3 = ts.clean_prose("Body.\n" * 20 + "References\nSmith J. 2019.\nTable 1. Stats\n"
                        "Appendix A\nAppendix prose stays here.")
    check("clean_prose cuts only the reference BLOCK (tables/appendix after it)",
          "Smith J." not in c3 and "Appendix prose stays here." in c3)
    ctrl = [os.path.relpath(p, FACTORY) for p in glob.glob(os.path.join(FACTORY, "templates", "**", "*.py"),
                                                             recursive=True)
            if any(ord(ch) < 32 and ch not in "\n\t\r" for ch in open(p, encoding="utf-8").read())]
    check("no control characters in any template script (a '\\b' became U+0008 twice)",
          not ctrl, ", ".join(ctrl))
    check("two-letter capital acronyms are content words",
          ts.stem("wc") in ts.content("WC claims rose"))

    sys.path.insert(0, os.path.join(T_DRAFT, "pipeline"))
    fs_src = open(os.path.join(T_DRAFT, "scripts", "_fieldstyle.py"),
                  encoding="utf-8").read()
    ay = re.search(r'AUTHOR_YEAR = \((.*?)\)\n', fs_src, re.S).group(1)
    num = re.search(r'NUMERIC = \((.*?)\)\n', fs_src, re.S).group(1)
    AY = re.compile(eval("(" + ay + ")"))
    NUM = re.compile(eval("(" + num + ")"))
    check("ownership: parenthetical author-year", bool(AY.search("(Smith and Jones, 2019)")))
    check("ownership: narrative author-year", bool(AY.search("Smith et al. (2019) show")))
    check("ownership: flattened superscript", bool(NUM.search("costs rose.12,13 However")))
    check("ownership: bracket numeric", bool(NUM.search("as shown [3, 5-7].")))
    check("ownership: 'COVID-19' is not a citation", not NUM.search("COVID-19 claims"))

    at = fresh_import("attest", T_LIT)
    fam = lambda term: [p for p, lab in at.variants(term) if lab.startswith("suffix")]
    need = fam("clinical need")
    check("attest: 'clinical need' gets no suffix family (was 'clinical ne' -> Neuropsychologist)",
          not need and not any(re.search(p, "Clinical Neuropsychologist", re.I)
                               for p, _ in at.variants("clinical need")), str(need))
    check("attest: short last-word stems refused, real ones kept",
          not fam("funding rates") and fam("medical bills") and fam("monotonically")
          and not fam("costs"), "")

    ms = open(os.path.join(T_DRAFT, "scripts", "measure_structure.py"),
              encoding="utf-8").read()
    check("measure_structure: no control characters",
          not any(ord(ch) < 32 and ch not in "\n\t" for ch in ms))
    eq = re.search(r'EQ_LABEL = re\.compile\((r".*?")\)\n', ms).group(1)
    EQ = re.compile(eval(eq))
    check("equation proxy ignores '(2019)', keeps '(2.4)'",
          not EQ.findall("Smith (2019) and (2019a)") and EQ.findall("in (2.4)") == ["2.4"])

    a1 = open(os.path.join(T_DRAFT, "pipeline", "a1_headings.py"), encoding="utf-8").read()
    gs = re.search(r"GENERIC_SECTION = re\.compile\(\n(.*?), re\.I\)", a1, re.S).group(1)
    G = re.compile(eval("(" + gs + ")"), re.I)
    check("IMRaD: 'Methods', 'Results', 'Study population and data' recognised",
          all(G.match(x) for x in ("Methods", "RESULTS", "Study population and data"))
          and not G.match("We find that"))

    mv = fresh_import("measure_verbs", os.path.join(T_DRAFT, "scripts"))
    ctx = [mv.context(x) for x in ("the number of ", "these ", "we ", "Smith (2019) ",
                                   "jones et al.12 ", "costs.12,13 ", "medical ",
                                   "workers' compensation ")]
    check("verb ladder: noun/verb context cues ('medical ' is no citation cue)",
          ctx == ["noun", "noun", "verb", "verb", "verb", "verb", None, None], str(ctx))
    qm = re.search(r'Q_MARKERS = re\.compile\(\n(.*?), re\.I\)', ms, re.S).group(1)
    Q = re.compile(eval("(" + qm + ")"), re.I)
    flat = lambda s: re.sub(r"\s+", " ", s)
    aims = ["Therefore, the purpose of this\nstudy was to review the literature",
            "The current study aimed to determine the factors",
            "This population-based cohort study evaluates utilization",
            "Study objectives were to: (1) describe",
            "In this paper, we ask whether"]
    check("structure layer B: IMRaD aim statements are question markers (after unwrap)",
          all(Q.search(flat(a)) for a in aims) and not Q.search("Costs rose after 2010."),
          str([bool(Q.search(flat(a))) for a in aims]))
    check("verb ladder: HOMOGRAPH needs both share and count",
          mv.homograph(92, 8) and not mv.homograph(6, 6) and not mv.homograph(40, 60))


# ---------------------------------------------------------------- part 2
# Every fixture contains "fi" words: synthetic text with none would trip the
# ligature-damage test (>2000 words, zero fi) -- real papers never lack them.
# PDF fixtures use the Base-14 Helvetica font, which cannot encode U+2019: the
# curly-apostrophe case is tested with a .txt fixture (E) ingested through the
# --map copied-text path -- the same path entries without a PDF use.
_PARA_A = ("Prior work studies how insurers manage medical care after a work injury "
           "(Smith and Jones, 2019). However, medical spending rises with benefit "
           "generosity. Moreover, the effect is larger for back injuries. Thus the "
           "design of the benefit schedule matters for costs. ")
_PARA_R = ("Results show that utilization increases after the reform. Consistent with "
           "prior evidence, costs rise in the treated states. The estimate is precise "
           "and stable across specifications. ")
FIX_A = ("Introduction\n\n" + _PARA_A * 30 + "\n\nResults\n\n" + _PARA_R * 40
         + "\n\nReferences\n\nSmith A, Jones B (2019) Workers' compensation and medical"
         " care. J Health Econ 12:3-4.\n")
_PARA_B = ("Medical costs fell after the reform.12,13 However, utilization rose in "
           "some groups of injured workers.4 Moreover, denial rates increased in the "
           "second year.5 Treatment delays were common among older claimants, the "
           "first finding.6 ")
FIX_B = ("Background\n\n" + _PARA_B * 35 + "\n\nMethods\n\n"
         + ("We linked claims to medical bills from the state agency.7 The sample "
            "included injured workers with accepted claims. Outcomes were measured "
            "at 12 months after the injury. ") * 35
         + "\n\nReferences\n\n1. Lee K. Workers compensation reform. AJIM. 2019;12:3-4.\n")
FIX_D = "Agency brief. Workers compensation medical benefits grew 2.3% in 2024.\n"
FIX_E = ("Workers’ compensation insurers pay for medical care after a work injury, "
         "and the workers’ compensation\nsystem shifts costs when claims are denied; "
         "we find significant effects. "
         * 120 + "\n\nReferences\n\nDoe J. Workers’ compensation costs. AJIM. 2020.\n")


def make_pdf(path, text, scan=False):
    import fitz
    doc = fitz.open()
    pages = [text[i:i + 2200] for i in range(0, len(text), 2200)] or [""]
    for chunk in pages:
        page = doc.new_page()
        if scan:
            page.draw_rect(fitz.Rect(50, 50, 500, 700), color=(0, 0, 0), fill=(0.8, 0.8, 0.8))
        else:
            page.insert_textbox(fitz.Rect(50, 50, 550, 800), chunk, fontsize=9,
                                fontname="helv")
    if scan:
        for _ in range(3):
            p = doc.new_page()
            p.draw_rect(fitz.Rect(50, 50, 500, 700), color=(0, 0, 0), fill=(0.7, 0.7, 0.7))
    doc.save(path)


def run(args, **kw):
    r = subprocess.run([PY, "-B"] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", **kw)
    return r.returncode, r.stdout + r.stderr


def integration(tmp):
    print("\npart 2: stamp -> Tier 0-1 on a fixture corpus with planted defects")
    skills = os.path.join(tmp, "skills")
    os.makedirs(skills)
    rc, out = run([os.path.join(FACTORY, "scripts", "stamp.py"), "fixture",
                   "--citation-style", "mixed", "--keywords", "workers' compensation",
                   "--dest", skills])
    check("stamp into a foreign --dest", rc == 0, out.strip().splitlines()[0][:50] if out else "")
    lit = os.path.join(skills, "fixture-lit")
    draft = os.path.join(skills, "fixture-draft")

    a1 = fresh_import("a1_headings", os.path.join(draft, "pipeline"))
    body = "This sentence is ordinary running prose and it ends with a period."
    fx = ["A Title", "", "1 | INTRODUCTION", body, "", "2 | M E TH O D S", body, "",
          "M ETHODS", "In-Depth Interviews", body, "",
          "Part I: Group Health and Employer Insurance: Parallel Health Care Reimbursement",
          body, "", "DATA AND METHODS", body, "", "3", "| RESULTS", body,
          "", "V Survey Evidence", body, "", "5", "", "Estimation", "", body,
          "", "Description of the Plan Members’", body,
          "", "I was told that the program changed", body,
          "", "30.9", "Male", "41 008"]
    got = {c["line"]: c["verbatim"] for c in a1.extract(fx)[0]}
    check("A1: 'V Survey Evidence' (roman, no period); 'I was told ...' is not a heading",
          got.get(23) == "V Survey Evidence" and 35 not in got, "%s / %s" % (got.get(23), got.get(35)))
    check("A1: '5' / '' / 'Estimation' / '' -> '5 Estimation'; table cell '30.9' / 'Male' is not",
          got.get(28) == "5 Estimation" and 39 not in got, "%s / %s" % (got.get(28), got.get(39)))
    check("A1: curly apostrophe in a bare heading", got.get(32, "").startswith("Description of"),
          str(got.get(32)))
    hw0 = a1.HEADWORDS
    a1.HEADWORDS = re.compile(r"\b(literature|hypothes)", re.I)
    ok1 = a1.numbered_ok("Prior literature and hypothesis development")
    ok2 = a1.numbered_ok("Prior to 2006 the plans were not required to fund")
    a1.HEADWORDS = hw0
    check("A1 (1.6.1): 'Prior literature and ...' with a headword is a heading; 'Prior to ... were' is not",
          ok1[0] and not ok2[0], "%s / %s" % (ok1, ok2))

    # stage_b_slice.front_end on four real layouts (a copy of the draft with a
    # taxonomy, so the slicer can be imported; _jobs must be re-imported there)
    d2 = os.path.join(skills, "fixture-draft-slice")
    shutil.copytree(draft, d2)
    p = os.path.join(d2, "references", "field-config.yaml")
    t = open(p, encoding="utf-8").read()
    t = t.replace("\njobs:\n", "\njobs:\n  - abstract\n  - introduction\n  - methods\n", 1)
    t = t.replace("\npositional_jobs:\n", "\npositional_jobs:\n  - abstract\n  - introduction\n", 1)
    t = t.replace("\nabstract_end_markers:\n", "\nabstract_end_markers:\n"
                  + r"  - '^\s*key\s*words?\b'" + "\n" + r"  - '^\s*\S+@\S+\.[a-z]{2,}\s*$'" + "\n"
                  + r"  - '^\s*this\s+is\s+an\s+open[- ]access\s+article'" + "\n", 1)
    open(p, "w", encoding="utf-8").write(t)
    for mod in ("_jobs", "_cfgparse"):
        sys.modules.pop(mod, None)
    sb = fresh_import("stage_b_slice", os.path.join(d2, "pipeline"))
    sent = "The injured workers in this cohort had longer claims than expected and"
    p79 = ["Background: " + sent] + [sent] * 9 + ["", "T", "", "he Academy produces estimates", sent]
    p26 = ["Abstract Purpose " + sent] + [sent] * 5 + ["J. Q. Public", "Example State University",
           "", "costs were modeled using linear regression. Results " + sent, sent,
           "Keywords Injury severity", "Introduction"]
    para = "Injured workers were more likely than noninjured workers to be treated. " * 4
    p70 = ["Abstract", "Objectives", sent, "Results", sent, "Conclusions", para, "Occupational " + para]
    p69 = ["Abstract", "Objectives", sent * 3, "Results", sent * 3, "Conclusions", "", para, "Intro " + para]
    ends = (sb.front_end(p79, 1, len(p79)), sb.front_end(p26, 1, len(p26)),
            sb.front_end(p70, 1, len(p70)), sb.front_end(p69, 1, len(p69)))
    check("slicer: abstract ends before the drop-cap intro (P79), runs through an affiliation "
          "break to Keywords (P26), ends after the Conclusions paragraph (P70, P69)",
          ends == (10, 11, 7, 8), str(ends))
    p02 = (["Abstract Purpose " + sent] + [sent] * 5
           + ["& Pat B. Author", "pat.author@example.edu", "1", "",
              "Institute for Example Studies, Springfield", "",
              "and claim related factors were supported by some evidence.", "Keywords Disability"])
    p69b = ["Abstract", "Objectives:", "", sent * 3, "", "Results:", "", sent * 3, "",
            "Conclusions:", "", para, "", "Intro " + para]
    nber = (["ABSTRACT", ""] + [sent] * 6 + ["", "Alex Example", "Department of Economics",
            "and NBER", "alex.example@example.edu", "", "Public insurance programs are widespread.",
            "insurance programs are ubiquitous in most developed economies today"])
    ends2 = (sb.front_end(p02, 1, len(p02)), sb.front_end(p69b, 1, len(p69b)),
             sb.front_end(nber, 1, len(nber)))
    check("slicer: e-mail interruption resumes to Keywords (P02); label+blank waits for its "
          "paragraph (P69); NBER abstract stops before the author block",
          ends2 == (13, 12, 8), str(ends2))
    js = ["The Economic Function of Underfunded Pension Plans Author(s): R. A. Ippolito Source: The Journal "
          "of Law & Economics, Vol. 28 Stable URL: https://www.jstor.org/stable/725361",
          "JSTOR is a not-for-profit service that helps scholars, researchers, and students discover, use, and "
          "build upon a wide range of content in a trusted digital archive. We use information technology.",
          "This content downloaded from 155.247.165.86 on Tue, 07 Apr 2026 20:23:24 UTC", "",
          "THE ECONOMIC FUNCTION OF UNDERFUNDED PENSION PLANS", "RICHARD A. IPPOLITO",
          "THIS paper is about a holdup problem and the firm's attempt to bond itself against it. " + sent * 2,
          "I. INTRODUCTION", para]
    spj = sb.front_span(js, 8)
    check("slicer (1.6.1): a JSTOR cover page is banner matter; the abstract is the paper's lead paragraph",
          spj is not None and spj[0] == 7, str(spj))
    lg = ["A Title Of The Paper", "ABSTRACT", sent * 6, "", "IN THE THREE DECADES SINCE " + para, para,
          "This Paper's Contribution", para, "2 Methods", para]
    cg = {"G": {"candidates": [{"line": 2, "verbatim": "ABSTRACT", "level": 1},
                               {"line": 7, "verbatim": "This Paper's Contribution", "level": 2},
                               {"line": 9, "verbatim": "2 Methods", "level": 1}], "ref_cutoff": 10}}
    og = sb.blocks_for("G", lg, cg, {("G", 2): ["abstract"], ("G", 7): ["introduction"], ("G", 9): ["methods"]})
    intro = og.get("introduction", [])
    check("slicer (1.6.1): unclaimed prose between a trimmed abstract and a later introduction heading opens "
          "the introduction", len(intro) == 2 and intro[0][1] == 6 and intro[0][2].startswith("[POSITIONAL")
          and intro[1][0] == 7 and og["abstract"][0][1] < intro[0][0], str(dict(og)))
    lk = ["A Title Of The Paper", "Abstract", sent * 6, "", "Introduction text " + para, para,
          "2 Methods", para, para]
    ck = {"K": {"candidates": [{"line": 7, "verbatim": "2 Methods", "level": 1}], "ref_cutoff": 9}}
    ak = {("K", 7): ["methods"]}
    skip0 = sb.SKIP
    sb.SKIP = {}
    o0 = sb.blocks_for("K", lk, json.loads(json.dumps(ck)), ak)
    sb.SKIP = {"abstract": {"K"}}
    o1 = sb.blocks_for("K", lk, json.loads(json.dumps(ck)), ak)
    sb.SKIP = skip0
    check("slicer (1.6.1): positional_skip drops the lost abstract but the introduction still starts after it",
          "abstract" in o0 and "abstract" not in o1 and o1.get("introduction") == o0.get("introduction")
          and o0.get("introduction") and o0["introduction"][0][0] > o0["abstract"][0][1],
          "%s / %s" % (dict(o0), dict(o1)))
    ab = ("This paper studies how pension funding rules shape the investment of sponsoring firms. " * 6).strip()
    body = "the default of a large bank changed how sponsors fund their plans and what they hold. " * 3
    sc = ["ABSTRACT", ab, "IN SEPTEMBER 2008, SHORTLY AFTER THE " + body, body, body]
    ri = ["Abstract", ab, "1. Introduction * It is well known that sponsors gain from " + body, body]
    rn = ["Abstract", ab, "Introduction of the 2006 rule raised required contributions for most sponsors.",
          "THE JOURNAL OF FINANCE", "more of the abstract follows here and ends the block."]
    e3 = (sb.front_end(sc, 1, len(sc)), sb.front_end(ri, 1, len(ri)), sb.front_end(rn, 1, len(rn)))
    check("slicer (1.6.3): a small-caps lead-in or a run-in 'Introduction' heading after the abstract opens "
          "the introduction; 'Introduction of the rule' and a capitalised running head do not",
          e3 == (2, 2, 5), str(e3))
    two = sent + " " + sent
    p08 = ["Abstract", "Objective—" + two, two, "Results—" + two, "The increases were highest.",
           "", "Author Manuscript", "", "Conclusion—Our estimates showed that low-cost claims could cost the",
           "program $150 million per year.",
           "Occupational injuries impose high costs on the US health care system and the burden falls",
           "on employers and workers alike in every state of the country today"]
    e08 = sb.front_end(p08, 1, len(p08))
    check("slicer: PMC 'Author Manuscript' break + run-in Conclusion paragraph, no Keywords (P08)",
          e08 == 10, str(e08))
    p40 = ["Abstract", "Objectives—" + two + " " + two, two, "", "Author Manuscript", "",
           "Corresponding author: Jane Doe, Example State University, Springfield.",
           "Author contributions: all authors designed the study.", "",
           "Methods—" + two, two + ".", "Results—" + two, two + ".",
           "Conclusions—Injuries severe enough to need time off raise the risk.", "",
           "Opioid deaths rose sharply in the United States over the past two decades and"]
    p05 = ["Objective: " + two, two, two, "", "W", "",
           "orkers' compensation claims rose sharply in many states over the last decade and", two,
           "This is an open-access article distributed under the terms of the license.", two]
    ends3 = (sb.front_end(p40, 1, len(p40)), sb.front_end(p05, 1, len(p05)))
    check("slicer: PMC footnote block inside the abstract resumes at `Methods—` (P40); the "
          "open-access footnote never extends an abstract into a drop-cap intro (P05)",
          ends3 == (14, 3), str(ends3))
    blk = sb.blocks_for("X", p02 + ["Background", sent], {"X": {"candidates": [],
                        "ref_cutoff": len(p02) + 2}}, {}).get("abstract")
    check("slicer: a positional abstract is not re-trimmed short (P02 fell back to L36)",
          bool(blk) and blk[0][1] == 13, str(blk and [(s, e) for s, e, _ in blk]))

    # Tier 3 verifiers on the fixture copy: a quote that spans a PDF line wrap
    # must verify; a paraphrased one must not.
    sl = os.path.join(d2, "references", "slices", "introduction")
    os.makedirs(sl, exist_ok=True)
    open(os.path.join(sl, "P01.txt"), "w", encoding="utf-8").write(
        "===== P01 | L10-20 | Introduction\nWorkers' compensation insurance pays for the medi-\n"
        "cal care of injured workers in every state.\nSecond paragraph here.\n")
    sh = os.path.join(d2, "references", "records", "_shards")
    os.makedirs(sh, exist_ok=True)
    open(os.path.join(sh, "introduction-01.md"), "w", encoding="utf-8").write(
        "### P01  introduction 1 paragraphs [titled `Introduction`]\n\n¶1 opens on what WC pays for\n"
        "> \"Workers' compensation insurance pays for the medi- cal care of injured workers in every state.\"\n"
        "1 sentences\n")
    rc, out = run([os.path.join(d2, "pipeline", "verify_shards.py")])
    check("verify_shards: a quote spanning a line wrap verifies (fingerprint match)",
          rc == 0 and "ok" in out, out.strip().splitlines()[0][:60] if out else "")
    sec = os.path.join(d2, "references", "sections", "introduction")
    os.makedirs(sec, exist_ok=True)
    good = ('### Version 1 · Name the payer\nPattern        `<x>`\n'
            'Example        "Workers\' compensation insurance pays for the medi- cal care of injured\n'
            '               workers in every state."   — P01 ¶1\n'
            'Use it when    a\nNot this when  b\n')
    open(os.path.join(sec, "introduction.md"), "w", encoding="utf-8").write(good)
    rc1, out1 = run([os.path.join(d2, "pipeline", "verify_versions.py")])
    open(os.path.join(sec, "introduction.md"), "w", encoding="utf-8").write(
        good.replace("pays for the medi- cal care of", "covers the medical treatment of"))
    rc2, out2 = run([os.path.join(d2, "pipeline", "verify_versions.py")])
    check("verify_versions: verbatim Example passes, a paraphrased one is MISSING",
          rc1 == 0 and rc2 == 1 and "MISSING" in out2, "%s / %s" % (rc1, rc2))
    check("A1: PyMuPDF layout '3' then '| RESULTS' -> '3 RESULTS'",
          got.get(20) == "3 RESULTS", str(got.get(20)))
    check("A1: Wiley '1 | INTRODUCTION' numbering", got.get(3) == "1 INTRODUCTION", str(got.get(3)))
    check("A1: letter-spaced caps collapse ('M E TH O D S', 'M ETHODS')",
          got.get(6) == "2 METHODS" and got.get(9) == "METHODS", "%s / %s" % (got.get(6), got.get(9)))
    check("A1: 'Part I: <11-word title>' is a chapter",
          str(got.get(13, "")).startswith("Part I Group Health"), str(got.get(13)))
    check("A1: 'DATA AND METHODS' not collapsed", got.get(16) == "DATA AND METHODS", str(got.get(16)))
    sk = open(os.path.join(lit, "SKILL.md"), encoding="utf-8").read()
    check("no unstamped tokens in lit SKILL.md", "{{" not in sk)
    check("keywords stamped into the description", "workers' compensation" in sk.split("\n")[2])
    cfg = open(os.path.join(draft, "references", "field-config.yaml"), encoding="utf-8").read()
    check("canon_dir stamped as an absolute path",
          re.search(r"^canon_dir: \S+canon-sources", cfg, re.M) is not None)
    check("prompts carry their format examples",
          os.path.exists(os.path.join(draft, "prompts", "examples",
                                      "pass2-example-introduction-04-design.md")))

    lib = os.path.join(tmp, "library", "sub")
    os.makedirs(lib)
    for name, text, scan in (("A", FIX_A, False), ("B", FIX_B, False),
                             ("C", "", True), ("D", FIX_D, False)):
        make_pdf(os.path.join(lib, name + ".pdf"), text, scan)
    with open(os.path.join(lib, "E.txt"), "w", encoding="utf-8") as fh:
        fh.write(FIX_E)
    mp = os.path.join(tmp, "keys.csv")
    with open(mp, "w", encoding="utf-8") as fh:
        fh.write("key,path,group,role\n")
        for k, f, g, r in (("P01", "A.pdf", "econ", "research"),
                           ("P02", "B.pdf", "health", "research"),
                           ("P03", "C.pdf", "health", "scan"),
                           ("R01", "D.pdf", "report", "report"),
                           ("P04", "E.txt", "health", "research")):
            fh.write("%s,%s,%s,%s\n" % (k, os.path.join(lib, f), g, r))
    rc, out = run([os.path.join(FACTORY, "scripts", "ingest.py"), lit, "--map", mp])
    check("ingest from a library folder via --map", rc == 0, "")
    src = json.load(open(os.path.join(lit, "references", "corpus_sources.json"), encoding="utf-8"))
    check("planted scan flagged SCAN", "SCAN" in src["P03"].get("flags", []),
          str(src["P03"].get("flags")))
    check("planted brief flagged SHORT", "SHORT" in src["R01"].get("flags", []))
    check("converter + version recorded", bool(src["P01"].get("converter_version")))
    rc, out = run([os.path.join(FACTORY, "scripts", "ingest.py"), lit, "--map", mp,
                   "--force", "P01", "--converter", "pymupdf"])
    src = json.load(open(os.path.join(lit, "references", "corpus_sources.json"), encoding="utf-8"))
    check("ingest --force KEY --converter pymupdf re-extracts one paper",
          rc == 0 and src["P01"].get("converter") == "pymupdf"
          and src["P02"].get("converter") == "pdftotext", out.strip()[-60:])
    # terminology_only for the report, written into BOTH configs
    for inst in (lit, draft):
        p = os.path.join(inst, "references", "field-config.yaml")
        t = open(p, encoding="utf-8").read().replace(
            "terminology_only:\n", "terminology_only:\n  - R01   # agency brief\n")
        open(p, "w", encoding="utf-8").write(t)
    rc, out = run([os.path.join(lit, "scripts", "build_corpus_meta.py")])
    check("build_corpus_meta runs", rc == 0, out.strip().splitlines()[-1][:50] if out else "")
    meta = open(os.path.join(lit, "references", "corpus_meta.yaml"), encoding="utf-8").read()
    blk = lambda k: re.search(r"- id: %s\n(.*?)(?=\n  - id:|\Z)" % k, meta, re.S).group(1)
    check("scan is NOT style-safe (was 'clean' before 2026-10-07)",
          "style_safe: false" in blk("P03") and "scan_or_empty" in blk("P03"))
    check("commented terminology_only key honoured",
          "role: terminology_reference" in blk("R01") and "style_safe: false" in blk("R01"))
    check("per-paper citation culture recorded",
          "citation_style: author-year" in blk("P01") and "citation_style: numeric" in blk("P02"),
          "")
    check("copied-text entry ingested (no-PDF path)",
          src.get("P04", {}).get("converter") == "copied-text")
    rc, out = run([os.path.join(lit, "scripts", "attest.py"), "--json", "workers' compensation"])
    a = json.loads(out[out.find("["):]) if "[" in out else [{}]
    check("attest: straight apostrophe finds curly + wrapped phrase (240 in E)",
          a[0].get("per_paper", {}).get("P04", 0) == 240,
          "P04 hits=%s" % a[0].get("per_paper", {}).get("P04"))
    rc, out2 = run([os.path.join(lit, "scripts", "attest.py"), "--json", "--include-refs",
                    "workers' compensation"])
    b = json.loads(out2[out2.find("["):]) if "[" in out2 else [{}]
    check("attest: reference-list hits excluded by default",
          b[0].get("hits", 0) > a[0].get("hits", 0),
          "%s vs %s" % (a[0].get("hits"), b[0].get("hits")))
    for script, art in (("measure_register.py", "register-measurements.md"),
                        ("build_cohesion_norms.py", "cohesion-measurements.md")):
        rc, out = run([os.path.join(FACTORY, "scripts", "capture.py"), lit, script, art])
        check("Tier 1: %s runs" % script, rc == 0, out.strip()[-50:])
    rc, out = run([os.path.join(lit, "scripts", "build_transitions.py")])
    check("Tier 1: build_transitions runs", rc == 0)
    norms = json.load(open(os.path.join(lit, "references", "cohesion-norms.json"), encoding="utf-8"))
    check("norms record the configured paragraph threshold",
          norms["thresholds"]["para_min_chars"] == 150)
    # check_drift: built_tiers=[0] with null registry -> must FAIL (null is not a pass)
    reg_p = os.path.join(lit, "references", "registry.json")
    reg = json.load(open(reg_p, encoding="utf-8"))
    reg["built_tiers"] = [0]
    json.dump(reg, open(reg_p, "w", encoding="utf-8"), indent=1)
    rc, out = run([os.path.join(lit, "scripts", "check_drift.py")])
    check("check_drift FAILS while tier-0 registry values are null", rc != 0)
    m = re.search(r"files: (\d+).*?distinct: (\d+).*?terminology_safe: (\d+).*?style_safe: (\d+)",
                  meta, re.S)
    reg["corpus"].update(files=int(m.group(1)), distinct=int(m.group(2)),
                         terminology_safe=int(m.group(3)), style_safe=int(m.group(4)))
    json.dump(reg, open(reg_p, "w", encoding="utf-8"), indent=1)
    rc, out = run([os.path.join(lit, "scripts", "check_drift.py")])
    check("check_drift tier 0 green once filled", rc == 0,
          out.strip().splitlines()[-1][:50])
    rc, out = run([os.path.join(draft, "scripts", "check_drift.py")])
    check("draft check_drift skeleton green", rc == 0, out.strip().splitlines()[-1][:50])
    rc, out = run([os.path.join(FACTORY, "scripts", "tier_status.py"), "fixture", "--dest", skills])
    check("tier_status with --dest: Tier 0 done, Tier 1 next",
          rc == 0 and re.search(r"\[DONE\] Tier 0 ", out) and re.search(r"\[NEXT\] Tier 1 ", out),
          out.strip()[:60])


# ---------------------------------------------------------------- part 3
# One-step onboarding and <field>-polish (1.2.0). A library of six research
# PDFs, an agency brief, a scan and a missing paper; a .bib whose entries
# reach their PDFs by every matching rule; reading notes; a manuscript that
# \input's two sections. Onboarding runs Tier 0-1 with no hand editing, then
# every polish script runs on the manuscript.
_ADJ = ["detailed", "regional", "national", "careful", "longitudinal", "matched", "pooled",
        "quarterly", "annual", "broad", "narrow", "simple"]
_TOPIC = ["medical spending", "claim duration", "return to work", "benefit generosity",
          "provider payment", "treatment delay", "claim denial", "insurer behaviour",
          "fee schedules", "wage replacement", "case management", "utilization review"]
_ORD = ["first", "second", "third", "fourth", "fifth"]


def _paper(seed, lead="", hyphen=False):
    """~1,900 words in 28 four-sentence paragraphs; distinct per seed; 'fi'
    words throughout (the ligature-damage test needs them)."""
    paras = [lead] if lead else []
    for i in range(28):
        a, t = _ADJ[(seed + i) % 12], _TOPIC[(seed * 5 + i) % 12]
        t2 = _TOPIC[(seed + 3 * i + 1) % 12]
        s = ["The %s analysis of %s finds significant effects in the %s year of the panel."
             % (a, t, _ORD[i % 5]),
             "These effects on %s are larger for back injuries than for fractures in state %d."
             % (t, seed * 31 + i),
             "Workers with longer claims file more appeals, and the %s pattern holds for %s."
             % (_ORD[(i + seed) % 5], t2),
             "Our estimate for %s is stable across the %s specifications we fit to sample %d."
             % (t2, a, i + seed)]
        if hyphen and i == 3:
            s[1] = "The occupa-\ntional injury rate rose in the %s year of the study." % _ORD[i % 5]
        paras.append(" ".join(s))
    return "\n\n".join(paras) + "\n\nReferences\n\nAuthor A (2001) A title. J Econ 1:2-3.\n"


_BIB3 = r"""@article{Smith2019,
  author = {Smith, Ann},
  title = {Injury and spending},
  year = {2019},
  journal = {J Health Econ}
}
@article{Lee2020,
  author = {Lee, Kim and Park, Joon},
  title = {Reform effects on utilization},
  year = 2020
}
@article{Garcia2018,
  author = {Garcia, Luis and Lopez, Ana and Diaz, Rosa},
  title = {Medical Spending After Workplace Injuries},
  year = {2018}
}
@article{Brown2015,
  author = {Brown, Ed},
  title = {Claims and courts},
  year = {2015},
  doi = {10.5555/brown.2015.7}
}
@techreport{Agency2021,
  author = {{State Agency}},
  title = {Medical benefits brief},
  year = {2021},
  file = {:pdfs/Agency2021.pdf:PDF}
}
@article{Scan2017,
  author = {Old, Pat},
  title = {Scanned paper},
  year = {2017},
  file = {Full Text:pdfs/Scan2017.pdf:application/pdf}
}
@article{Note2016,
  author = {Noted, Ida},
  title = {Spending after reform},
  year = {2016}
}
@article{Wu:2019,
  author = {Wu, Li},
  title = {Payment rules},
  year = {2019},
  file = {pdfs/Wu2019.pdf}
}
@article{Missing2000,
  author = {Gone, Al},
  title = {A paper nobody has},
  year = {2000}
}
"""
_INTRO3 = r"""% section header comment
Prior work studies medical care after workplace injuries \citep{Smith2019,Lee2020}. However, costs rise with benefit generosity \citep{Garcia2018}. The authors argue that claim duration matters for costs \citep{Brown2015}. Spending fell, a difference attributed to fee schedules \citep{Wu:2019}.

\citet{Smith2019} find that the occupational injury rate rose by 12 percent. % Smith2019 p.3
The agency reports that spending grew 2.3 percent \citepalias{Agency2021}. % Agency2021 p.1
"""
_RES3 = r"""% results
Spending rose after the reform \citep{Note2016,Scan2017}. The authors argue that this pattern is general \citep{Missing2000}. We find similar effects in every state.
"""
_MAIN3 = r"""\documentclass{article}
\usepackage{natbib}
\defcitealias{Agency2021}{State Agency, 2021}
\begin{document}
\section{Introduction}\label{sec:intro}
\input{sections/intro}
\section{Results}\label{sec:results}
\input{sections/results}
\bibliographystyle{plainnat}
\bibliography{refs}
\end{document}
"""
_BBL3 = r"""\begin{thebibliography}{9}
\bibitem[Smith(2019)]{Smith2019}
Smith.
\bibitem[Lee and Park(2020)]{Lee2020}
Lee.
\bibitem[Garcia et~al.(2018)Garcia, Lopez, and Diaz]{Garcia2018}
Garcia.
\bibitem[Brown(2015)]{Brown2015}
Brown.
\bibitem[{State Agency}(2021)]{Agency2021}
Agency.
\bibitem[Old(2017)]{Scan2017}
Old.
\bibitem[Noted(2016)]{Note2016}
Noted.
\bibitem[Wu(2019)]{Wu:2019}
Wu.
\bibitem[Gone(2000)]{Missing2000}
Gone.
\end{thebibliography}
"""


def onboard_polish(tmp):
    print("\npart 3: one-step onboarding -> Tier 0-1 -> every <field>-polish script")
    sc = os.path.join(FACTORY, "scripts")
    root = os.path.join(tmp, "p3")
    lib, other, notes = (os.path.join(root, "library", "pdfs"), os.path.join(root, "library", "other"),
                         os.path.join(root, "notes"))
    ms_dir = os.path.join(root, "paper")
    skills = os.path.join(root, "skills")
    for d in (lib, other, notes, os.path.join(ms_dir, "sections"), skills):
        os.makedirs(d)
    make_pdf(os.path.join(lib, "Smith2019.pdf"), _paper(1, hyphen=True))
    make_pdf(os.path.join(lib, "lee_2020_reform.pdf"), _paper(2))
    make_pdf(os.path.join(lib, "paper3.pdf"), _paper(3, lead="Medical Spending After Workplace Injuries"))
    make_pdf(os.path.join(lib, "download (1).pdf"), _paper(4, lead="https://doi.org/10.5555/brown.2015.7"))
    make_pdf(os.path.join(lib, "Agency2021.pdf"), FIX_D)
    make_pdf(os.path.join(lib, "Scan2017.pdf"), "", scan=True)
    make_pdf(os.path.join(lib, "Wu2019.pdf"), _paper(6))
    make_pdf(os.path.join(other, "n16.pdf"), _paper(5))
    with open(os.path.join(notes, "Note2016.md"), "w", encoding="utf-8") as fh:
        fh.write("---\n对应PDF: ../library/other/n16.pdf\n---\n"
                 "- \"medical spending rose sharply after the reform\" (p.4)\n")
    with open(os.path.join(root, "library", "refs.bib"), "w", encoding="utf-8") as fh:
        fh.write(_BIB3)
    shutil.copy(os.path.join(root, "library", "refs.bib"), os.path.join(ms_dir, "refs.bib"))
    for name, text in (("main.tex", _MAIN3), ("sections/intro.tex", _INTRO3),
                       ("sections/results.tex", _RES3)):
        with open(os.path.join(ms_dir, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    main_tex = os.path.join(ms_dir, "main.tex")

    ob = fresh_import("onboard", sc)
    ck = ob.corpus_keys({"abc", "ABC", "Wu:2019"})
    check("onboard: corpus keys sanitised and unique ignoring case",
          ck["Wu:2019"] == "Wu_2019" and ck["abc"].lower() != ck["ABC"].lower(), str(ck))
    e = {"fields": {"file": r":C\:\\lib\\x.pdf:PDF;Supp:sub/s.pdf:application/pdf"}, "bib": "/b/refs.bib"}
    fs = [p.replace("\\", "/") for p in ob.bib_files(e)]
    check("onboard: JabRef escaped drive + Zotero relative file fields parsed",
          len(fs) == 2 and fs[0].lower().startswith("c:") and fs[1].endswith("sub/s.pdf"), str(fs))

    lib_bib = os.path.join(root, "library", "refs.bib")
    base = [os.path.join(sc, "onboard.py"), "--manuscript", main_tex, "--library", lib,
            "--library", lib_bib, "--notes", notes, "--dest", skills]
    rc, out = run(base + ["--dry-run"])
    idx = json.load(open(os.path.join(ms_dir, ".polish", "library-index.json"), encoding="utf-8"))["keys"]
    meth = {k: v["method"] for k, v in idx.items()}
    want = {"Smith2019": "filename", "Lee2020": "author-year", "Garcia2018": "title",
            "Brown2015": "doi", "Agency2021": "bib-file", "Scan2017": "bib-file",
            "Note2016": "note", "Wu:2019": "bib-file", "Missing2000": "unmatched"}
    check("onboard --dry-run: every matching rule hit as planted (9 keys)", rc == 0 and meth == want,
          str({k: v for k, v in meth.items() if want.get(k) != v}))
    check("onboard --dry-run: stamps nothing", not os.listdir(skills))
    rc, out = run(base)
    check("onboard without --field asks for a name (exit 3)", rc == 3 and "--field" in out, str(rc))
    rc, out = run(base + ["--field", "fx3"])
    check("onboard for a new field asks for keywords (exit 3)", rc == 3, str(rc))
    rc, out = run(base + ["--field", "fx3", "--keywords", "workplace injury"])
    lit, draft, pol = (os.path.join(skills, "fx3-" + s) for s in ("lit", "draft", "polish"))
    check("onboard stamps lit, draft and polish and ingests the matched PDFs",
          rc == 0 and os.path.isdir(pol) and os.path.isfile(os.path.join(lit, "references", "corpus", "Wu_2019.txt"))
          and os.path.isfile(os.path.join(lit, "references", "corpus_meta.yaml")), out.strip()[-80:])
    inst = json.load(open(os.path.join(pol, "references", "instance.json"), encoding="utf-8"))
    check("polish instance.json names its siblings", inst.get("lit_dir") == "../fx3-lit", str(inst))
    psk = open(os.path.join(pol, "SKILL.md"), encoding="utf-8").read()
    left = [f for f in glob.glob(os.path.join(pol, "**", "*"), recursive=True)
            if os.path.isfile(f) and "{{" in open(f, encoding="utf-8", errors="replace").read()]
    check("polish SKILL.md stamped (name fx3-polish, keywords), no {{tokens}} left anywhere",
          psk.startswith("---\nname: fx3-polish\n") and "workplace injury" in psk and not left, str(left[:2]))
    cp = fresh_import("_cfgparse", os.path.join(lit, "scripts"))
    mts = [cp.parse(os.path.join(d, "references", "field-config.yaml")).get("manuscript_tex") for d in (lit, draft)]
    check("manuscript_tex written into both field-configs",
          mts == [main_tex.replace("\\", "/")] * 2, str(mts))

    rc, out = run([os.path.join(sc, "tier0_accept.py"), "fx3", "--dest", skills])
    cfg = [open(os.path.join(d, "references", "field-config.yaml"), encoding="utf-8").read() for d in (lit, draft)]
    parsed = [cp.parse(os.path.join(d, "references", "field-config.yaml")) for d in (lit, draft)]
    check("tier0_accept: scan excluded, report terminology-only, in BOTH configs",
          rc == 0 and all(p.get("excluded") == ["Scan2017"] and p.get("terminology_only") == ["Agency2021"]
                          for p in parsed), "%s %s" % (rc, [(p.get("excluded"), p.get("terminology_only")) for p in parsed]))
    reg = json.load(open(os.path.join(lit, "references", "registry.json"), encoding="utf-8"))
    check("tier0_accept: denominators filled, Tier 0 in both registries",
          reg["corpus"]["style_safe"] == 6 and 0 in reg["built_tiers"]
          and 0 in json.load(open(os.path.join(draft, "references", "registry.json"), encoding="utf-8"))["built_tiers"],
          str(reg["corpus"]))
    rc, out = run([os.path.join(sc, "tier0_accept.py"), "fx3", "--dest", skills, "--keep-config"])
    after = [open(os.path.join(d, "references", "field-config.yaml"), encoding="utf-8").read() for d in (lit, draft)]
    check("tier0_accept --keep-config is idempotent", rc == 0 and after == cfg)

    rc, out = run([os.path.join(sc, "calibrate_paragraphs.py"), "fx3", "--dest", skills])
    vals = [cp.parse(os.path.join(d, "references", "field-config.yaml")).get("para_min_chars") for d in (lit, draft)]
    check("calibrate_paragraphs: a value chosen with no paper at zero, both configs agree",
          rc == 0 and vals[0] == vals[1] and "no paper at zero" in out, "%s %s" % (vals, out.strip()[-70:]))
    rc, out = run([os.path.join(sc, "tier1_fill.py"), "fx3", "--dest", skills])
    canon = open(os.path.join(lit, "references", "cohesion-canon.md"), encoding="utf-8").read()
    check("tier1_fill: check_drift tiers 0-1 green, no TO-MEASURE left",
          rc == 0 and "TO-MEASURE" not in canon and canon.count("; parent-econ: ") == 12,
          out.strip().splitlines()[-1][:70] if out.strip() else "")
    rc2, out2 = run([os.path.join(sc, "tier1_fill.py"), "fx3", "--dest", skills])
    canon2 = open(os.path.join(lit, "references", "cohesion-canon.md"), encoding="utf-8").read()
    regmd = open(os.path.join(lit, "references", "register.md"), encoding="utf-8").read()
    check("tier1_fill re-run refills from the parent copy; one register note",
          rc2 == 0 and canon2 == canon and regmd.count("TIER 1 MEASURED") == 1)
    rc, out = run([os.path.join(lit, "scripts", "check_drift.py")])
    check("lit check_drift green at tiers 0-1", rc == 0, out.strip().splitlines()[-1][:60])
    rc, out = run([os.path.join(sc, "onboard.py"), "--finish", "--field", "fx3", "--dest", skills])
    check("onboard --finish: doctor + token estimate, asks before Tier 2-4",
          rc == 0 and "ASK THE USER" in out and "million tokens" in out, out.strip()[-60:])

    # ---- polish scripts on the onboarded manuscript ----------------------------
    ps = os.path.join(pol, "scripts")

    def prun(script, *args):
        return run([os.path.join(ps, script)] + list(args), cwd=root)
    with open(os.path.join(ms_dir, "main.bbl"), "w", encoding="utf-8") as fh:
        fh.write(_BBL3)
    os.makedirs(os.path.join(ms_dir, ".polish"), exist_ok=True)
    yml = os.path.join(ms_dir, ".polish", "polish.yaml")
    with open(yml, "w", encoding="utf-8") as fh:
        fh.write("sweep_controls:\n  - the authors argue\n  - against the backdrop\n")
    rc, out = prun("doctor.py")
    check("polish doctor: manuscript found; snapshot ready, opener check needs draft Tier 3",
          rc == 0 and re.search(r"a\s+snapshot\.py.*ready", out)
          and re.search(r"d2\s+opener_check\.py\s+needs draft Tier 3", out), out.strip()[-60:])
    rc, out = prun("snapshot.py", "base")
    check("polish snapshot: both sections saved",
          rc == 0 and os.path.isfile(os.path.join(ms_dir, ".polish", "snapshots", "base", "intro.tex")))
    rc, out = prun("snapshot.py", "base")
    check("polish snapshot refuses to overwrite", rc != 0)
    rc, out = prun("sweep.py", "intro")
    check("polish sweep: FOCUS listed; a control absent from the draft still CAUGHT",
          rc == 0 and "FOCUS intro" in out and "CAUGHT  'against the backdrop'" in out,
          out.strip()[-90:])
    with open(yml, "w", encoding="utf-8") as fh:
        fh.write("sweep_controls:\n  - the authors argue\n  - in the first year\n")
    rc, out = prun("sweep.py")
    check("polish sweep: a control the corpus attests is MISSED -> exit 1", rc == 1 and "MISSED" in out)
    os.remove(yml)
    rc, out = prun("cohesion_loop.py", "intro")
    check("polish cohesion_loop: --json digest per paragraph", rc == 0 and "joins:" in out, out.strip()[-60:])
    rc, out = prun("source_term_check.py", "Smith2019", "occupational injury")
    hits = re.search(r"Smith2019\s+occupational injury\s+(\d+)", out)
    check("polish source_term_check: a word broken at a line end matches (occupa-/tional)",
          hits and int(hits.group(1)) >= 1, hits.group(0) if hits else out[:60])
    rc, out = prun("source_term_check.py", "Missing2000", "spending")
    check("polish source_term_check: no PDF -> NO PDF TEXT, exit 1", rc == 1 and "NO PDF TEXT" in out)
    rc, out = prun("pdf_ctx.py", "Wu:2019", "fee schedules", "40")
    m = re.search(r"Wu:2019: (\d+) match", out)
    check("polish pdf_ctx: a colon key reaches its PDF", rc == 0 and m and int(m.group(1)) >= 1,
          out.strip().splitlines()[-1][:60])
    rc, out = prun("note_terms.py", "Note2016", "spending")
    check("polish note_terms: quote with its page", rc == 0 and "p.4" in out)
    rc, out = prun("scan_appositive.py", "intro")
    check("polish scan_appositive: ', a difference attributed' found",
          rc == 0 and "a difference attributed" in out)
    rc, out = prun("para_lengths.py")
    check("polish para_lengths runs (paragraphs, distribution), rules pass",
          rc == 0 and "paragraphs:" in out and "distribution" in out,
          out.strip()[:60])
    rc, out = prun("words_compare.py")
    check("polish words_compare: no slices -> skipped, not a crash", rc == 0 and "skipped" in out)
    rc, out = prun("render_section.py", "intro")
    check("polish render_section: labels from the .bbl and the alias",
          rc == 0 and "(Smith, 2019; Lee and Park, 2020)" in out and "Smith (2019) find" in out
          and "(State Agency, 2021)" in out, out[:80])
    rc, out = prun("counts.py")
    rc2, out2 = prun("counts.py")
    check("polish counts: baseline recorded, then OK", rc == 0 and rc2 == 0 and "baseline recorded" in out
          and "page_comments" in out2)
    pairs = os.path.join(root, "pairs.txt")
    with open(pairs, "w", encoding="utf-8") as fh:
        fh.write("The authors argue that claim duration matters for costs \\citep{Brown2015}\n>>>\n"
                 "\\citet{Brown2015} suggest that claim duration matters for costs\n")
    rc, out = prun("rep.py", "intro", pairs)
    intro_now = open(os.path.join(ms_dir, "sections", "intro.tex"), encoding="utf-8").read()
    check("polish rep: one exact replacement, LaTeX intact", rc == 0 and "\\citet{Brown2015} suggest" in intro_now)
    rc, out = prun("trial_diff.py", "base")
    check("polish trial_diff: numbers, comments, keys MATCH -> exit 0", rc == 0 and "DIFF" not in out, out.strip()[-60:])
    rc, out = prun("sent_diff.py", "base", "intro")
    check("polish sent_diff: the changed sentence as - / +",
          rc == 0 and "- The authors argue" in out and "+ \\citet{Brown2015} suggest" in out)
    with open(pairs, "w", encoding="utf-8") as fh:
        fh.write("FILE intro\nrose by 12 percent\n>>>\nrose by 13 percent\n===\nFILE results\n"
                 "no such text\n>>>\nanything\n")
    rc, out = prun("rep_multi.py", pairs)
    check("polish rep_multi: one bad pair -> exit 1, nothing written",
          rc == 1 and open(os.path.join(ms_dir, "sections", "intro.tex"), encoding="utf-8").read() == intro_now)
    with open(pairs, "w", encoding="utf-8") as fh:
        fh.write("FILE intro\nrose by 12 percent\n>>>\nrose by 13 percent\n")
    prun("rep_multi.py", pairs)
    rc, out = prun("trial_diff.py", "base", "intro")
    check("polish trial_diff: a changed number -> DIFF, exit 1", rc == 1 and "new-only {'13': 1}" in out,
          out.strip()[-60:])
    reg_d = os.path.join(draft, "references", "registry.json")
    d = json.load(open(reg_d, encoding="utf-8"))
    d["built_tiers"] = sorted(set(d["built_tiers"]) | {3})
    json.dump(d, open(reg_d, "w", encoding="utf-8"), indent=1)
    with open(os.path.join(draft, "references", "records", "introduction.md"), "w", encoding="utf-8") as fh:
        fh.write("# introduction - record\n\n### Smith2019  introduction 1 paragraphs\n\n"
                 "¶1 opens on costs\n> \"However, costs rise with benefit generosity in most states.\"\n"
                 "1 sentences\n\n### NotAPaper  stray heading\n\n¶1 x\n> \"However, this must not count.\"\n")
    rc, out = prun("opener_check.py", "intro")
    check("polish opener_check: corpus openers from records; 'However' 1/1",
          rc == 0 and "'However'" in out and "->  1/1" in out, out.strip()[-60:])

    # single-file manuscript: sections cut at \section, edits stay inside a section
    single = os.path.join(ms_dir, "single.tex")
    body = open(main_tex, encoding="utf-8").read()
    body = body.replace("\\input{sections/intro}", open(os.path.join(ms_dir, "sections", "intro.tex"),
                                                        encoding="utf-8").read()
                        + "We find similar effects in every state.\n")
    body = body.replace("\\input{sections/results}", _RES3)
    with open(single, "w", encoding="utf-8") as fh:
        fh.write(body)
    rc, out = prun("snapshot.py", "s1", "--manuscript", single)
    rc2, out2 = prun("trial_diff.py", "s1", "--manuscript", single)
    check("polish single-file: sections cut at \\section (intro, results); snapshot + trial_diff",
          rc == 0 and rc2 == 0 and "== intro" in out2 and "== results" in out2, out2.strip()[-60:])
    with open(pairs, "w", encoding="utf-8") as fh:
        fh.write("We find similar effects in every state.\n>>>\nWe find the same effects in every state.\n")
    rc, out = prun("rep.py", "results", pairs, "--manuscript", single)
    t = open(single, encoding="utf-8").read()
    check("polish rep on a heading range: text in two sections, replaced only in the one named",
          rc == 0 and t.count("We find similar effects in every state.") == 1
          and t.index("We find similar effects") < t.index("\\section{Results}")
          and t.count("We find the same effects in every state.") == 1, out.strip()[-60:])


# ---------------------------------------------------------------- part 4
# Tier 4's writing canon done for the user (1.3.0): canon_ingest.py on a guide
# folder plus a .bib (a PDF, a saved web page with curly quotes and a script
# block, a text file with ligatures and a soft hyphen, a scan), then
# check_canon_quotes.py and the draft check_drift Tier 4 canon lines on a
# small structure-canon.md. Runs on part 3's fx3 field.
_GUIDE_HTML = ("<html><head><title>A Guide to Writing</title>"
               "<script>var hidden = 'never in the text';</script></head><body>\n%s\n"
               "<p>“Write the conclusion last,” the author’s first rule says.</p>\n"
               "</body></html>\n")
_CANON4 = ("# structure-canon.md for fx3\n\nEvery rule quotes canon-sources/<key>.txt:line.\n\n"
           "**S8 · Conclusion last.** `%s.txt:%d` *\"Write the conclusion last\"* · "
           "`corpus: TO-MEASURE`\n\n")


def canon_tier4(tmp):
    print("\npart 4: writing canon -> canon_ingest, check_canon_quotes, check_drift Tier 4")
    sc = os.path.join(FACTORY, "scripts")
    root = os.path.join(tmp, "p4")
    skills = os.path.join(tmp, "p3", "skills")
    lit, draft = (os.path.join(skills, "fx3-" + s) for s in ("lit", "draft"))
    guides, bibdir = os.path.join(root, "guides"), os.path.join(root, "bib")
    for d in (guides, bibdir):
        os.makedirs(d)
    make_pdf(os.path.join(guides, "StyleGuide_A.pdf"), _paper(11))
    make_pdf(os.path.join(guides, "scanned.pdf"), "", scan=True)
    body = "\n".join("<p>%s</p>" % p for p in _paper(12).split("\n\n")[:-2])
    with open(os.path.join(guides, "web guide.html"), "w", encoding="utf-8") as fh:
        fh.write(_GUIDE_HTML % body)
    with open(os.path.join(bibdir, "lig.txt"), "w", encoding="utf-8") as fh:
        fh.write(_paper(13).replace(" finds ", " ﬁnds ").replace("specifications",
                                                                       "speci­fications"))
    with open(os.path.join(bibdir, "guides.bib"), "w", encoding="utf-8") as fh:
        fh.write("@book{Writer2020,\n  author = {Writer, Wanda},\n  title = {On {Writing} Well},\n"
                 "  year = {2020},\n  file = {lig.txt}\n}\n")
    sk =os.path.join(draft, "references", "structure-canon.skeleton.md")
    skt = open(sk, encoding="utf-8").read() if os.path.isfile(sk) else ""
    check("stamped draft: skeleton (field stamped, Q3 Q5 Q6 Q7 D7 kept), prompt, quote checker",
          "fx3" in skt and "{{" not in skt
          and all("**%s " % r in skt for r in ("Q3", "Q5", "Q6", "Q7", "D7"))
          and os.path.isfile(os.path.join(draft, "prompts", "structure-canon.md"))
          and os.path.isfile(os.path.join(draft, "scripts", "check_canon_quotes.py")))

    rc, out = run([os.path.join(sc, "canon_ingest.py"), "fx3", "--dest", skills,
                   "--src", guides, "--src", os.path.join(bibdir, "guides.bib")])
    canon = os.path.join(draft, "references", "canon-sources")
    txt = sorted(f for f in os.listdir(canon) if f.endswith(".txt")) if os.path.isdir(canon) else []
    man = open(os.path.join(canon, "_manifest.md"), encoding="utf-8").read() if txt else ""
    rows = [l for l in man.splitlines() if l.startswith("| `")]
    check("canon_ingest: 3 guides -> 3 txt + 3 manifest rows; the scan skipped and listed",
          rc == 0 and txt == ["Writer2020.txt", "styleguide-a.txt", "web-guide.txt"] and len(rows) == 3
          and "## Not converted" in man and "scanned.pdf" in man, "%s %s" % (rc, txt or out.strip()[-80:]))
    cp = fresh_import("_cfgparse", os.path.join(lit, "scripts"))
    dirs = [cp.parse(os.path.join(d, "references", "field-config.yaml")).get("canon_dir") for d in (lit, draft)]
    check("canon_ingest: canon_dir set in BOTH field-configs",
          dirs == [canon.replace("\\", "/")] * 2, str(dirs))
    reg = json.load(open(os.path.join(draft, "references", "registry.json"), encoding="utf-8"))
    cs = reg.get("canon_sources") or {}
    sq = cs.get("spot_quotes") or {}
    check("canon_ingest: registry count 3, spot quotes greppable verbatim",
          cs.get("count") == 3 and len(sq) >= 2
          and all(q in open(os.path.join(canon, f), encoding="utf-8").read() for f, q in sq.items()),
          str(sq)[:80])
    web = open(os.path.join(canon, "web-guide.txt"), encoding="utf-8").read() if txt else ""
    lig = open(os.path.join(canon, "Writer2020.txt"), encoding="utf-8").read() if txt else ""
    check("canon_ingest: web page -> straight quotes, no script text, <title> in the manifest",
          '"Write the conclusion last," the author\'s first rule' in web and "hidden" not in web
          and "A Guide to Writing" in man)
    check("canon_ingest: .bib key used; ligature and soft hyphen normalised",
          " finds " in lig and "ﬁ" not in lig and "­" not in lig and "specifications" in lig
          and "On Writing Well" in man)
    sg = os.path.join(canon, "styleguide-a.txt")
    with open(sg, "a", encoding="utf-8") as fh:
        fh.write("A line repaired by hand.\n")
    rc, out = run([os.path.join(sc, "canon_ingest.py"), "fx3", "--dest", skills, "--src", guides])
    check("canon_ingest re-run keeps a text edited by hand",
          rc == 0 and "kept (edited by hand)" in out
          and "A line repaired by hand." in open(sg, encoding="utf-8").read())
    rc, out = run([os.path.join(sc, "tier_status.py"), "fx3", "--dest", skills])
    check("tier_status: Tier 4 shows the guides and the drafting estimate",
          "writing canon: 3 guides" in out and "scaled from one measured run" in out,
          (re.findall(r"writing canon:.*", out) or [out.strip()[-60:]])[0][:70])

    ln = next((i + 1 for i, l in enumerate(web.split("\n")) if "Write the conclusion last" in l), 0)
    canon_md = os.path.join(draft, "references", "structure-canon.md")
    ccq = os.path.join(draft, "scripts", "check_canon_quotes.py")
    with open(canon_md, "w", encoding="utf-8") as fh:
        fh.write(_CANON4 % ("web-guide", ln)
                 + "**S13 · Abstract first.** `Writer2020.txt:5` *\"Always write the abstract first"
                   " and never revise it\"*\n\n**S2 · Roadmap.** `Missing1999.txt:3` *\"a roadmap\"*\n")
    rc, out = run([ccq])
    check("check_canon_quotes: a misquote and a missing file -> exit 1, both named",
          rc == 1 and re.search(r"NOT-FOUND .*Always write the abstract", out) and "NO-FILE" in out
          and re.search(r"^OK .*Write the conclusion last", out, re.M), out.strip()[-70:])
    with open(canon_md, "w", encoding="utf-8") as fh:
        fh.write(_CANON4 % ("web-guide", ln) + "**S8 again.** `web-guide.txt:1` *\"the author's first"
                 " rule says\"*\n")
    rc, out = run([ccq])
    check("check_canon_quotes: a wrong line -> FOUND-ELSEWHERE with the real one, exit 1",
          rc == 1 and "FOUND-ELSEWHERE" in out and "actually web-guide.txt:%d" % ln in out,
          out.strip()[-70:])
    # pieces in order; hyphens ignored; a quote with nothing checkable fails;
    # a line indented into the right column belongs to the right column
    col = os.path.join(root, "twocol")
    os.makedirs(col)
    with open(os.path.join(col, "twocol.txt"), "w", encoding="utf-8") as fh:
        fh.write("Start with the main result and                 referees read the first page\n"
                 "say it plainly; the reader should                  and then decide whether\n"
                 "                                                    to read any further at all\n"
                 "know it by the end of the first para-              about the paper.\n"
                 "graph of the introduction.\n")
    probe = os.path.join(root, "probe.md")

    def ccq_dir(body):
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write(body)
        return run([ccq, "--canon", probe, "--dir", col])
    rc1, o1 = ccq_dir('`twocol.txt:1-2` *"say it plainly … Start with the main result"*\n')
    rc2, o2 = ccq_dir('`twocol.txt:1` *"up … it"*\n')
    rc3, o3 = ccq_dir('`twocol.txt:1-5` *"Start with the main result … the end of the first paragraph"*\n\n'
                      '`twocol.txt:4` *"end of the first para-graph"*\n\n'
                      '`twocol.txt:2-4` *"decide whether to read any further at all about the paper"*\n')
    check("check_canon_quotes: reordered pieces fail, too-short fails, hyphens and right column OK",
          rc1 == 1 and "NOT-FOUND" in o1 and rc2 == 1 and "TOO-SHORT" in o2 and rc3 == 0 and "OK 3" in o3,
          "%s %s %s" % (rc1, rc2, o3.strip()[-50:]))
    with open(canon_md, "w", encoding="utf-8") as fh:
        fh.write(_CANON4 % ("web-guide", ln) + "**S8 again.** `web-guide.txt:%d` *\"the author's first"
                 " rule says\"*\n" % ln)
    rc, out = run([ccq])
    check("check_canon_quotes: every quote at its pointer -> exit 0", rc == 0 and "OK 2" in out,
          out.strip()[-50:])
    d = dict(reg)
    d["built_tiers"] = sorted(set(d.get("built_tiers", [])) | {4})
    d["canon_sources"] = json.load(open(os.path.join(draft, "references", "registry.json"),
                                        encoding="utf-8")).get("canon_sources")
    json.dump(d, open(os.path.join(draft, "references", "registry.json"), "w", encoding="utf-8"), indent=1)
    rc, out = run([os.path.join(draft, "scripts", "check_drift.py")])
    want = ("structure-canon.md exists", "canon-sources: 3 txt + manifest", "canon spot-quotes greppable",
            "canon file cites canon-sources", "canon carries TO-MEASURE",
            "canon quotes verbatim at their pointers")
    got = [w for w in want if re.search(r"PASS %s" % re.escape(w), out)]
    # the run ends with a summary line, so a crash after the six lines shows
    check("draft check_drift Tier 4: all six writing-canon lines PASS", len(got) == 6
          and re.search(r"^\d+ checks, \d+ failed", out, re.M) and "Traceback" not in out,
          "missing: %s" % [w for w in want if w not in got])
    check("draft check_drift: PARENT-BLOCKs of built tiers 3 and 4 fail; markers paired",
          re.search(r"FAIL no PARENT-BLOCK left for a built tier\s+tiers \[3, 4\]", out)
          and "PASS PARENT-BLOCK / PARENT-EXAMPLE markers paired" in out, "")


# ---------------------------------------------------------------- part 5
# 1.3.1: the fixes from the review of the published copy. Unit checks, then a
# fresh field through stamp -> ingest -> Tier 0 with the inputs that broke.
def review_fixes(tmp):
    print("\npart 5: 1.3.1 review fixes")
    import ast
    sc = os.path.join(FACTORY, "scripts")
    ms = fresh_import("manuscript", os.path.join(FACTORY, "templates", "polish", "scripts"))
    t = (r"\citep{a,b} \citet[see][p.~3]{c} \parencite{d} \textcite{e} \autocite[see][12]{f}"
         r" \footcite{g} \Citet{h} \citeauthor*{i} \nocite{NO} \citetext{free} \smartcite{m}")
    keys = set()
    for m in ms.CITE_KEYS_RE.finditer(t):
        keys |= {k.strip() for k in m.group(1).split(",")}
    check("citations: natbib and biblatex commands found, \\nocite and \\citetext not",
          keys == set("abcdefghim"), str(sorted(keys)))
    F = fresh_import("_factory", sc)
    check("user_path expands ~ (PowerShell and cmd do not)",
          F.user_path("~/x") == os.path.abspath(os.path.expanduser("~/x")))
    ing = fresh_import("ingest", sc)
    check("page_count falls back to pdftotext's form feeds",
          ing.page_count(os.path.join(tmp, "absent.pdf"), "p1\fp2\fp3\f") == 3)
    old = []
    for d, dirs, files in os.walk(FACTORY):
        dirs[:] = [x for x in dirs if x not in ("__pycache__", ".git")]
        for f in files:
            if f.endswith(".py"):
                p = os.path.join(d, f)
                try:
                    ast.parse(open(p, encoding="utf-8").read(), feature_version=(3, 8))
                except SyntaxError:
                    old.append(os.path.relpath(p, FACTORY))
    check("every .py parses as Python 3.8", not old, ", ".join(old[:3]))
    try:
        import yaml
    except ImportError:
        yaml = None

    def front(path):
        fm = open(path, encoding="utf-8").read().split("---", 2)[1]
        if yaml:
            return yaml.safe_load(fm)
        m = re.search(r'^description: "(.*)"$', fm, re.M)
        return {"description": m.group(1) if m else None}
    fs = front(os.path.join(FACTORY, "SKILL.md"))
    check("factory SKILL.md frontmatter: valid YAML, description <= 1024",
          fs.get("description") and len(fs["description"]) <= 1024, "%d" % len(fs.get("description") or ""))

    root = os.path.join(tmp, "p5")
    skills = os.path.join(root, "skills")
    os.makedirs(skills)
    st = os.path.join(sc, "stamp.py")
    rc1, o1 = run([st, "Öko", "--dest", skills])
    rc2, o2 = run([st, "bad", "--keywords", 'say "hi"', "--dest", skills])
    check("stamp rejects a non-ASCII slug and keywords with double quotes",
          rc1 != 0 and "lowercase ASCII" in o1 and rc2 != 0 and "double quotes" in o2
          and not os.listdir(skills), "%s %s" % (rc1, rc2))
    rc, out = run([st, "Health-Econ", "--keywords", "injury: costs # claims", "--dest", skills])
    lit, draft = (os.path.join(skills, "health-econ-" + s) for s in ("lit", "draft"))
    descs = [front(os.path.join(skills, "health-econ-" + s, "SKILL.md")).get("description") or ""
             for s in ("lit", "draft", "polish")]
    check("stamp: 'Health-Econ' -> health-econ; ':' and '#' in keywords keep every description valid",
          rc == 0 and all(len(d) <= 1024 for d in descs) and "injury: costs # claims" in descs[0]
          and "injury: costs # claims" in descs[2], out.strip()[-60:])

    br = os.path.join(root, "Papers [2024]")
    os.makedirs(br)
    make_pdf(os.path.join(br, "Upper.PDF"), _paper(23))
    ig = os.path.join(sc, "ingest.py")
    rc, out = run([ig, lit, "--src", br])
    corpus = os.path.join(lit, "references", "corpus")
    check("ingest: a folder with [brackets] and an upper-case .PDF are read",
          rc == 0 and os.path.isfile(os.path.join(corpus, "Upper.txt")), out.strip()[-60:])
    srcj = os.path.join(lit, "references", "corpus_sources.json")
    man = json.load(open(srcj, encoding="utf-8"))
    del man["Upper"]                       # a run stopped before its record was saved
    json.dump(man, open(srcj, "w", encoding="utf-8"))
    rc, out = run([ig, lit, "--src", br])
    rec = json.load(open(srcj, encoding="utf-8")).get("Upper", {})
    check("ingest: a text with no record is adopted with QC (words, flags, sha)",
          rc == 0 and "adopted" in out and rec.get("words", 0) > 1000 and "flags" in rec
          and rec.get("txt_sha256"), str({k: rec.get(k) for k in ("converter", "words")}))
    for sub, name in (("a", "Smith2020.pdf"), ("b", "smith2020.pdf")):
        os.makedirs(os.path.join(root, "coll", sub))
        make_pdf(os.path.join(root, "coll", sub, name), _paper(24))
    rc, out = run([ig, lit, "--src", os.path.join(root, "coll"), "--recursive", "--dry-run"])
    check("ingest: keys differing only in case collide", rc != 0 and "key collision" in out, out.strip()[-60:])

    lib = os.path.join(root, "lib")
    os.makedirs(lib)
    make_pdf(os.path.join(lib, "WP2020.pdf"), _paper(25))
    make_pdf(os.path.join(lib, "Brief2020.pdf"), FIX_D)
    make_pdf(os.path.join(lib, "Res2021.pdf"), _paper(26))
    cmap = os.path.join(lit, "references", "corpus_map.csv")
    with open(cmap, "w", encoding="utf-8", newline="") as fh:
        fh.write("key,path,group,role,note\n")
        fh.write("WP2020,%s,,working,type:techreport\n" % os.path.join(lib, "WP2020.pdf"))
        fh.write("Brief2020,%s,,working,type:techreport\n" % os.path.join(lib, "Brief2020.pdf"))
        fh.write("Res2021,%s,,research,type:article\n" % os.path.join(lib, "Res2021.pdf"))
    run([ig, lit, "--map", cmap])
    rc, out = run([os.path.join(sc, "tier0_accept.py"), "health-econ", "--dest", skills])
    cp = fresh_import("_cfgparse", os.path.join(lit, "scripts"))
    term = cp.as_list(cp.parse(os.path.join(lit, "references", "field-config.yaml")).get("terminology_only"))
    check("tier0: a long working paper stays research, a short one is for terms only",
          rc == 0 and "Brief2020" in term and "WP2020" not in term, "%s %s" % (rc, term))
    fld = F.Field("health-econ", skills)
    fld.add_tier(1)
    excl = cp.as_list(cp.parse(os.path.join(lit, "references", "field-config.yaml")).get("excluded"))
    fld.set_list("excluded", [(k, "") for k in excl] + [("WP2020", "test: removed by hand")])
    rc, out = run([os.path.join(sc, "tier0_accept.py"), "health-econ", "--dest", skills, "--keep-config"])
    check("tier0 re-run that changes the style-safe papers drops Tier 1",
          rc == 0 and "Tier 1 is out of date" in out and 1 not in fld.built_tiers(), str(fld.built_tiers()))

    dreg = os.path.join(draft, "references", "registry.json")
    d = json.load(open(dreg, encoding="utf-8"))
    keep_tiers = d["built_tiers"]
    d["built_tiers"] = sorted(set(keep_tiers) | {3})
    json.dump(d, open(dreg, "w", encoding="utf-8"), indent=1)
    rc, out = run([os.path.join(draft, "scripts", "check_drift.py")])
    check("draft check_drift Tier 3 fails on an empty registry",
          rc == 1 and "FAIL registry sections.chapters recorded" in out
          and re.search(r"FAIL total Versions == registry", out), out.strip()[-60:])
    d["built_tiers"] = keep_tiers
    json.dump(d, open(dreg, "w", encoding="utf-8"), indent=1)
    sk = open(os.path.join(draft, "SKILL.md"), encoding="utf-8").read()
    m = re.search(r"state\.py use (.+?) ·", sk)
    import shlex
    rc, out = run([os.path.join(draft, "scripts", "state.py"), "use"] + shlex.split(m.group(1) if m else ""))
    stf = os.path.join(draft, "references", "manuscript-state.md")
    check("the draft SKILL's state.py example runs",
          rc == 0 and os.path.isfile(stf) and "opening on the gap" in open(stf, encoding="utf-8").read(),
          out.strip()[-60:])

    fld.set_scalar("pdftotext", "Z:/no/such/pdftotext.exe")   # any PDF would now fail
    gd = os.path.join(root, "guides")
    os.makedirs(gd)
    with open(os.path.join(gd, "web.html"), "w", encoding="utf-8") as fh:
        fh.write("<title>Guide</title>" + "".join("<p>%s</p>" % p for p in _paper(27).split("\n\n")))
    with open(os.path.join(gd, "manual.md"), "w", encoding="utf-8") as fh:
        fh.write(_paper(28))
    canon = os.path.join(draft, "references", "canon-sources")
    check("stamp creates the field's own, empty canon-sources folder (canon_dir points there)",
          os.path.isdir(canon) and not os.listdir(canon))
    with open(os.path.join(canon, "manual.txt"), "w", encoding="utf-8") as fh:
        fh.write("A guide put here by hand.\n")
    rc, out = run([os.path.join(sc, "canon_ingest.py"), "health-econ", "--dest", skills, "--src", gd])
    check("canon_ingest: web pages and text need no PDF converter; a hand-added text is kept",
          rc == 0 and os.path.isfile(os.path.join(canon, "web.txt")) and "added by hand" in out
          and open(os.path.join(canon, "manual.txt"), encoding="utf-8").read() == "A guide put here by hand.\n",
          out.strip()[-70:])
    d = open(os.path.join(FACTORY, "templates", "polish", "scripts", "doctor.py"), encoding="utf-8").read()
    check("polish doctor asks for Python 3.8", "(3, 8)" in d and "(3, 7)" not in d)


# ---------------------------------------------------------------- part 6
# 1.4.0: parent text kept apart, the polish workflow's 23 fixes, the draft and
# lit scripts nothing tested before. Runs on part 3's fx3 field (lit Tier
# 0-1, draft Tier 3 and 4 marked by parts 3-4) and part 5's health-econ field.
PARENT_FP = re.compile(r"PBGC|Rauh|IoannidouPintoWang|AnHuangZhang|Siegmann|MAP-21|Schedule SB|"
                       r"2,308,511|[Pp]ension")
_PM_OPEN = re.compile(r"<!-- PARENT-(?:BLOCK tier=\d|EXAMPLE) -->")
_PM_CLOSE = re.compile(r"<!-- /PARENT-(?:BLOCK|EXAMPLE) -->")


def unlabelled_parent_text(text):
    """Parent fingerprints outside PARENT-* blocks, in a paragraph with no
    "parent" / "父本" label."""
    out, depth = [], 0
    for para in re.split(r"\n\s*\n", text):
        inside = depth > 0
        for line in para.split("\n"):
            depth += len(_PM_OPEN.findall(line)) - len(_PM_CLOSE.findall(line))
        if not inside and not _PM_OPEN.search(para) and not re.search(r"parent|父本", para, re.I):
            out += PARENT_FP.findall(para)
    return out


def v140(tmp):
    print("\npart 6: 1.4.0 -- parent text, the polish workflow, untested draft and lit scripts")
    sc = os.path.join(FACTORY, "scripts")
    T = os.path.join(FACTORY, "templates")
    root = os.path.join(tmp, "p3")
    ms_dir, skills = os.path.join(root, "paper"), os.path.join(root, "skills")
    lit, draft, pol = (os.path.join(skills, "fx3-" + s) for s in ("lit", "draft", "polish"))
    main_tex = os.path.join(ms_dir, "main.tex")

    def prun(script, *args):
        return run([os.path.join(pol, "scripts", script)] + list(args), cwd=root)

    # ---- parent text --------------------------------------------------------
    files = [os.path.join(T, t, "SKILL.md.tmpl") for t in ("lit", "draft", "polish")]
    for t in ("lit", "draft", "polish"):
        files += sorted(glob.glob(os.path.join(T, t, "references", "*.md")))
    left = {os.path.relpath(f, T): unlabelled_parent_text(open(f, encoding="utf-8").read()) for f in files}
    left = {k: v for k, v in left.items() if v}
    check("templates: parent names and numbers only inside PARENT-* blocks or labelled paragraphs",
          not left, str(left)[:90])
    notes = [f for f in files if f.endswith("SKILL.md.tmpl")
             and "on macOS and Linux run them with `python3`" not in open(f, encoding="utf-8").read()]
    check("every template SKILL tells macOS/Linux users to use python3", not notes, str(notes))
    terms = os.path.join(lit, "references", "terms.md")
    keep_terms = open(terms, encoding="utf-8").read()
    with open(terms, "a", encoding="utf-8") as fh:
        fh.write("\n<!-- PARENT-EXAMPLE -->\nan example never closed\n")
    rc, out = run([os.path.join(lit, "scripts", "check_drift.py")])
    with open(terms, "w", encoding="utf-8") as fh:
        fh.write(keep_terms)
    check("lit check_drift: an unpaired PARENT marker fails",
          rc == 1 and re.search(r"FAIL PARENT-BLOCK / PARENT-EXAMPLE markers paired\s+terms\.md", out),
          out.strip().splitlines()[-1][:60])

    # ---- polish: helpers ----------------------------------------------------
    rp = fresh_import("_rp", os.path.join(T, "polish", "scripts"))
    check("sweep frames: a statistic label is not the word 'or'; citations are not words",
          "or" not in rp.gram_toks("women (OR 0.41) were less likely")
          and "or" in rp.gram_toks("women or men were less likely")
          and rp.prose_words("Women were less likely CITEX to return") == 6)
    defs = rp.abbreviations("from the Traumatic Brain Injury Model Systems (TBIMS) and traumatic brain"
                            " injury (TBI) databases")
    check("abbreviations: defined forms found, and expanded then re-abbreviated",
          defs.get("TBI") == "traumatic brain injury"
          and any(v == "TBIMS" for v, _ in rp.term_variants("TBI Model Systems", defs)), str(defs))
    import fitz
    pdf = os.path.join(root, "links.pdf")
    d = fitz.open()
    for _ in range(3):
        d.new_page()
    d[0].insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(400, 780, 480, 792), "page": 2,
                      "to": fitz.Point(72, 100)})
    d[1].insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(72, 40, 140, 52), "page": 2,
                      "to": fitz.Point(72, 100)})
    d.save(pdf)
    d.close()
    hits = rp.split_cite_links(pdf)
    check("compile: a citation link split by a page break is listed", hits is not None and len(hits) == 1,
          str(hits))
    pdf = os.path.join(root, "pages3.pdf")
    d = fitz.open()
    for w in ("alpha words on the first page", "beta words on the second page", "gamma words on the third"):
        d.new_page().insert_text((72, 72), w)
    d.save(pdf)
    d.close()
    t3 = rp.pdf_text(pdf)
    got = [rp.pdf_page(pdf, t3.index(w)) for w in ("alpha", "beta", "gamma")]
    check("pdf_ctx / source_term_check pages: a match's page in the PDF file", got == [1, 2, 3], str(got))
    split = lambda t: [s for s in re.split(r"(?<=\.)\s+(?=[A-Z])", t) if s]   # noqa: E731
    lines = list(enumerate(["Smith found a rise \\citep{Smith2019}. It was large.", "",
                            "Returns differ by group. Jones found a fall \\citep{Jones2020}."], 1))
    got = list(rp.cite_blocks(lines, split))
    check("sent_diff blocks: a paragraph that opens without a citation starts its own block",
          got == [("Smith2019", 1), ("(no citation)", 1), ("Jones2020", 1)], str(got))

    # ---- polish: scripts on the onboarded manuscript ------------------------
    rc, out = prun("sweep.py", "intro")
    check("sweep FOCUS: coverage line says OK or LOW, L2b split into core and compositional",
          rc == 0 and re.search(r"coverage (OK|LOW): cited papers in the style corpus", out)
          and re.search(r"\(L2b\): \d+ — core \d+ \(read each\), compositional \d+", out), out.strip()[-60:])
    rc, out = prun("cohesion_loop.py", "intro")
    check("cohesion_loop: every join with its overlap", rc == 0 and len(re.findall(r"overlap \d\.\d\d", out)) >= 3,
          out.strip()[-60:])
    rc, out = prun("doctor.py")
    check("doctor: steps in run order, the baseline at a, opener check ready at draft Tier 3",
          re.search(r"a\s+snapshot\.py \+ counts\.py \(baseline\)\s+ready", out)
          and re.search(r"d2\s+opener_check\.py\s+ready", out)
          and out.index("source_term_check") < out.index("rewrite + attest"), out.strip()[-60:])
    sk = open(os.path.join(pol, "SKILL.md"), encoding="utf-8").read()
    block = sk[sk.index("## One section, start to finish"):]
    check("polish SKILL: e before c, c's edits written before d, re-check after f",
          "a → b → e → c → d → d2 → f → g" in sk
          and block.index("source_term_check") < block.index("attest.py")
          < block.index("rep.py") < block.index("cohesion_loop.py")
          and "--batch" in sk and ".polish/records/session.log" in sk)
    f = sk[sk.index("### f ·"):sk.index("### g ·")]
    check("polish SKILL: steps written in run order (e before c); f asks for findings, not embedded mode",
          sk.index("### b ·") < sk.index("### e ·") < sk.index("### c ·") < sk.index("### d ·")
          and "lists findings" in f and "Call the humanizer skill in embedded mode" not in sk
          and "up to about six words" in sk)
    log = os.path.join(ms_dir, ".polish", "records", "session.log")
    check("rep.py appends a line to the session log, naming its pairs file",
          os.path.isfile(log) and re.search(r"replacement\(s\)  backup \S+  pairs .+\.txt",
                                            open(log, encoding="utf-8").read()))
    note = os.path.join(root, "notes", "Note2016.md")
    keep_note = open(note, encoding="utf-8").read()
    with open(note, "a", encoding="utf-8") as fh:
        fh.write("- 依据：p.2：\"spending fell in the first year after the reform\"；"
                 "p.7：\"spending rose again in the later years\"\n")
    rc, out = prun("note_terms.py", "Note2016", "spending")
    with open(note, "w", encoding="utf-8") as fh:
        fh.write(keep_note)
    check("note_terms: the page before a quote (p.N: \"...\") and after it (\"...\" (p.N))",
          rc == 0 and re.search(r"p\.2\s+spending fell", out) and re.search(r"p\.7\s+spending rose again", out)
          and re.search(r"p\.4\s+medical spending rose sharply", out), out.strip()[-80:])

    # counts: a baseline taken before the first compile compares no bibitems
    base = os.path.join(ms_dir, ".polish", "counts-baseline.json")
    bbl = os.path.join(ms_dir, "main.bbl")
    os.remove(base)
    os.rename(bbl, bbl + ".off")
    rc1, _ = prun("counts.py")
    os.rename(bbl + ".off", bbl)
    rc2, out = prun("counts.py")
    check("counts: a baseline without a .bbl does not fail later runs",
          rc1 == 0 and rc2 == 0 and "n/a (no .bbl when the baseline was taken)" in out, out.strip()[-60:])

    # sent_diff without page comments: one block per cited study
    prun("snapshot.py", "b6", "results")
    pairs = os.path.join(root, "pairs6.txt")
    with open(pairs, "w", encoding="utf-8") as fh:
        fh.write("The authors argue that this pattern is general\n>>>\n"
                 "The authors argue that this pattern holds in general\n")
    prun("rep.py", "results", pairs)
    rc, out = prun("sent_diff.py", "b6", "results")
    check("sent_diff: no page comments -> one block per cited study",
          rc == 0 and "one block per cited study" in out and "=== B2 Missing2000" in out
          and "(no comment)" not in out, out.strip()[-60:])
    # trial_diff: numbers swapped between two studies' blocks
    prun("snapshot.py", "b6i", "intro")
    intro = open(os.path.join(ms_dir, "sections", "intro.tex"), encoding="utf-8").read()
    a = re.search(r"rose by (\d+) percent", intro).group(1)
    with open(pairs, "w", encoding="utf-8") as fh:
        fh.write("FILE intro\nrose by %s percent\n>>>\nrose by 2.3 percent\n===\n"
                 "FILE intro\nspending grew 2.3 percent\n>>>\nspending grew %s percent\n" % (a, a))
    rc0, o0 = prun("rep_multi.py", pairs)
    rc, out = prun("trial_diff.py", "b6i", "intro")
    check("trial_diff: numbers swapped between studies -> multiset MATCH, MOVED? per block",
          rc0 == 0 and rc == 0 and out.count("MOVED?") == 2, (o0 + out).strip()[-70:])
    # opener_check: a long lead-in repeated three times
    op = os.path.join(ms_dir, "op.tex")
    with open(op, "w", encoding="utf-8") as fh:
        fh.write("\\documentclass{article}\n\\begin{document}\n\\section{Results}\\label{sec:results}\n"
                 + " ".join("After controlling for prior wages, the %s effect was smaller than before." % w
                            for w in ("first", "second", "third")) + "\n\\end{document}\n")
    rc, out = prun("opener_check.py", "results", "--manuscript", op)
    check("opener_check: a repeated first-three-word lead-in is listed",
          rc == 0 and re.search(r"'After controlling for'\s+x3", out), out.strip()[-60:])
    # source_term_check: an abbreviation defined in the manuscript
    ab = os.path.join(ms_dir, "abbr.tex")
    with open(ab, "w", encoding="utf-8") as fh:
        fh.write("\\documentclass{article}\n\\begin{document}\n\\section{Intro}\\label{sec:intro}\n"
                 "The occupational injury (OI) rate rose \\citep{Smith2019}.\n\\end{document}\n")
    rc, out = prun("source_term_check.py", "Smith2019", "OI rate", "--manuscript", ab)
    check("source_term_check: an abbreviation is tried spelled out",
          rc == 0 and re.search(r"\+\d+ via OI=occupational injury", out), out.strip()[:80])
    # compile --dry-run: why this engine
    eng = {}
    for name, pre in (("e1", "\\usepackage{fontspec}\n"),
                      ("e2", "\\usepackage{iftex}\n\\ifPDFTeX\n\\usepackage[T1]{fontenc}\n\\else\n"
                             "\\usepackage{fontspec}\n\\fi\n"),
                      ("e3", "")):
        p = os.path.join(ms_dir, name + ".tex")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(("% !TEX program = lualatex\n" if name == "e3" else "")
                     + "\\documentclass{article}\n" + pre + "\\begin{document}\nx\n\\end{document}\n")
        rc, out = prun("compile.py", "--dry-run", "--manuscript", p)
        m = re.search(r"engine (\w+)", out)
        eng[name] = m.group(1) if m else out.strip()[-40:]
    check("compile --dry-run: fontspec -> xelatex, fontspec only in an engine test -> pdflatex,"
          " % !TEX program -> lualatex",
          eng == {"e1": "xelatex", "e2": "pdflatex", "e3": "lualatex"}, str(eng))
    # attest: a phrase found only through other forms of its last word
    rc, out = run([os.path.join(lit, "scripts", "attest.py"), "--json", "--scope", "style",
                   "first pattern holding", "appealing"], cwd=lit)
    try:
        res = {r["term"]: r["verdict"] for r in json.loads(out[out.index("["):])}
    except ValueError:
        res = {}
    check("attest: a phrase matched only through its suffix family is THIN; a single word is not",
          res.get("first pattern holding") == "THIN" and res.get("appealing") == "ATTESTED", str(res)[:80])

    # ---- 1.4.1: the two gaps the polish rerun left ----------------------------
    ap = os.path.join(ms_dir, "tails.tex")
    with open(ap, "w", encoding="utf-8") as fh:
        fh.write("\\documentclass{article}\n\\begin{document}\n\\section{Results}\\label{sec:results}\n"
                 "Rates rose in every state over the decade, with no change over time. "
                 "Employment fell sharply among older workers, suggesting that age matters. "
                 "The sample covers many injury types in the region, including fractures and sprains. "
                 "In 2010, using data from the survey, the authors find a rise. "
                 "In 2010, with new data, rates rose.\n\\end{document}\n")
    rc, out = prun("scan_appositive.py", "results", "--manuscript", ap)
    w = [l for l in out.splitlines() if "[with]" in l]
    g = [l for l in out.splitlines() if "[-ing]" in l]
    check("scan_appositive: with and participle tails listed; 'including' and opening adverbials not",
          rc == 0 and len(w) == 1 and w[0].endswith("with no change over time")
          and len(g) == 1 and g[0].endswith("suggesting that age matters"), out.strip()[-90:])
    sw = os.path.join(ms_dir, "since.tex")
    body = "We find significant effects when claims are denied in every state."
    with open(sw, "w", encoding="utf-8") as fh:
        fh.write("\\documentclass{article}\n\\begin{document}\n\\section{Results}\\label{sec:results}\n"
                 + body + "\n\\end{document}\n")
    prun("snapshot.py", "s141", "results", "--manuscript", sw)
    rc0, out0 = prun("sweep.py", "results", "--since", "s141", "--manuscript", sw)
    # every word is in each fixture paper; the four together are in none
    text = open(sw, encoding="utf-8").read().replace(
        body, "Workers file appeals fractures stable panel. Claims of workers show appeals fractures stable panel.")
    with open(sw, "w", encoding="utf-8") as fh:
        fh.write(text)
    rc1, out1 = prun("sweep.py", "results", "--since", "s141", "--manuscript", sw)
    check("sweep --since: nothing marked against an unchanged section; a frame the edit brought in is NEW",
          rc0 == 0 and "0 frame(s) above marked" in out0 and " 0 0-paper frame(s) of the snapshot gone" in out0
          and rc1 == 0 and re.search(r"appeals fractures stable panel .*NEW", out1)
          and re.search(r"since snapshot s141: [1-9]\d* frame", out1),
          (out0 + out1).strip()[-90:])

    # ---- draft and lit scripts ------------------------------------------------
    ni = os.path.join(draft, "references", "notes-index.md")
    check("onboarding with --notes writes the draft's notes-index.md",
          os.path.isfile(ni) and "`Note2016`" in open(ni, encoding="utf-8").read())
    dc = os.path.join(draft, "scripts", "draftcheck.py")
    para = os.path.join(root, "para.txt")
    with open(para, "w", encoding="utf-8") as fh:
        fh.write("Costs rose by 12 percent \\citep{Smith2019}. \\citet{Lee2020} report that use rose. "
                 "The effect is larger for older workers.\n")
    rc1, o1 = run([dc, "para", para])
    rc2, o2 = run([dc, "own", "costs rose (Smith, 2019)", "costs rose in our sample"])
    rc3, o3 = run([dc, "version", "introduction/00-none.md", "1"])
    check("draftcheck: para (sentences, cite keys, report-that flag), own, version",
          rc1 == 0 and "sentences: 3" in o1 and "Lee2020, Smith2019" in o1 and "VERB FLAG" in o1
          and "THIRD-PARTY" in o2 and "clean" in o2 and rc3 == 1 and "NO SUCH PART FILE" in o3,
          (o1 + o2 + o3).strip()[-60:])
    st = os.path.join(draft, "scripts", "state.py")
    rc1, _ = run([st, "reject", "intro", "03-gap", "4", "too long | for this paper"])
    rc2, _ = run([st, "cache", "Smith2019", "find", "owner", "costs rose", "corpus/Smith2019.txt:12"])
    rc3, o3 = run([st, "list"])
    check("state.py: reject and cache rows written (pipes escaped), list reads them",
          rc1 == rc2 == rc3 == 0 and "too long \\| for this paper" in o3 and "Smith2019" in o3, o3.strip()[-60:])
    em = os.path.join(draft, "scripts", "build_evidence_map.py")
    rc1, o1 = run([em])
    emd = os.path.join(draft, "references", "evidence-map.md")
    txt = open(emd, encoding="utf-8").read() if os.path.isfile(emd) else ""
    rc2, _ = run([em, "--check"])
    later = os.path.getmtime(os.path.join(ms_dir, "sections", "intro.tex")) + 120
    os.utime(os.path.join(ms_dir, "sections", "intro.tex"), (later, later))
    rc3, o3 = run([em, "--check"])
    check("build_evidence_map: follows \\input; editing an input file makes the map STALE",
          rc1 == 0 and "2 个 \\input" in txt and rc2 == 0 and rc3 == 1 and "STALE" in o3, o1.strip()[-60:])
    rc, out = run([os.path.join(sc, "tier_status.py"), "fx3", "--dest", skills])
    check("tier_status rows: Tier 0 done, Tier 2 next with its pass forecast",
          re.search(r"\[DONE\] Tier 0", out) and re.search(r"\[NEXT\] Tier 2 .*~\d+ wave", out)
          and "doctor.py" in out, out.strip()[:60])
    rc, out = run([os.path.join(sc, "tier_status.py"), "fixture", "--dest", os.path.join(tmp, "skills")])
    check("tier_status: a new field has no writing guides yet", "writing canon: no guides yet" in out,
          (re.findall(r"writing canon:.*", out) or [out.strip()[-50:]])[0][:60])
    # build_exemplars: a verbatim sentence merges, a paraphrase is refused
    corpus = open(os.path.join(lit, "references", "corpus", "Smith2019.txt"), encoding="utf-8").read()
    sent = re.search(r"The \w+ analysis of [a-z ]+ finds significant effects in the \w+ year of the panel\.",
                     re.sub(r"\s+", " ", corpus)).group(0)
    shard = os.path.join(lit, "references", "_exemplar_shards", "s1.md")
    with open(shard, "w", encoding="utf-8") as fh:
        fh.write("## Smith2019\n\n- **[results]** \"%s\" — Smith2019\n" % sent)
    be = os.path.join(lit, "scripts", "build_exemplars.py")
    rc1, _ = run([be])
    rc2, _ = run([be, "--write"])
    with open(shard, "a", encoding="utf-8") as fh:
        fh.write("- **[results]** \"A sentence that no paper in the corpus contains at all.\" — Smith2019\n")
    rc3, o3 = run([be, "--write"])
    os.remove(shard)
    check("build_exemplars: a verbatim sentence is written, a paraphrase refused",
          rc1 == 0 and rc2 == 0 and os.path.isfile(os.path.join(lit, "references", "exemplars.md"))
          and rc3 == 1 and "REFUSING" in o3, o3.strip()[-60:])
    rc, out = run([os.path.join(lit, "scripts", "cache.py"), "add", "first pattern holds"], cwd=lit)
    cand = os.path.join(lit, "references", "candidates.md")
    check("cache.py add records an attestation in candidates.md",
          rc == 0 and "first pattern holds" in open(cand, encoding="utf-8").read(), out.strip()[-60:])

    # ---- factory scripts --------------------------------------------------------
    rc, out = run([os.path.join(sc, "stamp.py"), "fx3", "--dest", skills])
    other = os.path.join(tmp, "p6")
    os.makedirs(other)
    rc2, out2 = run([os.path.join(sc, "stamp.py"), "fx3", "--add", "polish", "--dest", other,
                     "--lit-dir", lit, "--draft-dir", draft])
    inst = os.path.join(other, "fx3-polish", "references", "instance.json")
    lit_dir = json.load(open(inst, encoding="utf-8")).get("lit_dir") if os.path.isfile(inst) else None
    check("stamp: refuses to overwrite; --add polish elsewhere names the lit skill by absolute path",
          rc != 0 and "refusing to overwrite" in out and rc2 == 0
          and lit_dir and os.path.isabs(lit_dir), "%s %s" % (rc2, lit_dir))
    guides = os.path.join(tmp, "p4", "guides")
    canon = os.path.join(draft, "references", "canon-sources")
    before = sorted(os.listdir(canon))
    rc1, o1 = run([os.path.join(sc, "canon_ingest.py"), "fx3", "--dest", skills, "--src", guides, "--dry-run"])
    dry_same = before == sorted(os.listdir(canon))
    rc2, _ = run([os.path.join(sc, "canon_ingest.py"), "fx3", "--dest", skills, "--src", guides,
                  "--force", "styleguide-a"])
    sg = open(os.path.join(canon, "styleguide-a.txt"), encoding="utf-8").read()
    mp = os.path.join(tmp, "p4", "map")
    os.makedirs(mp)
    with open(os.path.join(mp, "keys.csv"), "w", encoding="utf-8") as fh:
        fh.write("key,path\nwebmap,../guides/web guide.html\n")
    rc3, _ = run([os.path.join(sc, "canon_ingest.py"), "fx3", "--dest", skills,
                  "--map", os.path.join(mp, "keys.csv")], cwd=tmp)
    check("canon_ingest: --dry-run writes nothing, --force reconverts, --map paths from the CSV's folder",
          rc1 == 0 and "[dry run]" in o1 and dry_same and rc2 == 0 and "A line repaired by hand." not in sg
          and rc3 == 0 and os.path.isfile(os.path.join(canon, "webmap.txt")), "%s %s %s" % (rc1, rc2, rc3))
    new = os.path.join(tmp, "p6", "new")
    os.makedirs(new)
    make_pdf(os.path.join(new, "New2024.pdf"), _paper(29))
    rc1, o1 = run([os.path.join(sc, "ingest.py"), lit, "--src", new, "--dry-run"])
    rc2, o2 = run([os.path.join(sc, "ingest.py"), lit, "--src", new, "--map",
                   os.path.join(lit, "references", "corpus_map.csv")])
    check("ingest: --dry-run converts nothing; --map with --src is refused",
          rc1 == 0 and "would convert" in o1
          and not os.path.isfile(os.path.join(lit, "references", "corpus", "New2024.txt"))
          and rc2 != 0 and "not both" in o2, (o1 + o2).strip()[-60:])


def v150(tmp):
    print("\npart 7: 1.5.0 -- numbers against the PDF, printed pages, prose with table inputs, notes by key")
    import fitz
    T = os.path.join(FACTORY, "templates")
    root = os.path.join(tmp, "p3")
    pol = os.path.join(root, "skills", "fx3-polish")
    d = os.path.join(tmp, "p7")
    lib, notes = os.path.join(d, "lib"), os.path.join(d, "notes")
    for x in (lib, notes):
        os.makedirs(x)

    def pdf(name, pages, labels_from=None):
        p = os.path.join(lib, name)
        doc = fitz.open()
        for top, body in pages:
            pg = doc.new_page()
            if top:
                pg.insert_text((72, 60), top)
            if body:
                pg.insert_textbox(fitz.Rect(72, 90, 540, 760), body, fontsize=10)
        if labels_from:
            doc.set_page_labels([{"startpage": 0, "prefix": "", "style": "D", "firstpagenum": labels_from}])
        doc.save(p)
        doc.close()
        return p
    filler = "The analysis follows a large panel of plans over many years. " * 3
    pa = pdf("NumA.pdf", [("", "A study of plans. " + filler),
                          ("", "Male workers had an IRR of 1.24 (95% CI 0.98\u22121.58) relative to women. "
                               "The sample covers 1,830 workers. " + filler),
                          ("", "")], labels_from=101)
    pb = pdf("NumB.pdf", [("", "Author manuscript. The odds were 2\u00b717 times higher and the rate was "
                               "16.4% in the first year. " + filler)])
    pc = pdf("NumC.pdf", [("", "Front matter of the article. " + filler), ("", "The estimate is 3.33. " + filler)])
    pd = pdf("NumD.pdf", [("17", "Opening page. " + filler), ("18", "Middle page. " + filler),
                          ("19", "The estimate is 4.44. " + filler)])
    with open(os.path.join(d, "refs.bib"), "w", encoding="utf-8") as fh:
        fh.write("@article{NumC2018,\n  author = {C, A},\n  title = {T},\n  year = {2018},\n  pages = {55--56}\n}\n")
    ms = os.path.join(d, "test.tex")
    with open(ms, "w", encoding="utf-8") as fh:
        fh.write("\\documentclass{article}\n\\begin{document}\n\\section{Results}\\label{sec:results}\n"
                 "\\citet{NumA2020} report an IRR of 1.24 (95\\% CI 0.98--1.58). "
                 "The sample covers 1{,}830 workers \\citep{NumA2020}. "
                 "\\citet{NumB2019} find 2.17 times the odds and a rate of 16.4\\%. "
                 "\\citet{NumA2020} find 2.71 times the odds. "
                 "Together, \\citet{NumA2020} and \\citet{NumB2019} report 1.24 and 16.4\\%. "
                 "Under MAP-21 the rate rose \\citep{NumA2020}. "
                 "\\citet{NumC2018} estimate 3.33. \\citet{NumD2017} estimate 4.44.\n"
                 "\\bibliography{refs}\n\\end{document}\n")
    os.makedirs(os.path.join(d, ".polish"))
    with open(os.path.join(d, ".polish", "library-index.json"), "w", encoding="utf-8") as fh:
        json.dump({"meta": {"notes_dir": notes},
                   "keys": {"NumA2020": {"pdf": pa}, "NumB2019": {"pdf": pb}, "NumC2018": {"pdf": pc},
                            "NumD2017": {"pdf": pd}}}, fh)

    def prun(script, *args):
        return run([os.path.join(pol, "scripts", script)] + list(args), cwd=d)
    rc, out = prun("num_check.py", "results", "--manuscript", ms)
    check("num_check: TOGETHER across a range, a thousands separator and a middle dot; MISSING; ELSEWHERE;"
          " a name's number skipped",
          rc == 0 and re.search(r"TOGETHER\s+NumA2020\s+p\.2 \(printed 102\)", out)
          and re.search(r"TOGETHER\s+NumB2019", out) and re.search(r"MISSING\s+2\.71: in none of NumA2020", out)
          and re.search(r"ELSEWHERE 1\.24 is not in NumB2019, the paper it is attached to, but in NumA2020", out)
          and "numbers: 21" not in out, out.strip()[-90:])
    check("printed pages from the .bib pages field and from page numbers on the pages",
          re.search(r"NumC2018\s+p\.2 \(printed 56\)", out) and re.search(r"NumD2017\s+p\.3 \(printed 19\)", out),
          out.strip()[-60:])
    check("a manuscript PDF and a page with no text layer are named",
          "NumB2019: Author manuscript: not the version of record" in out
          and "NumA2020: page(s) 3 have no text layer" in out, out.strip()[-60:])
    cc = os.path.join(d, "copy.tex")
    with open(cc, "w", encoding="utf-8") as fh:
        fh.write("\\documentclass{article}\n\\begin{document}\n\\section{Results}\\label{sec:results}\n"
                 "\\citet{NumA2020} say that male workers had an IRR of 1.24 relative to women. "
                 "They write that ``the sample covers 1,830 workers in the panel of plans'' (p.~2).\n"
                 "\\end{document}\n")
    rc, out = prun("copy_check.py", "results", "--manuscript", cc)
    check("copy_check: an unquoted 7+-word stretch from the cited paper is listed, a quoted one is not",
          rc == 1 and re.search(r"words from NumA2020 p\.2 \(printed 102\): \"male workers had an irr of 1 24", out)
          and "sample covers" not in out and "1 unquoted stretch" in out, out.strip()[-80:])

    # a main file with prose of its own and \input'd tables: heading sections
    tx = os.path.join(d, "mixed")
    os.makedirs(os.path.join(tx, "Table"))
    os.makedirs(os.path.join(tx, "sections"))
    prose = " ".join(["plans"] * 60)
    with open(os.path.join(tx, "Table", "t1.tex"), "w", encoding="utf-8") as fh:
        fh.write("\\begin{table}\n\\caption{Means}\n\\begin{tabular}{lr}\nA & 1 \\\\\n\\end{tabular}\n\\end{table}\n")
    with open(os.path.join(tx, "sections", "extra.tex"), "w", encoding="utf-8") as fh:
        fh.write(prose + "\n")
    with open(os.path.join(tx, "main.tex"), "w", encoding="utf-8") as fh:
        fh.write("\\documentclass{article}\n\\begin{document}\n\\section{Introduction}\\label{sec:intro}\n"
                 + prose + "\n\\input{Table/t1}\n\\section{Results and Discussion}\n" + prose
                 + "\n\\section{Extra}\n\\input{sections/extra}\n\\end{document}\n")
    msm = fresh_import("manuscript", os.path.join(T, "polish", "scripts"))
    secs = {s.key: s for s in msm.Manuscript(os.path.join(tx, "main.tex")).sections}
    check("manuscript: prose in the main file + \\input tables -> heading sections; a prose input stays a section",
          sorted(secs) == ["extra", "intro", "results-and-discussion"]
          and secs["extra"].path.endswith("extra.tex") and secs["intro"].kind == "range", str(sorted(secs)))

    # notes: the key from the front matter, the PDF from a folder field (spacing aside)
    pdf("Note File.pdf", [("", "The reform year saw spending rise. " + filler)])
    with open(os.path.join(notes, "some_other_name.md"), "w", encoding="utf-8") as fh:
        fh.write("---\nbib_key: Note2099\n对应PDF: Note  File.pdf\nPDF路径: %s\n---\n"
                 "- p.3：\"spending rose sharply in the reform year\"\n" % lib)
    ob = fresh_import("onboard", os.path.join(FACTORY, "scripts"))
    got = ob.scan_notes(notes, "pdf", ob.pdf_names([lib])).get("Note2099") or {}
    check("onboard: a note's key from its front matter, its PDF from a folder field",
          got.get("pdf") and os.path.basename(got["pdf"]) == "Note File.pdf", str(got)[:80])
    rc, out = prun("note_terms.py", "Note2099", "spending", "--manuscript", ms)
    check("polish note_terms: a note found by the bib_key in its front matter",
          rc == 0 and "== Note2099  (some_other_name.md)" in out and re.search(r"p\.3\s+spending rose", out),
          out.strip()[:80])
    entry = {"type": "article", "fields": {"author": "Rauh, Joshua", "year": "2006",
                                            "title": "Investment and financing constraints"}}
    order = sorted(["J Fin 2012 BAKKE Threshold events.pdf", "J Fin 2006 RAUH Investment.pdf"],
                   key=ob.ranker(entry))
    check("onboard: the PDF named after the entry before one that only cites its title",
          order[0].startswith("J Fin 2006 RAUH"), str(order))
    para = os.path.join(d, "para150.txt")
    with open(para, "w", encoding="utf-8") as fh:
        fh.write("Costs rose \\citealp{Wu2019}. Use fell \\parencite[p.~3]{Brown2015}. \\nocite{Hidden2001}\n")
    rc, out = run([os.path.join(root, "skills", "fx3-draft", "scripts", "draftcheck.py"), "para", para])
    check("draft draftcheck: \\citealp and biblatex \\parencite keys read, \\nocite not",
          rc == 0 and "Brown2015, Wu2019" in out and "Hidden2001" not in out, out.strip()[-60:])

    # sent_diff: claim strength, on the fixture's results section (v140's b6 edit kept "argue")
    def prun3(script, *args):
        return run([os.path.join(pol, "scripts", script)] + list(args), cwd=root)
    rc, out = prun3("sent_diff.py", "b6", "results")
    check("sent_diff: an edit that keeps the verb's strength lists no strength change",
          rc == 0 and "STRONGER?" not in out and "HEDGE LOST?" not in out
          and "claim strength: no change" in out, out.strip()[-60:])
    prun3("snapshot.py", "b7", "results")
    pairs = os.path.join(root, "pairs7.txt")
    with open(pairs, "w", encoding="utf-8") as fh:
        fh.write("The authors argue that this pattern holds in general\n>>>\n"
                 "The authors show that this pattern holds in general\n")
    prun3("rep.py", "results", pairs)
    rc, out = prun3("sent_diff.py", "b7", "results")
    check("sent_diff: 'argue' -> 'show' is listed as STRONGER? and HEDGE LOST?",
          re.search(r"STRONGER\? \+show \(0 -> 1\)", out) and re.search(r"HEDGE LOST\? -argue \(1 -> 0\)", out)
          and "claim strength: 2 change(s)" in out, out.strip()[-80:])


def v160(tmp):
    print("\npart 8: 1.6.0 -- the fast lane, paragraph shape, reviews, reused text")
    sc = os.path.join(FACTORY, "scripts")
    root = os.path.join(tmp, "p3")
    skills = os.path.join(root, "skills")
    lit, draft = os.path.join(skills, "fx3-lit"), os.path.join(skills, "fx3-draft")
    dc = os.path.join(draft, "scripts", "draftcheck.py")
    d = os.path.join(tmp, "p8")
    os.makedirs(d)

    def w(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        return path

    rc, out = run([dc, "own", "Consistent with prior work, plans de-risk.", "costs rose in our sample"])
    check("ownership: a sentence-initial 'Consistent with' is a third-party marker (any case)",
          "THIRD-PARTY" in out.split("\n")[0] and "clean" in out, out.strip()[:70])

    corpus = os.path.join(lit, "references", "corpus")
    w(os.path.join(corpus, "Map2021.txt"),
      "Funding Relief Under MAP-21\n\nAbstract\n\nWe find that under MAP-21 the funding relief lowered "
      "required contributions by 12 percent in the first year of the panel, and the effect was larger "
      "for underfunded plans.\n\n1 Introduction\n\nThe relief changed the funding rules for every single-"
      "employer plan in the sample of 1,830 plans observed between 2010 and 2016.\n")
    rc, out = run([dc, "src", "--line", "Map2021", "under MAP-21 the funding relief lowered required contributions"])
    check("src --line: a pasted line holding MAP-21 is VERBATIM (the name was deleted before 1.6.0)",
          rc == 0 and "VERBATIM" in out and "NOT-VERBATIM" not in out, out.strip()[-70:])
    para = w(os.path.join(d, "p.txt"), "Relief under MAP-21 cut required contributions by 12 percent \\citep{Map2021}.\n")
    rc, out = run([dc, "src", para])
    check("src: 12 is found in the cited paper and the 21 of MAP-21 is not read as a number",
          rc == 0 and re.search(r"(TOGETHER|FOUND)\s+12 ", out) and not re.search(r"^\s+MISSING", out, re.M),
          out.strip()[-80:])

    w(os.path.join(corpus, "Relief2022.txt"),
      "Congress passed the Retirement Funding Relief Act of 2021 in March, and most sponsors elected the relief. "
      "We find that contributions fell by 15 percent after the relief for underfunded plans in our sample.\n")
    para = w(os.path.join(d, "relief.txt"),
             "The Retirement Funding Relief Act of 2021 changed the funding rules \\citep{Relief2022}. "
             "This paper finds that contributions fell by 15 percent after the relief for underfunded plans.\n")
    rc, out = run([dc, "src", para])
    check("src (1.6.1): a shared statute name is a NAME line, not COPIED; a 'This paper' sentence carries no cite",
          rc == 0 and re.search(r"^\s+NAME\s+7 words from Relief2022", out, re.M) and "COPIED" not in out
          and not re.search(r"^S2", out, re.M) and "copied stretches (>= 7 words) 0" in out, out.strip()[-90:])
    para = w(os.path.join(d, "relief2.txt"),
             "Contributions fell by 15 percent after the relief for underfunded plans \\citep{Relief2022}.\n")
    rc, out = run([dc, "src", para])
    check("src (1.6.1): the paper's own prose copied word for word is still COPIED",
          rc == 1 and re.search(r"^\s+COPIED \d+ words from Relief2022", out, re.M), out.strip()[-80:])

    cards = os.path.join(draft, "scripts", "cards.py")
    rc1, o1 = run([cards, "build", "Map2021"])
    card = os.path.join(draft, "references", "cards", "Map2021.md")
    rc2, o2 = run([cards, "show", "Map2021"])
    check("cards.py: build writes a card with the paper's own result line; show prints it",
          rc1 == 0 and os.path.isfile(card) and re.search(r"^R1 \[corpus:\d+", open(card, encoding="utf-8").read(), re.M)
          and rc2 == 0 and "We find that" in o2, (o1 + o2).strip()[-70:])

    pc = os.path.join(draft, "scripts", "para_check.py")
    ptxt = ("Relief under MAP-21 cut required contributions by 12 percent \\citep{Map2021}. "
            "Underfunded sponsors gained the most from that change \\citep{Map2021}.\n=== map\n"
            "Relief under MAP-21 | Map2021#R1\nUnderfunded sponsors gained | Map2021#R1\n")
    pf = w(os.path.join(d, "pc.txt"), ptxt)
    rc1, o1 = run([pc, pf, "--band", "5-10", "--cites", "0"])
    rc2, o2 = run([pc, pf, "--band", "5-200", "--cites", "3"])
    check("para_check: --band and --cites are must-pass (OVER fails, a wide band passes)",
          rc1 == 1 and "band 5-10: OVER" in o1 and "(max 0: OVER)" in o1
          and rc2 == 0 and "band 5-200: OK" in o2 and "(max 3: OK)" in o2, (o1 + o2).strip()[-90:])
    dcfg = os.path.join(draft, "references", "field-config.yaml")
    dcfg0 = open(dcfg, encoding="utf-8").read()
    w(dcfg, dcfg0.replace("\nparagraph_targets:\n", "\nparagraph_targets:\n  - litrev:5-10:0\n", 1))
    rc1, o1 = run([pc, pf, "--chapter", "litrev"])
    rc2, o2 = run([pc, pf, "--chapter", "litrev", "--band", "5-200", "--cites", "3"])
    w(dcfg, dcfg0)
    check("para_check (1.6.1): --chapter alone takes the chapter's paragraph_targets; --band / --cites win",
          rc1 == 1 and "band 5-10 from field-config paragraph_targets" in o1 and "band 5-10: OVER" in o1
          and "(max 0: OVER)" in o1 and rc2 == 0 and "band 5-200: OK" in o2, (o1 + o2).strip()[-90:])

    p1 = ("Prior studies document that funding relief changes sponsor behavior (Smith, 2019; Lee and Kim, 2020; "
          "Brown et al., 2015). Smith (2019) finds that contributions fall after relief, and Lee and Kim (2020) "
          "show that the decline is larger for constrained firms. These studies leave open how plans invest the "
          "freed resources, which is the question we take up in this paper.")
    p2 = ("A second paragraph without any citation explains the institutional setting of the relief in more "
          "detail for readers who do not know the funding rules of the plans studied here, and it is long "
          "enough to pass the calibrated paragraph threshold of the fixture corpus.")
    sl = os.path.join(draft, "references", "slices", "litrev")
    w(os.path.join(sl, "Smith2019.txt"), "===== Smith2019 | litrev =====\n" + p1 + "\n" + p2 + "\n")
    code = ("import sys, json; sys.path.insert(0, %r); import measure_structure as m; "
            "f = m.layer_f().get('litrev') or {}; "
            "print(json.dumps([f.get('papers'), f.get('paragraphs'), max(f.get('cite_samples') or [0])]))"
            % os.path.join(draft, "scripts"))
    rc, out = run(["-c", code])
    check("measure_structure layer F: paragraphs, words and citations per chapter (header line skipped)",
          rc == 0 and out.strip().splitlines()[-1] == "[1, 2, 3]", out.strip()[-60:])

    sp = os.path.join(draft, "scripts", "short_paras.py")
    rc, out = run([sp, "litrev", "--words", "20-200", "--cites", "2-6"])
    check("short_paras: lists the cited short paragraph, not the one without citations",
          rc == 0 and "Smith2019 ¶1 ·" in out and "Smith2019 ¶2" not in out, out.strip()[-70:])
    spm = fresh_import("short_paras", os.path.join(draft, "scripts"))
    fns = (spm.footnote("4 Existing pension laws and regulations focus on contributions (Rauh, 2006)."),
           spm.footnote("8. Another stream of literature focuses on over-investment (Jensen 1986)."),
           spm.footnote("2008 was a hard year for plans (Rauh, 2009; Bartram, 2018)."),
           spm.footnote("Prior studies find that relief lowers contributions (Rauh, 2006)."))
    check("short_paras (1.6.1): a footnote kept as a paragraph ('4 Existing ...') is no candidate; a year is not "
          "a footnote mark", fns == (True, True, False, False), str(fns))
    sec = os.path.join(draft, "references", "sections", "litrev")
    w(os.path.join(sec, "00-skeleton.md"),
      "# litrev\n\n## 1. The Version router\n\n| Version | Use |\n|---|---|\n| 12 | stream in one sentence |\n\n"
      "## 2. Arc\n\ntext\n")
    w(os.path.join(sec, "03-evidence.md"),
      "# 03 evidence\n\n### Version 12 · The stream compressed into one sentence\n"
      "Pattern        `Prior studies <verb> that <fact> (<keys>).`\n"
      "Example        \"Prior studies document that funding relief changes sponsor behavior (Smith, 2019; Lee "
      "and Kim, 2020; Brown et al., 2015).\"   — Smith2019 ¶1\n"
      "Use it when    the fact matters, not the estimate\nNot this when  one study carries the claim\n\n---\n")
    bank = w(os.path.join(sec, "short-exemplars.md"),
             "# short-paragraph bank\n\n## Version 12 (03-evidence)\n- Smith2019 ¶1 · 70 words · 3 citations\n  > "
             + p1 + "\n")
    rc1, o1 = run([dc, "version-card", "litrev/03-evidence.md", "12", "--full"])
    rc2, o2 = run([dc, "router", "litrev"])
    check("version-card --full: the whole corpus paragraph and the bank entry; router prints its table",
          rc1 == 0 and "FULL PARAGRAPHS" in o1 and "These studies leave open" in o1 and "SHORT-PARAGRAPH BANK" in o1
          and rc2 == 0 and "| 12 | stream in one sentence |" in o2, (o1 + o2).strip()[-80:])
    bank0 = open(bank, encoding="utf-8").read()
    w(bank, bank0.replace("## Version 12 (03-evidence)", "## Version 12 (02-mechanism)\n- Lee2020 ¶3 · 60 words · 2 "
                          "citations\n  > MECHANISM ENTRY\n\n## Version 12 (03-evidence)", 1))
    rc3, o3 = run([dc, "version-card", "litrev/03-evidence.md", "12", "--full"])
    w(bank, bank0)
    check("version-card --full (1.6.1): the bank entry of THIS part's Version, not another part's same number",
          rc3 == 0 and "These studies leave open" in o3.split("SHORT-PARAGRAPH BANK")[-1]
          and "MECHANISM ENTRY" not in o3, o3.strip()[-80:])
    rc1, o1 = run([sp, "litrev", "--check"])
    w(bank, open(bank, encoding="utf-8").read().replace("leave open", "leave unclear"))
    rc2, o2 = run([sp, "litrev", "--check"])
    check("short_paras --check: a verbatim bank passes, an edited paragraph is NOT VERBATIM",
          rc1 == 0 and rc2 == 1 and "NOT VERBATIM" in o2, (o1 + o2).strip()[-70:])

    st = os.path.join(draft, "scripts", "state.py")
    rows = w(os.path.join(d, "rows.txt"), "Map2021 | find | owner | We find that under MAP-21 | corpus:5\n"
                                           "Lee2020 | show | owner | use rose | corpus:3\n")
    rc1, o1 = run([st, "cache", "--from", rows])
    rc2, o2 = run([st, "list", "Map2021"])
    check("state.py cache --from: several source-line rows in one write",
          rc1 == 0 and "recorded 2 row(s)" in o1 and "We find that under MAP-21" in o2, (o1 + o2).strip()[-60:])

    coh = os.path.join(lit, "scripts", "cohesion.py")
    rc1, o1 = run([coh, "Plans cut contributions after the relief. Sponsors kept the cash. Cash rose in the year of the relief."])
    rc2, o2 = run([coh, "Plans cut contributions after the relief. Sponsors kept the cash. Cash rose in the year. "
                        "Investment did not change. The cash stayed on the balance sheet."])
    check("cohesion: a 3-4 sentence paragraph's tails are advisory; a 5-sentence one is not flagged so",
          rc1 == 0 and "SHORT PARAGRAPH (3-4 sentences)" in o1 and rc2 == 0 and "SHORT PARAGRAPH" not in o2,
          (o1 + o2).strip()[-60:])
    rc, out = run([os.path.join(lit, "scripts", "measure_register.py"), "--section", "litrev"])
    check("measure_register --section: one chapter's register from the draft slices",
          rc == 0 and "section=litrev" in out and "S3." in out and "finds" in out, out.strip()[-60:])

    t0 = fresh_import("tier0_accept", sc)

    class _F(object):
        pass
    fl = _F()
    fl.lit = os.path.join(d, "fakelit")
    w(os.path.join(fl.lit, "references", "corpus", "Rev2020.txt"),
      "Pension Funding: A Review of the Literature\n\nAbstract\n\nWe review the evidence on pension funding.\n")
    w(os.path.join(fl.lit, "references", "corpus", "Res2020.txt"),
      "Pension Funding and Investment\n\nAbstract\n\nWe find that relief lowers contributions.\n")
    check("tier0_accept: a paper that calls itself a review is listed as a candidate, a research paper not",
          t0.looks_like_review(fl, "Rev2020") and not t0.looks_like_review(fl, "Res2020"))

    # onboarding that reuses an earlier corpus's text and adds uncited papers
    extra = w(os.path.join(d, "extra.csv"), "key,path,group,role,note\nExtra2024,extra2024.txt,,research,uncited\n")
    w(os.path.join(d, "extra2024.txt"), "Extra Paper\n\nAbstract\n\n" + "We find that the extra effect holds. " * 80)
    sk8 = os.path.join(d, "skills")
    os.makedirs(sk8)
    rc, out = run([os.path.join(sc, "onboard.py"), "--manuscript", os.path.join(root, "paper", "main.tex"),
                   "--library", os.path.join(root, "library", "pdfs"),
                   "--library", os.path.join(root, "library", "refs.bib"), "--notes", os.path.join(root, "notes"),
                   "--field", "fx8", "--keywords", "workplace injury", "--dest", sk8,
                   "--reuse-corpus", corpus, "--extra-map", extra])
    c8 = os.path.join(sk8, "fx8-lit", "references", "corpus")
    same = (os.path.isfile(os.path.join(c8, "Smith2019.txt")) and
            open(os.path.join(c8, "Smith2019.txt"), "rb").read() == open(os.path.join(corpus, "Smith2019.txt"), "rb").read())
    mrows = list(__import__("csv").DictReader(open(os.path.join(sk8, "fx8-lit", "references", "corpus_map.csv"),
                                                   encoding="utf-8")))
    check("onboard --reuse-corpus copies the old text byte for byte; --extra-map adds an uncited paper",
          rc == 0 and same and os.path.isfile(os.path.join(c8, "Extra2024.txt"))
          and any(r["key"] == "Smith2019" and r["path"].endswith(".txt") for r in mrows)
          and re.search(r"\d+ of them reused as text; 1 extra", out), out.strip()[-90:])

    # a review article leaves the style sample but stays for terms
    cfgp = os.path.join(lit, "references", "field-config.yaml")
    before = open(cfgp, encoding="utf-8").read()
    w(cfgp, before.rstrip("\n") + "\n\nreviews:\n  - Garcia2018   # review essay\n")
    rc, out = run([os.path.join(lit, "scripts", "build_corpus_meta.py")])
    meta = open(os.path.join(lit, "references", "corpus_meta.yaml"), encoding="utf-8").read()
    blk = re.search(r"- id: Garcia2018\n((?:    .*\n)+)", meta)
    check("reviews: a listed review article is role review_article, terminology-safe, NOT style-safe",
          rc == 0 and blk and "role: review_article" in blk.group(1) and "style_safe: false" in blk.group(1)
          and "terminology_safe: true" in blk.group(1), (blk.group(1)[:80] if blk else out.strip()[-60:]))
    w(cfgp, before)
    run([os.path.join(lit, "scripts", "build_corpus_meta.py")])


def v161(tmp):
    print("\npart 9: 1.6.1 -- seed_from.py --tier 2 (reuse an older build's A2 verdicts)")
    sc = os.path.join(FACTORY, "scripts")
    root = os.path.join(tmp, "p9")
    skills = os.path.join(root, "skills")

    def w(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        return path

    os.makedirs(skills)
    rc, out = run([os.path.join(sc, "stamp.py"), "fx9", "--dest", skills])
    lit, draft = os.path.join(skills, "fx9-lit"), os.path.join(skills, "fx9-draft")
    for d in (lit, draft):
        p = os.path.join(d, "references", "field-config.yaml")
        t = open(p, encoding="utf-8").read()
        w(p, t.replace("\njobs:\n", "\njobs:\n  - introduction\n  - results\n", 1))
    text = "Title\n1 Introduction\nprose\n2 Results\nprose\n"
    old = os.path.join(root, "old-draft")
    oc = os.path.join(root, "old-corpus")
    for k, t_new, t_old in (("PaperA", text, text), ("PaperB", text, text), ("PaperC", text, text + "x\n")):
        w(os.path.join(lit, "references", "corpus", k + ".txt"), t_new)
        w(os.path.join(oc, k + ".txt"), t_old)
    pipe = os.path.join(draft, "pipeline")
    w(os.path.join(pipe, "sample-keys.txt"), "PaperA\nPaperB\nPaperC\n")
    cand = {k: {"candidates": [{"line": 2}, {"line": 4}]} for k in ("PaperA", "PaperB", "PaperC")}
    w(os.path.join(pipe, "a1_candidates.json"), json.dumps(cand))
    w(os.path.join(old, "pipeline", "a2_out_wave1.tsv"),
      "PaperA\t2\tintroduction\tH\topening\nPaperA\t4\tOTHER\tM\tunsure\n"
      "PaperB\t2\tintroduction\tH\topening\n"
      "PaperC\t2\tintroduction\tH\topening\nPaperC\t4\tresults\tH\tfindings\n")
    w(os.path.join(old, "pipeline", "a2_out_zfix.tsv"), "PaperA\t4\tresults\tH\tA3 fix\n")
    seed = [os.path.join(sc, "seed_from.py"), "fx9", "--from", old, "--tier", "2", "--old-corpus", oc,
            "--dest", skills]
    rc, out = run(seed)
    tsv = os.path.join(pipe, "a2_out_wave0_seed.tsv")
    got = open(tsv, encoding="utf-8").read() if os.path.isfile(tsv) else ""
    sd = json.load(open(os.path.join(pipe, "a2_seeded.json"), encoding="utf-8")) if rc == 0 else {}
    check("seed_from: identical text -> IMPORT (or PARTIAL, a new candidate left to A2); other text -> REREAD",
          rc == 0 and "IMPORT 1 · PARTIAL 1 · REREAD 1" in out
          and re.search(r"PARTIAL\s+PaperB\s+1 verdicts imported; 1 of 2", out)
          and re.search(r"REREAD\s+PaperC\s+corpus text differs", out) and "PaperC" not in got
          and sd.get("PaperB", {}).get("lines") == [2] and set(sd) == {"PaperA", "PaperB"},
          out.strip()[-90:])
    check("seed_from: the later correction file wins (PaperA L4 = results from a2_out_zfix.tsv)",
          re.search(r"^PaperA\t4\tresults\tH\tseed a2_out_zfix\.tsv", got, re.M) is not None, got[-80:])
    w(os.path.join(old, "pipeline", "a2_out_wave2.tsv"), "PaperA\t2\tmodel\tH\tderivation\n")
    rc1, o1 = run(seed + ["--dry-run"])
    rc2, o2 = run(seed + ["--dry-run", "--job-map", "model=introduction"])
    check("seed_from: an old job the new taxonomy lacks stops the import unless --job-map names it",
          rc1 != 0 and "the old taxonomy has jobs the new one lacks: model" in o1
          and rc2 == 0 and "model=introduction" in o2 and "dry run" in o2, (o1 + o2).strip()[-90:])
    w(os.path.join(draft, "references", "sample.md"), "| wave | key |\n|---|---|\n| 1 | `PaperA` |\n"
      "| 1 | `PaperB` |\n| 2 | `PaperC` |\n")
    for k in ("PaperA", "PaperB", "PaperC"):
        cand[k].update(format="A", total_lines=5, ref_cutoff=5)
        for c in cand[k]["candidates"]:
            c.update(level=1, pattern="P1-num", verbatim="x", title="x")
    w(os.path.join(pipe, "a1_candidates.json"), json.dumps(cand))
    rc, out = run([os.path.join(pipe, "a2_build.py")])
    w1 = open(os.path.join(pipe, "a2_wave1.md"), encoding="utf-8").read() if os.path.isfile(
        os.path.join(pipe, "a2_wave1.md")) else ""
    check("a2_build: a fully seeded paper is in no wave file; a PARTIAL one keeps only its unseeded line",
          rc == 0 and "1 need no reading, 1 keep" in out and "## PaperB" in w1 and "## PaperA" not in w1
          and "### L4 " in w1 and "### L2 " not in w1, out.strip()[-80:])

    # ---- --tier 3: PASS1 records, paper by paper
    w(os.path.join(lit, "references", "corpus", "PaperD.txt"), text)
    w(os.path.join(oc, "PaperD.txt"), text)
    p1 = "Prior studies find that sponsors cut contributions when funding rules are relaxed by Congress."
    p2 = "We therefore expect relief to lower contributions most for the most underfunded plans."
    body = {"PaperA": (p1 + "\n" + p2, p1 + "\r\n" + p2), "PaperB": ("2 Results and discussion\n" + p1 + "\n" + p2,
                                                                 p1 + "\n" + p2),
            "PaperC": (p1 + "\n" + p2, p1 + "\n" + p2), "PaperD": (p1 + "\nH2: Relief lowers contributions.\n" + p2,
                                                                 p1 + "\n" + p2)}
    recs = []
    for k, (new_b, old_b) in body.items():
        w(os.path.join(draft, "references", "slices", "results", k + ".txt"),
          "===== %s | L2-4 | 2 Results\n%s\n" % (k, new_b))
        w(os.path.join(old, "references", "slices", "results", k + ".txt"),
          "===== %s | L2-4 | 2 Results\n%s\n" % (k, old_b))
        recs.append('### %s  Results 2 paragraphs [titled `2 Results`]\n\n¶1 reviews what sponsors do\n> "%s"\n'
                    '1 sentence\n\n¶2 states the expectation\n> "%s"\n1 sentence\n' % (k, p1, p2))
    w(os.path.join(old, "references", "records", "results.md"), "\n---\n\n".join(recs))
    t3 = [os.path.join(sc, "seed_from.py"), "fx9", "--from", old, "--tier", "3", "--chapter", "results",
          "--old-corpus", oc, "--dest", skills]
    rc, out = run(t3)
    sh = os.path.join(draft, "references", "records", "_shards")
    imp = open(os.path.join(sh, "results-00.md"), encoding="utf-8").read() if rc == 0 else ""
    rr = open(os.path.join(sh, "results-reread.txt"), encoding="utf-8").read().split() if rc == 0 else []
    check("seed_from --tier 3: same slice lines (CRs aside) or only an added heading -> IMPORT; other text "
          "or an added sentence -> REREAD",
          rc == 0 and "IMPORT 2 · REREAD 2" in out and "### PaperA" in imp and "### PaperB" in imp
          and "### PaperC" not in imp and sorted(rr) == ["PaperC", "PaperD"]
          and "adds 1 heading line(s): 2 Results and discussion" in out, out.strip()[-90:])
    rc, out = run([os.path.join(pipe, "verify_shards.py")])
    check("seed_from --tier 3: the imported shard passes verify_shards.py", rc == 0 and "results-00.md" in out
          and "STALE" not in out, out.strip()[-80:])


def v162(tmp):
    print("\npart 10: 1.6.2 -- recount.py reads annotated count lines; check_drift chapter detail")
    sc = os.path.join(FACTORY, "scripts")
    skills = os.path.join(tmp, "p10", "skills")
    os.makedirs(skills)
    run([os.path.join(sc, "stamp.py"), "fx10", "--dest", skills])
    draft = os.path.join(skills, "fx10-draft")
    rec = os.path.join(draft, "references", "records", "results.md")
    os.makedirs(os.path.dirname(rec), exist_ok=True)
    with open(rec, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("### PaperA  Results 4 paragraphs\n\n¶1 a\n> \"x\"\n3 sentences\n\n¶2 b\n> \"y\"\n"
                 "3 sentences  [cut by a page break after `rises`]\n\n¶3 c\n> \"z\"\n"
                 "3 sentences (footnote 4 breaks the third sentence)\n\n¶4 d\n> \"w\"\n5 sentences\n")
    rc, out = run([os.path.join(draft, "pipeline", "recount.py")])
    check("recount.py counts a count line followed by a note (a finance build lost 541 paragraphs)",
          rc == 0 and "paragraphs counted  : 4" in out and "TRIPLES : 1/2" in out, out.strip()[-90:])
    dreg = os.path.join(draft, "references", "registry.json")
    d = json.load(open(dreg, encoding="utf-8"))
    d["built_tiers"] = sorted(set(d["built_tiers"]) | {3})
    d["sections"]["chapters"] = {"results": {"parts": 1, "versions": 0, "denominator": 1}}
    json.dump(d, open(dreg, "w", encoding="utf-8"), indent=1)
    rc, out = run([os.path.join(draft, "scripts", "check_drift.py")])
    line = next((l for l in out.splitlines() if "registry sections.chapters recorded" in l), "")
    check("check_drift: a recorded chapter list passes with its count, not the failure text",
          line.lstrip().startswith("PASS") and "1 chapters" in line and "no chapter recorded" not in line,
          line.strip()[:90])
    corpus = os.path.join(skills, "fx10-lit", "references", "corpus")
    os.makedirs(corpus, exist_ok=True)
    for i in range(3):
        with open(os.path.join(corpus, "Paper%d.txt" % i), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("Introduction\nWe find that sponsors contribute less after relief. Prior work "
                     "shows that funding rules bind. These results are consistent with risk shifting.\n")
    rc, out = run([os.path.join(draft, "scripts", "measure_verbs.py"), "--write"])
    vl = os.path.join(draft, "references", "verb-ladder.md")
    head = open(vl, encoding="utf-8").read()[:400] if os.path.exists(vl) else ""
    check("measure_verbs.py --write writes verb-ladder.md naming the -lit corpus it read",
          rc == 0 and "`../fx10-lit/references/corpus/`" in head and "3 篇 style-safe" in head,
          (out.strip()[-80:] if rc else head[:80]).replace("\n", " "))


# ---------------------------------------------------------------- part 11
# 1.7.0: the author's standards (lit register.md §9). Off by default; turned on
# with author_std.py --set; A1 / A2 printed by para_check, draftcheck para, the
# polish sweep and scan_appositive; A5 stops para_lengths failing on a run.
def v170(tmp):
    print("\npart 11: 1.7.0 -- author standards, off by default")
    root = os.path.join(tmp, "p3")
    ms_dir, skills = os.path.join(root, "paper"), os.path.join(root, "skills")
    lit, draft, pol = (os.path.join(skills, "fx3-" + s) for s in ("lit", "draft", "polish"))
    au = os.path.join(lit, "scripts", "author_std.py")
    d = os.path.join(tmp, "p11")
    os.makedirs(d)

    def w(path, text):
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        return path

    def prun(script, *args):
        return run([os.path.join(pol, "scripts", script)] + list(args), cwd=root)

    def agree():
        rc, out = run([os.path.join(lit, "scripts", "check_drift.py")])
        line = next((x for x in out.splitlines() if "field-config.yaml agrees between lit and draft" in x), "")
        return line.lstrip().startswith("PASS"), line.strip()[:80]

    rc1, o1 = run([au, "--selftest"])
    rc2, o2 = run([os.path.join(lit, "scripts", "commas.py"), "--selftest"])
    check("author_std.py and commas.py selftests pass in a stamped lit skill",
          rc1 == 0 and "selftest: all passed" in o1 and rc2 == 0 and "selftest: all passed" in o2,
          (o1 + o2).strip()[-80:])
    rc, out = run([au, "--list"])
    check("a fresh stamp has every author standard off, and no comma ceiling before --measure (--list)",
          rc == 0 and out.count(" off ") == 6 and " ON " not in out and "max_commas: none (not measured" in out,
          out.strip()[-80:])

    pc = os.path.join(draft, "scripts", "para_check.py")
    dc = os.path.join(draft, "scripts", "draftcheck.py")
    para = ("Relief under MAP-21 cut required contributions, so sponsors paid less \\citep{Map2021}. "
            "The remaining plans, those with deficits, are the largest group \\citep{Map2021}.")
    pf = w(os.path.join(d, "pc.txt"), para + "\n=== map\nRelief under MAP-21 | Map2021#R1\n"
           "The remaining plans | Map2021#R1\n")
    pp = w(os.path.join(d, "para.txt"), para + "\n")
    rc, out0 = run([pc, pf, "--band", "5-200", "--cites", "3"])
    rc, dout0 = run([dc, "para", pp])
    check("off: para_check prints no AUTHOR line and draftcheck para no author-standards line",
          "AUTHOR (" not in out0 and ", author " not in out0 and "author standards" not in dout0,
          out0.strip()[-70:])

    # a lit skill stamped before 1.7.0 has neither author_std.py nor commas.py
    hidden = [os.path.join(lit, "scripts", f) for f in ("author_std.py", "commas.py")]
    for h in hidden:
        os.replace(h, h + ".hidden")
    try:
        rc, out_old = run([pc, pf, "--band", "5-200", "--cites", "3"])
        rc, dout_old = run([dc, "para", pp])
        check("an older lit skill (no author_std.py): para_check and draftcheck para still run",
              "RESULT:" in out_old and "Traceback" not in out_old + dout_old and "sentences:" in dout_old,
              (out_old + dout_old).strip()[-80:])
        yon = w(os.path.join(d, "so_on.yaml"), "sweep_flag_so: on\n")
        ms0 = w(os.path.join(ms_dir, "a170old.tex"), "\\documentclass{article}\n\\begin{document}\n"
                "\\section{Results}\\label{sec:results}\nRates fell in every state. Rates fell.\n\\end{document}\n")
        rc, sw_old = prun("sweep.py", "results", "--manuscript", ms0, "--config", yon)
        check("an older lit skill: polish.yaml sweep_flag_so: on stops with what to refresh, not a traceback",
              rc != 0 and "author_std.py" in sw_old and "Traceback" not in sw_old, sw_old.strip()[-80:])
    finally:
        for h in hidden:
            os.replace(h + ".hidden", h)

    rc, out = run([au, "--set", "so_connective,comma_insertions,uniform_counts_ok"])
    dcfg = open(os.path.join(draft, "references", "field-config.yaml"), encoding="utf-8").read()
    ok, line = agree()
    check("--set writes the list into BOTH field-config copies; check_drift still finds them in agreement",
          rc == 0 and "  - so_connective\n  - comma_insertions\n  - uniform_counts_ok\n" in dcfg and ok,
          line or out.strip()[-80:])
    rc, out = run([au, "--set", "so_connective,typo_name"])
    check("--set refuses a name that is not a standard", rc != 0 and "typo_name" in out, out.strip()[-60:])

    rc, out1 = run([pc, pf, "--band", "5-200", "--cites", "3"])
    a_line = next((x for x in out1.splitlines() if x.startswith("AUTHOR (")), "")
    rc, dout1 = run([dc, "para", pp])
    check("on: para_check AUTHOR lists the so and the subject-verb split as REVIEW items",
          "so_connective, comma_insertions" in a_line and a_line.rstrip().endswith(": 2")
          and "[so]" in out1 and "[split] , those with deficits, are" in out1 and ", author 2)" in out1,
          a_line[:80])
    check("on: draftcheck para prints the author-standards line with both hits",
          "author standards (A1 so / A2 commas" in dout1 and "[, those with deficits, are]" in dout1,
          dout1.strip()[-70:])

    ms = w(os.path.join(ms_dir, "a170.tex"),
           "\\documentclass{article}\n\\begin{document}\n\\section{Results}\\label{sec:results}\n"
           "Claims rose in every state, so workers filed more appeals. Rates fell.\n\n"
           "The remaining states, those with new rules, are the largest group. Rates fell.\n\n"
           "Appeals rose in each year. Rates fell.\n\\end{document}\n")
    rc, sw1 = prun("sweep.py", "results", "--manuscript", ms)
    so_line = next((x for x in sw1.splitlines() if "CONNECTIVE so" in x), "")
    ci_line = next((x for x in sw1.splitlines() if "COMMA INSERTIONS" in x), "")
    check("on: sweep FOCUS lists CONNECTIVE so (1) and COMMA INSERTIONS (1)",
          rc == 0 and "): 1 " in so_line and "): 1 " in ci_line and "workers filed more appeals" in sw1,
          (so_line + " | " + ci_line)[:90])
    yaml = w(os.path.join(d, "polish.yaml"), "sweep_flag_so: off\n")
    rc, sw2 = prun("sweep.py", "results", "--manuscript", ms, "--config", yaml)
    check("polish.yaml sweep_flag_so: off overrides field-config for the sweep",
          rc == 0 and "CONNECTIVE so" not in sw2 and "COMMA INSERTIONS" in sw2, sw2.strip()[-60:])
    rc, sa = prun("scan_appositive.py", "results", "--manuscript", ms)
    check("on: scan_appositive lists the split with its paragraph and line",
          rc == 0 and re.search(r"results p2 L\d+ S1 \[split\]: , those with new rules, are", sa)
          and "1 for rule 10" in sa, sa.strip()[-80:])
    ly = w(os.path.join(d, "lengths.yaml"), "max_words: 100\n")     # the run is the only rule in play
    rc_on, pl_on = prun("para_lengths.py", "results", "--manuscript", ms, "--config", ly)
    run([au, "--set", "so_connective,comma_insertions"])
    rc_off, pl_off = prun("para_lengths.py", "results", "--manuscript", ms, "--config", ly)
    check("A5: a run of equal counts is listed either way; it fails only when A5 is off",
          rc_on == 0 and "author standard A5" in pl_on and rc_off == 1 and "author standard A5" not in pl_off
          and re.search(r"uniformity[^\n]*\n\s+L\d+,L\d+,L\d+", pl_off), "on %d / off %d" % (rc_on, rc_off))
    ly4 = w(os.path.join(d, "long.yaml"), "max_words: 5\nuniform_run: 9\n")   # long sentences only
    run([au, "--set", "so_connective,comma_insertions,keep_long_sentences"])
    rc4_on, p4_on = prun("para_lengths.py", "results", "--manuscript", ms, "--config", ly4)
    run([au, "--set", "so_connective,comma_insertions"])
    rc4_off, p4_off = prun("para_lengths.py", "results", "--manuscript", ms, "--config", ly4)
    check("A4: sentences over max_words are listed either way; they fail only when A4 is off",
          rc4_on == 0 and "author standard A4" in p4_on and "workers filed more appeals" in p4_on
          and rc4_off == 1 and "author standard A4" not in p4_off, "on %d / off %d" % (rc4_on, rc4_off))

    rc, out = run([au, "--measure"])
    js = os.path.join(lit, "references", "author-standards.json")
    m = json.load(open(js, encoding="utf-8")) if os.path.isfile(js) else {}
    rc2, lst = run([au, "--list"])
    check("--measure writes this corpus's counts; max_commas: auto then reads its P90",
          rc == 0 and isinstance(m.get("commas_p90"), int) and "clause-joining ', so'" in m.get("so_family", {})
          and "max_commas: %s (corpus P90)" % m.get("commas_p90") in lst, (out + lst).strip()[-80:])

    lcfg = os.path.join(lit, "references", "field-config.yaml")
    txt = open(lcfg, encoding="utf-8").read()
    gap = txt.replace("  - so_connective\n  - comma_insertions\n", "  - so_connective\n\n  - comma_insertions\n")
    w(lcfg, gap)
    rc, out = run([au, "--set", "none"])
    rc2, lst = run([au, "--list"])
    ok, line = agree()
    check("--set none turns every standard off again in both copies (a blank line inside the list too)",
          gap != txt and rc == 0 and " ON " not in lst and ok, line or lst.strip()[-60:])

    # the template's commented examples sit under the key: deleting a line's '#' turns it on
    txt = open(lcfg, encoding="utf-8").read()
    ex = next((x for x in txt.split("\n") if x.startswith("#") and "- so_connective" in x), "")
    w(lcfg, txt.replace(ex, ex.replace("#", " ", 1), 1) if ex else txt)
    rc, lst = run([au, "--list"])
    check("field-config: uncommenting the so_connective example turns A1 on (it is an item of author_standards)",
          bool(ex) and re.search(r"A1\s+so_connective\s+ON", lst), (ex or "no example line")[:60])
    run([au, "--set", "none"])

    blank = w(os.path.join(d, "blank.yaml"), "sweep_flag_so:\n")
    rc, sw3 = prun("sweep.py", "results", "--manuscript", ms, "--config", blank)
    typo = w(os.path.join(d, "typo.yaml"), "sweep_flag_so: atuo\n")
    rc_t, sw4 = prun("sweep.py", "results", "--manuscript", ms, "--config", typo)
    check("polish.yaml: an empty sweep_flag_so follows field-config (off); a misspelt one stops the run",
          rc == 0 and "CONNECTIVE so" not in sw3 and rc_t != 0 and "sweep_flag_so" in sw4
          and "Traceback" not in sw4, (sw3.strip()[-40:] + " | " + sw4.strip()[-60:]))

    T = os.path.join(FACTORY, "templates")
    reg = open(os.path.join(T, "lit", "references", "register.md"), encoding="utf-8").read()
    cfg = open(os.path.join(T, "field-config.yaml"), encoding="utf-8").read()
    check("templates: register.md §9 names A1-A6; field-config ships author_standards empty",
          all("### A%d " % i in reg for i in range(1, 7)) and re.search(r"\nauthor_standards:\n(#|max_commas)", cfg)
          and "\nmax_commas: auto" in cfg)


def main():
    keep = "--keep" in sys.argv
    tmp = tempfile.mkdtemp(prefix="cb-selftest-")
    try:
        # a crash is a FAIL, never an abort -- run against an OLD factory the
        # suite must still report every check it can (qualification run)
        for part in (unit_tests, integration, onboard_polish, canon_tier4, review_fixes, v140, v150, v160, v161, v162,
                     v170):
            try:
                part(tmp)
            except Exception as e:  # noqa: BLE001
                check("%s completed without crashing" % part.__name__, False,
                      "%s: %s" % (type(e).__name__, str(e)[:60]))
    finally:
        if keep:
            print("\nkept: " + tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    n_fail = sum(1 for _, ok in results if not ok)
    print("\n%d checks, %d failed" % (len(results), n_fail))
    sys.exit(1 if n_fail else 0)


if __name__ == "__main__":
    main()
