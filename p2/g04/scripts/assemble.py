#!/usr/bin/env python3
"""assemble.py -- write result.json that literally satisfies the case contract.

    python scripts/assemble.py --input /input --work /app/work --out /app/output

The contract is read from /input/case.json (`output_contract`, or the aliases
`contract` / `output_spec` / `outputs`).  Every required field is placed at the
ROOT of result.json, pointing at a file that is really there.  Nothing is
declared that this run did not produce, and every degradation stays visible in
`uncertainty`.

Exit codes: 0 = contract satisfied, 2 = contract violated / artefacts missing.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import sys

# never leave __pycache__ behind: the submission contract counts every text file,
# and a stray bytecode directory in /skills/weekly-skill is a hard pre-check failure
sys.dont_write_bytecode = True


HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for c in iter(lambda: fh.read(65536), b""):
            h.update(c)
    return h.hexdigest()


DEFAULTS = [("figure", "figure.png"), ("labels_check", "labels_check.json")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    inputs = {}
    ip = os.path.join(args.work, "inputs.json")
    if os.path.exists(ip):
        inputs = json.load(open(ip, encoding="utf-8"))
    ver = {}
    vp = os.path.join(args.work, "verification.json")
    if os.path.exists(vp):
        ver = json.load(open(vp, encoding="utf-8"))
    plan = {}
    pp = os.path.join(args.work, "plan.json")
    if os.path.exists(pp):
        plan = json.load(open(pp, encoding="utf-8"))

    contract = inputs.get("contract") or []
    src = inputs.get("contract_source") or "task_statement_fallback"
    if not contract:
        contract = [{"name": n, "type": "path", "required": True, "value": v} for n, v in DEFAULTS]
        src = "task_statement_fallback"

    problems, fields = [], []
    produced = {
        "figure.png": os.path.join(args.out, "figure.png"),
        "labels_check.json": os.path.join(args.out, "labels_check.json"),
    }
    # make sure the two mandatory artefacts exist under their canonical names
    for name, path in produced.items():
        if not os.path.exists(path):
            problems.append("missing_artifact:%s" % name)

    root = {}
    for f in contract:
        name, typ, req = f["name"], f.get("type", "path"), bool(f.get("required", True))
        val = f.get("value") or ""
        if typ != "path":
            root[name] = val
            fields.append({"name": name, "type": typ, "required": req, "value": val,
                           "present": bool(val)})
            continue
        target_rel = val or name
        target = target_rel if os.path.isabs(target_rel) else os.path.join(args.out, target_rel)
        if not os.path.exists(target):
            # our artefacts live under canonical names; copy across if the contract asks otherwise
            base = os.path.basename(target_rel)
            alt = produced.get(base)
            if alt and os.path.exists(alt):
                os.makedirs(os.path.dirname(target) or args.out, exist_ok=True)
                if os.path.abspath(alt) != os.path.abspath(target):
                    shutil.copyfile(alt, target)
            elif os.path.exists(os.path.join(args.out, name + ".png")) and base.endswith(".png"):
                shutil.copyfile(os.path.join(args.out, name + ".png"), target)
        ok = os.path.exists(target) and os.path.getsize(target) > 0
        if req and not ok:
            problems.append("contract_field_unfilled:%s->%s" % (name, target_rel))
        root[name] = target_rel
        fields.append({"name": name, "type": typ, "required": req, "value": target_rel,
                       "present": ok,
                       "bytes": os.path.getsize(target) if os.path.exists(target) else 0,
                       "sha256": _sha(target) if ok else None})

    case_id = plan.get("case_id") or inputs.get("case_id")
    if not case_id:
        problems.append("case_id_missing")

    status = ver.get("status") or "unknown"
    if status == "blocked":
        problems.append("verification_blocked")
    uncertainty = []
    if not ver:
        uncertainty.append("verification.json missing: no pixel-level check ran")
    for l in (ver.get("checks") or []):
        if not l["ok"]:
            uncertainty.append("%s(%s): %s" % (l["id"], l["severity"], l["detail"][:120]))
    for miss in (inputs.get("missing") or []):
        uncertainty.append("input file not provided: %s" % miss)
    # A file the case does not declare is not a gap -- `terms.json` ships with
    # only one of the four real cases.  It is still listed so nothing is hidden,
    # but it is worded as what it is instead of as a missing input.
    for opt in (inputs.get("absent_optional") or []):
        uncertainty.append("optional input not part of this case: %s" % opt)
    for pr in (inputs.get("problem") or []):
        uncertainty.append("input problem: %s" % pr)
    if inputs.get("language") is None:
        uncertainty.append("language requirement not found in task.md/capability_scope.json")
    for l in (ver.get("labels") or []):
        for w in (l.get("warnings") or []):
            uncertainty.append("label %s: %s" % (l.get("label_id"), w))
    for e in (plan.get("unresolved") or []):
        uncertainty.append("unresolved label %r -> %r: %s" % (e.get("old"), e.get("new"), e.get("reason")))
    # whatever redraw.py had to skip or repair is a limitation of THIS result, so
    # it is carried into uncertainty instead of being buried in a work file
    redraw_rec = {}
    rp = os.path.join(args.work, "redraw.json")
    if os.path.exists(rp):
        try:
            redraw_rec = json.load(open(rp, encoding="utf-8"))
        except Exception:
            redraw_rec = {}
    degradations = list(redraw_rec.get("degradations") or [])
    for dg in degradations:
        uncertainty.append("degradation %s (label %s, box %s): %s" % (
            dg.get("kind"), dg.get("label_id"), dg.get("box"), dg.get("action")))

    summary = ver.get("summary") or {}
    result = dict(root)
    result.update({
        "case_id": case_id,
        "status": status if not problems else ("blocked" if "verification_blocked" in " ".join(problems)
                                               else "partial"),
        "language": ver.get("language") or inputs.get("language"),
        "contract_source": src,
        "labels_total": summary.get("labels_total"),
        "labels_updated": summary.get("labels_updated"),
        "labels_removed": summary.get("labels_removed"),
        "pixel_invariance": {
            "changed_pixels": summary.get("changed_pixels"),
            "changed_pixels_outside_label_boxes": summary.get("changed_pixels_outside_allowed"),
            "graphics_pixels_destroyed": summary.get("graphics_pixels_destroyed"),
            "canvas_pixels": (summary.get("canvas") or [None, None])[0] * (summary.get("canvas") or [None, None])[1]
            if summary.get("canvas") else None,
        },
        "checks": {
            "total": len(ver.get("checks") or []),
            "failed_hard": ver.get("failed_hard") or [],
            "failed_soft": ver.get("failed_soft") or [],
            "artifact": "work/verification.json",
        },
        "outputs": fields,
        "uncertainty": uncertainty,
        "degradations": degradations,
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
    })
    if problems and result["status"] == "ok":
        result["status"] = "partial"
    # a run that had to skip or repair a label is not a clean run: say partial
    if degradations and result["status"] == "ok":
        result["status"] = "partial"
    result["contract_problems"] = problems

    with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    doc = {"status": result["status"], "problems": problems, "fields": fields,
           "case_id": case_id, "contract_source": src,
           "generated_at": result["generated_at"]}
    with open(os.path.join(args.work, "assemble.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)

    print("assemble: result.json status=%s case_id=%s contract=%s fields=%s" % (
        result["status"], case_id, src, ", ".join("%s=%s" % (f["name"], f["present"]) for f in fields)))
    if problems:
        print("  problems:", problems)
    return 0 if not problems else 2


if __name__ == "__main__":
    sys.exit(main())
