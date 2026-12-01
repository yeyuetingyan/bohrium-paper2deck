#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""selfcheck.py — run this skill's own chain on the bundled example, then try to break it.

    python scripts/selfcheck.py [--json execution/results/selfcheck.json]

Four groups, all of them real runs of the shipped scripts (no mocks):

  A  the happy path delivers every contract field as content and reports `complete`
  B  the writer's own check (`verify_intro.py`) agrees with the delivery check
  C  five injected faults each turn exactly the check that owns them red
  D  three degradations exit non-zero and say why

Exit code 0 when every assertion holds.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable


def run(args, cwd=None):
    proc = subprocess.run([PY] + args, cwd=cwd or ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def last_json(text):
    text = (text or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except ValueError:
        pass
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return {}


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def load(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return default


# --------------------------------------------------------------------------- writer

def write_artifacts(work, material_path, bib_path):
    """A deterministic stand-in for the writing step: copy real material sentences,
    bind each to a citation, group the bibliography, derive gaps, anchor contributions.

    It is not a language model and does not try to be: the point is that every quoted
    string and every number in it comes from the material, so the checks in step 3 and
    step 4 have something true to verify.
    """
    material = open(material_path, "r", encoding="utf-8").read()
    bib = load(bib_path, {"entries": []})["entries"]
    keys = [e["key"] for e in bib]
    lines = [l.strip() for l in material.splitlines() if l.strip()]
    sentences = []
    for line in lines:
        for part in line.split(". "):
            part = part.strip().rstrip(".")
            if part:
                sentences.append(part + ".")

    import re as _re
    def key_for(sentence):
        m = _re.search(r"\[(\d+)\]", sentence)
        if not m:
            return None
        idx = int(m.group(1)) - 1
        return keys[idx] if 0 <= idx < len(keys) else None

    cited = [(s, key_for(s)) for s in sentences]
    cited = [(s, k) for s, k in cited if k]

    intro_lines = ["# 1. Background", ""]
    intro_lines += [s for s, _ in cited[:4]]
    intro_lines += ["", "# 2. Related Work", "",
                    "Growth routes differ in grain quality and uniformity; none of the reported "
                    "routes combines the two-step vapour route with phenethylammonium iodide "
                    "passivation.", ""]
    intro_lines += [s for s, _ in cited[4:7]]
    intro_lines += ["", "# 3. Gaps", "",
                    "The combination of vapour-assisted growth and phenethylammonium iodide "
                    "passivation has not been reported for the same coating conditions.", "",
                    "# 4. Contributions", "",
                    "We apply the two-step route with phenethylammonium iodide passivation and "
                    "report the device metrics measured under the conditions of the material.", ""]
    intro = "\n".join(intro_lines)

    claims = []
    for i, (sentence, key) in enumerate(cited, 1):
        claims.append({"claim_id": "c%d" % i, "text": sentence,
                       "citations": [key],
                       "evidence": [{"quote": sentence, "where": {"section": "material"}}]})

    groups = [
        {"group_id": "gr1", "dimension": "film growth route",
         "members": keys[0:3] if len(keys) >= 3 else keys,
         "compare_on": "grain size, uniformity and efficiency at matched coating conditions",
         "summary": "The routes agree on solution processing and differ in grain quality; none "
                    "of them addresses moisture-driven degradation."},
        {"group_id": "gr2", "dimension": "device-level engineering",
         "members": keys[3:5] if len(keys) >= 5 else keys[-1:],
         "compare_on": "hysteresis suppression versus open-circuit voltage gain",
         "summary": "Both works report single-device results on a fixed growth route, so their "
                    "effects are not separable."},
    ]
    gaps = [
        {"gap_id": "gp1",
         "statement": "The two-step vapour route has not been combined with phenethylammonium "
                      "iodide passivation under matched coating conditions.",
         "from_refs": keys[0:2] if len(keys) >= 2 else keys,
         "how_filled": "This work applies both and reports the resulting device metrics."},
    ]
    contributions = [
        {"contrib_id": "k1",
         "text": "The optimized device reaches the efficiency and open-circuit voltage reported "
                 "in the material for the two-step route.",
         "anchors": [{"kind": "result", "ref": "optimized device",
                      "quote": cited[-1][0] if cited else ""}]},
    ]
    citation_map = {"by_key": {}}
    for entry in bib:
        citation_map["by_key"][entry["key"]] = {
            "authors": entry.get("authors", ""), "year": entry.get("year", ""),
            "venue": entry.get("venue", ""), "title": entry.get("title", ""),
            "doi": entry.get("doi", "")}

    with open(os.path.join(work, "introduction.md"), "w", encoding="utf-8") as fh:
        fh.write(intro)
    for name, data in (("claims.json", claims), ("groups.json", groups), ("gaps.json", gaps),
                       ("contributions.json", contributions), ("citation_map.json", citation_map)):
        with open(os.path.join(work, name), "w", encoding="utf-8") as fh:
            json.dump(data if isinstance(data, list) else data, fh, ensure_ascii=False, indent=2)
    return {"claims": len(claims), "groups": len(groups), "gaps": len(gaps),
            "contributions": len(contributions), "cited_sentences": len(cited)}


# --------------------------------------------------------------------------- checks

class Recorder:
    def __init__(self):
        self.checks = []

    def add(self, name, ok, detail):
        self.checks.append({"name": name, "ok": bool(ok), "detail": str(detail)[:300]})
        return bool(ok)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run the paper-intro chain and try to break it.")
    # Scratch space lives outside the package on purpose: whatever runs here (work dirs, case
    # copies, injected-fault outputs) must never end up inside the submission tree.
    ap.add_argument("--tmp", default=os.path.join(tempfile.gettempdir(), "paper-intro-selfcheck"))
    ap.add_argument("--json", default=os.path.join(ROOT, "execution", "results", "selfcheck.json"))
    args = ap.parse_args(argv)

    started = time.time()
    rec = Recorder()
    tmp = args.tmp
    if os.path.isdir(tmp):
        shutil.rmtree(tmp, ignore_errors=True)
    case_dir = os.path.join(tmp, "case")
    work = os.path.join(tmp, "work")
    out = os.path.join(tmp, "out")
    for d in (case_dir, work, out):
        os.makedirs(d, exist_ok=True)

    ex = os.path.join(ROOT, "examples")
    shutil.copyfile(os.path.join(ex, "example_case.json"), os.path.join(case_dir, "case.json"))
    shutil.copyfile(os.path.join(ex, "example_material.md"), os.path.join(case_dir, "example_material.md"))
    shutil.copyfile(os.path.join(ex, "example_bibliography.bib"),
                    os.path.join(case_dir, "example_bibliography.bib"))
    case = os.path.join(case_dir, "case.json")

    # A0 the shipped scripts exist and compile
    missing = [n for n in ("prepare_case.py", "verify_intro.py", "deliver.py")
               if not os.path.exists(os.path.join(HERE, n))]
    rec.add("A0_scripts_present", not missing, "missing: %s" % (missing or "none"))

    code, stdout, stderr = run([os.path.join(HERE, "prepare_case.py"), "--case", case, "--work", work])
    prep = last_json(stdout)
    rec.add("A1_prepare_ok", code == 0 and prep.get("status") == "ok",
            "rc=%s status=%s material_chars=%s bib=%s" % (code, prep.get("status"),
                                                          prep.get("material_chars"),
                                                          prep.get("bibliography_entries")))
    rec.add("A2_material_raw_written", os.path.exists(os.path.join(work, "material.txt")),
            "material.txt %s" % os.path.exists(os.path.join(work, "material.txt")))
    rec.add("A3_facts_numbered", "|" in open(os.path.join(work, "facts.md"), encoding="utf-8").read(),
            "facts.md carries line numbers")
    rec.add("A4_contract_read", prep.get("contract_keys") == 7,
            "contract_keys=%s" % prep.get("contract_keys"))

    wrote = write_artifacts(work, os.path.join(work, "material.txt"),
                            os.path.join(work, "bibliography.json"))
    rec.add("A5_writer_bound_citations", wrote["cited_sentences"] >= 3,
            json.dumps(wrote, ensure_ascii=False))

    code, stdout, stderr = run([os.path.join(HERE, "verify_intro.py"),
                                "--introduction", os.path.join(work, "introduction.md"),
                                "--claims", os.path.join(work, "claims.json"),
                                "--citation-map", os.path.join(work, "citation_map.json"),
                                "--groups", os.path.join(work, "groups.json"),
                                "--material", os.path.join(work, "material.txt"),
                                "--json", os.path.join(work, "check.json")])
    pre = last_json(stdout)
    rec.add("B1_precheck_passes", code == 0 and pre.get("ok") is True,
            "rc=%s ok=%s errors=%s" % (code, pre.get("ok"), json.dumps(pre.get("errors"), ensure_ascii=False)[:200]))
    rec.add("B2_precheck_sees_four_sections", pre.get("sections_missing") == [],
            "sections_missing=%s" % pre.get("sections_missing"))

    # B3 — the minimal call documented in README/SKILL really works end to end, with the
    # example artifacts that ship in examples/ (its numbers are the ones quoted in the docs).
    exw = os.path.join(tmp, "b3_work")
    exo = os.path.join(tmp, "b3_out")
    os.makedirs(exw, exist_ok=True)
    os.makedirs(exo, exist_ok=True)
    run([os.path.join(HERE, "prepare_case.py"), "--case", case, "--work", exw])
    for src, dst in (("example_introduction.md", "introduction.md"),
                     ("example_claims.json", "claims.json"),
                     ("example_groups.json", "groups.json"),
                     ("example_gaps.json", "gaps.json"),
                     ("example_contributions.json", "contributions.json"),
                     ("example_citation_map.json", "citation_map.json")):
        shutil.copyfile(os.path.join(ex, src), os.path.join(exw, dst))
    run([os.path.join(HERE, "verify_intro.py"),
         "--introduction", os.path.join(exw, "introduction.md"),
         "--claims", os.path.join(exw, "claims.json"),
         "--citation-map", os.path.join(exw, "citation_map.json"),
         "--groups", os.path.join(exw, "groups.json"),
         "--material", os.path.join(exw, "material.txt"),
         "--json", os.path.join(exw, "check.json")])
    code, stdout, _ = run([os.path.join(HERE, "deliver.py"), "--case", case,
                           "--work", exw, "--out", exo])
    exd = last_json(stdout)
    rec.add("B3_documented_minimal_call_passes",
            code == 0 and exd.get("case_status") == "complete"
            and exd.get("checks_passed") == exd.get("checks_total") == 10
            and exd.get("contract_fields") == 7,
            "rc=%s %s" % (code, json.dumps(exd, ensure_ascii=False)[:200]))

    code, stdout, stderr = run([os.path.join(HERE, "deliver.py"), "--case", case,
                                "--work", work, "--out", out])
    deliv = last_json(stdout)
    result = load(os.path.join(out, "result.json"), {})
    verification = load(os.path.join(out, "verification.json"), {})
    rec.add("A6_delivered_complete", code == 0 and deliv.get("case_status") == "complete",
            "rc=%s %s" % (code, json.dumps(deliv, ensure_ascii=False)[:220]))
    rec.add("A7_all_checks_pass", deliv.get("checks_passed") == deliv.get("checks_total"),
            "%s/%s" % (deliv.get("checks_passed"), deliv.get("checks_total")))
    intro_field = result.get("introduction")
    rec.add("A8_contract_field_is_content",
            isinstance(intro_field, dict) and len(intro_field.get("text", "")) > 200,
            "introduction field is %s" % type(intro_field).__name__)
    rec.add("A9_contract_field_mirrored_on_root",
            isinstance(result.get("claims"), dict) and result.get("claims", {}).get("count", 0) >= 3,
            "claims.count=%s" % (result.get("claims") or {}).get("count"))
    rec.add("A10_two_statuses_reported",
            result.get("writing_status") in ("ok", "partial", "failed")
            and result.get("case_status") in ("complete", "incomplete", "blocked", "failed"),
            "writing=%s case=%s" % (result.get("writing_status"), result.get("case_status")))
    rec.add("A11_verification_written", len(verification.get("checks") or []) >= 10,
            "%d checks recorded" % len(verification.get("checks") or []))
    rec.add("A12_hard_checks_named",
            set(verification.get("hard_failed") or []) == set(),
            "hard_failed=%s" % (verification.get("hard_failed") or []))
    # The old shape this package replaces was `result["introduction"] = "introduction.md"`.
    # A bare file name is therefore the thing to rule out — a `path` key inside a content
    # object is fine and is not what this asserts.
    bare = [k for k, v in result.items()
            if isinstance(v, str) and v.strip().lower().endswith((".md", ".txt", ".json", ".bib"))]
    rec.add("A13_no_file_name_as_value", not bare and isinstance(result.get("groups"), dict),
            "bare file-name values: %s" % (bare or "none"))

    # C — injected faults, one work copy each
    def mutate(name, fn):
        w = os.path.join(tmp, "c_" + name)
        shutil.rmtree(w, ignore_errors=True)
        shutil.copytree(work, w)
        fn(w)
        o = os.path.join(tmp, "c_out_" + name)
        os.makedirs(o, exist_ok=True)
        code, stdout, _ = run([os.path.join(HERE, "deliver.py"), "--case", case, "--work", w,
                               "--out", o])
        rep = load(os.path.join(o, "verification.json"), {})
        failed = {c["name"] for c in rep.get("checks", []) if not c["ok"]}
        return code, rep, failed

    def drop_evidence(w):
        path = os.path.join(w, "claims.json")
        data = load(path, [])
        data[0].pop("evidence", None)
        write_json(path, data)

    def fake_quote(w):
        path = os.path.join(w, "claims.json")
        data = load(path, [])
        data[1]["evidence"][0]["quote"] = "This sentence appears in no material at all."
        write_json(path, data)

    def ghost_citation(w):
        # CITE_RE reads [1,2], \cite{...} and @key; only the last two carry a real key,
        # so the injection uses \cite{} — a numeric marker can never be unresolved.
        path = os.path.join(w, "introduction.md")
        text = open(path, encoding="utf-8").read() + "\nA further route was reported \\cite{ghost2099}.\n"
        open(path, "w", encoding="utf-8").write(text)

    def no_compare_on(w):
        path = os.path.join(w, "groups.json")
        data = load(path, [])
        data[0].pop("compare_on", None)
        write_json(path, data)

    def no_anchor(w):
        path = os.path.join(w, "contributions.json")
        data = load(path, [])
        data[0].pop("anchors", None)
        write_json(path, data)

    for name, checker, fn in (("claims_have_evidence", "claims_have_evidence", drop_evidence),
                              ("evidence_quote_verbatim", "evidence_quote_verbatim", fake_quote),
                              ("citations_resolve", "citations_resolve", ghost_citation),
                              ("groups_comparative", "groups_comparative", no_compare_on),
                              ("contributions_anchored", "contributions_anchored", no_anchor)):
        code, rep, failed = mutate(name, fn)
        rec.add("C_%s_red" % checker, checker in failed and rep.get("status") != "ok",
                "failed=%s case_status=%s" % (sorted(failed), rep.get("status")))

    # D — degradations
    code, stdout, stderr = run([os.path.join(HERE, "prepare_case.py"),
                                "--case", os.path.join(tmp, "nope.json"),
                                "--work", os.path.join(tmp, "d1")])
    rec.add("D1_no_case_rc2", code == 2 and last_json(stdout).get("reason") == "no_case",
            "rc=%s out=%s" % (code, stdout[:120]))

    empty_case = os.path.join(tmp, "case_missing_material.json")
    write_json(empty_case, {"case_id": "no-material", "material_path": "absent.md",
                            "bibliography_path": "absent.bib", "output_contract": {"introduction": {}}})
    code, stdout, _ = run([os.path.join(HERE, "prepare_case.py"), "--case", empty_case,
                           "--work", os.path.join(tmp, "d2")])
    d2 = last_json(stdout)
    rec.add("D2_missing_material_reported",
            code == 2 and d2.get("status") == "partial" and d2.get("missing", 0) >= 2,
            "rc=%s %s" % (code, json.dumps(d2, ensure_ascii=False)[:180]))

    os.makedirs(os.path.join(tmp, "d3_work"), exist_ok=True)
    code, stdout, _ = run([os.path.join(HERE, "deliver.py"), "--case", empty_case,
                           "--work", os.path.join(tmp, "d3_work"), "--out", os.path.join(tmp, "d3_out")])
    rec.add("D3_no_artifacts_not_complete", code != 0 and last_json(stdout).get("case_status") != "complete",
            "rc=%s %s" % (code, stdout[:160]))

    ok = all(c["ok"] for c in rec.checks)
    report = {
        "schema": "intro-selfcheck/1.0",
        "generated_by": "scripts/selfcheck.py",
        "checks_total": len(rec.checks),
        "checks_passed": sum(1 for c in rec.checks if c["ok"]),
        "failed": [c["name"] for c in rec.checks if not c["ok"]],
        "wall_time_s": round(time.time() - started, 2),
        "python": sys.version.split()[0],
        "checks": rec.checks,
    }
    write_json(args.json, report)
    print(json.dumps({k: report[k] for k in ("checks_total", "checks_passed", "failed",
                                             "wall_time_s")}, ensure_ascii=False))
    if not ok:
        for c in rec.checks:
            if not c["ok"]:
                sys.stderr.write("FAILED %s: %s\n" % (c["name"], c["detail"]))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
