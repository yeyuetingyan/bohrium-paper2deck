#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent verifier for t8-topicselect: recomputes input/evidence hashes and checks contract/counts."""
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
    em = result.get("证据矩阵") or {}
    rows = em.get("文献证据") or []
    digest = result.get("corpus_digest") or {}
    ck("corpus_digest_matches_evidence_records",
       isinstance(digest, dict) and digest.get("n_documents") == len(rows), {"digest": (digest or {}).get("n_documents"), "rows": len(rows)})
    man_hash = {e.get("path"): e.get("sha256") for e in (manifest.get("files") or []) if isinstance(e, dict)}
    bad = []
    for r in rows:
        sf = str(r.get("source_file") or "")
        if not sf or not r.get("evidence_locator"):
            bad.append((r.get("ref_id"), "missing_source_or_locator"))
            continue
        if sf in man_hash and r.get("source_sha256") and r["source_sha256"] != man_hash[sf]:
            bad.append((r.get("ref_id"), "source_sha_mismatch"))
        elif r.get("source_sha256") and len(str(r["source_sha256"])) not in (32, 40, 64):
            bad.append((r.get("ref_id"), "bad_sha_length"))
    ck("evidence_rows_locator_and_source_sha", not bad, bad[:8])
    included = [r for r in rows if r.get("included")]
    ck("counts_recomputed_from_rows",
       result.get("summary", {}).get("n_records") == len(rows) and
       result.get("summary", {}).get("n_included") == len(included) and
       result.get("summary", {}).get("n_conflicts") == len((result.get("不确定性") or {}).get("冲突证据") or []),
       {"summary": result.get("summary"), "rows": len(rows), "included": len(included)})
    sc = result.get("quality_scorecard") if isinstance(result, dict) else {}
    ck("quality_scorecard_terms", isinstance(sc, dict) and bool(sc) and
       all(isinstance(v, dict) and all(k in v for k in ("value", "evidence_locator", "assertion", "status"))
           for v in sc.values()), list(sc or {}))
    rep.update({"ok": not issues, "checks": checks, "issues": issues, "n_checks": len(checks)})
    C.write_json(os.path.join(out_dir, "verify_report.json"), rep)
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=os.environ.get("TOPICSELECT_INPUT", "/input"))
    ap.add_argument("--out", default=os.environ.get("TOPICSELECT_OUT", "/app/output"))
    args = ap.parse_args()
    rep = verify(os.path.abspath(args.input), os.path.abspath(args.out))
    print("verify=%s checks=%d issues=%s" % ("ok" if rep.get("ok") else "fail", rep.get("n_checks", 0),
                                             ",".join(rep.get("issues") or [])[:240]))
    return 0 if rep.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
