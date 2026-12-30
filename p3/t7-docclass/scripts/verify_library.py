#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent verifier for t7-docclass: re-reads /input + output, recomputes hashes and checks."""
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
    items = ((result.get("资料结果") or {}).get("文件清单") or []) if isinstance(result, dict) else []
    digest = result.get("corpus_digest") if isinstance(result, dict) else {}
    ck("corpus_digest_matches_indexed_documents",
       isinstance(digest, dict) and digest.get("n_documents") == len(items), {"digest": (digest or {}).get("n_documents"), "items": len(items)})
    # Recompute every generated library copy against its recorded source sha256.
    copied, bad = 0, []
    for it in items:
        if not isinstance(it, dict) or not it.get("dest_rel"):
            continue
        dest = os.path.join(out_dir, *it["dest_rel"].split("/"))
        if not os.path.exists(dest):
            bad.append((it.get("dest_rel"), "missing_output"))
            continue
        copied += 1
        if it.get("source_sha256") and C.sha256_file(dest) != it["source_sha256"]:
            bad.append((it.get("dest_rel"), "copy_sha_mismatch"))
    ck("library_copies_rehashed", copied > 0 and not bad, {"copied": copied, "bad": bad[:5]})
    # Rollback entries should cover generated copies.
    rb = C.read_json(os.path.join(out_dir, "rollback.json"), default={}) or {}
    rb_ops = rb.get("operations") if isinstance(rb, dict) else []
    ck("rollback_manifest_covers_copies", isinstance(rb_ops, list) and len(rb_ops) == copied,
       {"rollback": len(rb_ops or []), "copies": copied})
    sc = result.get("quality_scorecard") if isinstance(result, dict) else {}
    ck("quality_scorecard_terms", isinstance(sc, dict) and bool(sc) and
       all(isinstance(v, dict) and all(k in v for k in ("value", "evidence_locator", "assertion", "status"))
           for v in sc.values()), list(sc or {}))
    rep.update({"ok": not issues, "checks": checks, "issues": issues, "n_checks": len(checks)})
    C.write_json(os.path.join(out_dir, "verify_report.json"), rep)
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=os.environ.get("DOCLASS_INPUT", "/input"))
    ap.add_argument("--out", default=os.environ.get("DOCLASS_OUT", "/app/output"))
    args = ap.parse_args()
    rep = verify(os.path.abspath(args.input), os.path.abspath(args.out))
    print("verify=%s checks=%d issues=%s" % ("ok" if rep.get("ok") else "fail", rep.get("n_checks", 0),
                                             ",".join(rep.get("issues") or [])[:240]))
    return 0 if rep.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
