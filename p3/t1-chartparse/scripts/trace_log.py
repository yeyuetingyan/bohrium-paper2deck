#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Append-only execution trace records (JSONL) used to map steps to artifacts."""
from __future__ import annotations

import json
import os


def trace_path(work):
    return os.path.join(work, "trace.jsonl")


def read_events(work):
    p = trace_path(work)
    out = []
    if not os.path.isfile(p):
        return out
    with open(p, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if isinstance(obj, dict):
                out.append(obj)
    return out


def append(work, step, status, script, outputs=None, evidence_locator="",
           raw_error=None, fix=None, rerun_reading=None, command=None, extra=None):
    os.makedirs(work, exist_ok=True)
    events = read_events(work)
    seq = len(events) + 1
    rec = {
        "seq": seq, "step": step, "status": status, "script": script,
        "command": command or "", "outputs": outputs or [],
        "evidence_locator": evidence_locator,
    }
    if raw_error is not None:
        rec["raw_error"] = str(raw_error)
    if fix is not None:
        rec["fix"] = str(fix)
    if rerun_reading is not None:
        rec["rerun_reading"] = str(rerun_reading)
    if extra:
        rec.update(extra)
    events.append(rec)

    def write_all():
        with open(trace_path(work), "w", encoding="utf-8", newline="\n") as fh:
            for e in events:
                fh.write(json.dumps(e, ensure_ascii=False) + "\n")

    write_all()
    if status == "ok" and raw_error is None:
        failed = None
        for e in events[:-1]:
            if e.get("step") == step and e.get("status") == "fail":
                failed = e
        if failed is not None:
            already = any(e.get("status") == "recovered" and e.get("recovers_seq") == failed.get("seq")
                          for e in events)
            if not already:
                rid = len(events) + 1
                recov = {
                    "seq": rid, "step": step, "status": "recovered",
                    "recovers_seq": failed.get("seq"),
                    "raw_error": failed.get("raw_error"),
                    "fix": failed.get("fix") or "按失败项修复输入/产物后重跑",
                    "rerun_reading": rerun_reading or "rc=0 (recovered)",
                    "outputs": outputs or [], "evidence_locator": evidence_locator,
                    "script": script,
                }
                events.append(recov)
                write_all()
    return rec


def summarize(work):
    events = read_events(work)
    steps = [e for e in events if e.get("status") in ("ok", "partial", "fail")]
    recoveries = [e for e in events if e.get("status") == "recovered"]
    return {"events": events, "steps": steps, "recoveries": recoveries,
            "n_steps": len(steps), "n_recoveries": len(recoveries)}
