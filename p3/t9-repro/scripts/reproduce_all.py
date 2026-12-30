#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent verifier for t9-repro: recomputes input hashes, comparison statuses and tolerance checks."""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import common as C  # noqa: E402


def verify(input_dir, out_dir):
    rep = C.verify_base(input_dir, out_dir)
    checks, issues = rep["checks"], rep["issues"]

    def ck(name, cond, detail=None):
        checks.append({"check": name, "ok": bool(cond), "detail": "" if cond else str(detail)})
        if not cond:
            issues.append("%s:%s" % (name, detail))

    result = C.read_json(os.path.join(out_dir, "result.json"), default={}) or {}
    manifest = C.read_json(os.path.join(out_dir, "manifest.json"), default={}) or {}
    in_files = sorted(rel for rel, _ in C.list_input_files(input_dir))
    man_paths = sorted(str(e.get("path")) for e in (manifest.get("files") or []) if isinstance(e, dict))
    ck("manifest_covers_all_input_files", man_paths == in_files, {"manifest": len(man_paths), "input": len(in_files)})
    rows = result.get("comparison_table") or []
    comp = C.read_json(os.path.join(out_dir, "comparison.json"), default={}) or {}
    ck("comparison_json_matches_result",
       comp.get("comparison") == rows, {"comparison_json": len(comp.get("comparison") or []), "result_rows": len(rows)})
    digest = result.get("corpus_digest") or {}
    ck("corpus_digest_matches_sources",
       isinstance(digest, dict) and digest.get("n_documents") == len(result.get("sources") or []),
       {"digest": (digest or {}).get("n_documents"), "sources": len(result.get("sources") or [])})
    bad = []
    for r in rows:
        exp, obs = r.get("expected"), r.get("observed")
        tol = r.get("tolerance") or {}
        if exp is None:
            want = "missing_expected"
        elif obs is None:
            want = "missing_observation"
        else:
            try:
                exp_f, obs_f = float(exp), float(obs)
                ad = abs(obs_f - exp_f)
                limit = float(tol.get("abs") or 0.0) + float(tol.get("rel") or 0.0) * abs(exp_f)
                want = "within_tolerance" if ad <= limit else "outside_tolerance"
            except Exception:
                bad.append((r.get("candidate"), r.get("metric"), "non_numeric"))
                continue
        if r.get("status") != want:
            bad.append((r.get("candidate"), r.get("metric"), "want=%s got=%s" % (want, r.get("status"))))
    ck("comparison_status_recomputed", not bad, bad[:8])
    cand_names = {c.get("name") for c in (result.get("run_log") or []) if isinstance(c, dict)}
    compare_names = {r.get("candidate") for r in rows if isinstance(r, dict)}
    ck("run_log_covers_comparison_candidates", cand_names == compare_names,
       {"run_log": sorted(cand_names), "comparison": sorted(compare_names)})
    sc = result.get("quality_scorecard") if isinstance(result, dict) else {}
    ck("quality_scorecard_terms", isinstance(sc, dict) and bool(sc) and
       all(isinstance(v, dict) and all(k in v for k in ("value", "evidence_locator", "assertion", "status"))
           for v in sc.values()), list(sc or {}))
    rep.update({"ok": not issues, "checks": checks, "issues": issues, "n_checks": len(checks)})
    C.write_json(os.path.join(out_dir, "verify_report.json"), rep)
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=os.environ.get("REPRO_INPUT", "/input"))
    ap.add_argument("--out", default=os.environ.get("REPRO_OUT", "/app/output"))
    args = ap.parse_args()
    rep = verify(os.path.abspath(args.input), os.path.abspath(args.out))
    print("verify=%s checks=%d issues=%s" % ("ok" if rep.get("ok") else "fail", rep.get("n_checks", 0),
                                             ",".join(rep.get("issues") or [])[:240]))
    return 0 if rep.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
