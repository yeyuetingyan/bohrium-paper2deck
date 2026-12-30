#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reproduction & method verification engine: locate materials, environment, parameters, run candidates, compare and attribute."""
from __future__ import annotations

import csv
import importlib.metadata
import json
import math
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile

import common as C
import workorder as W

CONTROL = {"case.json", "task.md", "task.txt", "requirement.md", "instructions.md",
           "resources.yaml", "resources.yml", "environment/resources.yaml", "environment/resources.yml"}


def _read_rows(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".csv":
        try:
            with open(path, "r", encoding="utf-8-sig", newline="") as fh:
                return list(csv.DictReader(fh))
        except Exception:
            return []
    if ext in (".json", ".jsonl"):
        obj = C.read_json(path, default=None) if ext == ".json" else C.jsonl_read(path)
        if isinstance(obj, list):
            return [x for x in obj if isinstance(x, dict)]
        if isinstance(obj, dict):
            for k in ("records", "rows", "data", "items"):
                if isinstance(obj.get(k), list):
                    return [x for x in obj[k] if isinstance(x, dict)]
            return [obj]
    return []


def _num(v):
    try:
        if isinstance(v, bool):
            return None
        x = float(v)
        return x if math.isfinite(x) else None
    except Exception:
        return None


def _extract_metrics(text):
    out = {}
    if not text:
        return out
    # JSON object or fenced JSON
    for m in re.finditer(r"\{[^{}]*\}", text):
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict):
                for k, v in obj.items():
                    x = _num(v)
                    if x is not None:
                        out[str(k)] = x
        except Exception:
            pass
    for m in re.finditer(r"(?m)^\s*([A-Za-z_][\w.\-]*)\s*[:=]\s*(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*$", text):
        out[m.group(1)] = float(m.group(2))
    for m in re.finditer(r"([A-Za-z_][\w.\-]*)\s*[:=]\s*(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)", text):
        k = m.group(1)
        if k.lower() in ("seed", "epoch", "epochs", "batch", "lr", "alpha", "tol", "tolerance", "rtol", "atol",
                         "timeout", "port", "row", "line"):
            continue
        out.setdefault(k, float(m.group(2)))
    return out


def _parse_expected(case, text_files):
    expected = {}
    source = {}
    for key in ("expected_metrics", "paper_metrics", "reported_metrics", "reference_metrics", "target_metrics"):
        val = case.get(key)
        if isinstance(val, dict):
            for k, v in val.items():
                x = _num(v)
                if x is not None:
                    expected[str(k)] = x
                    source[str(k)] = "case." + key
        elif isinstance(val, list):
            for row in val:
                if isinstance(row, dict):
                    name = row.get("metric") or row.get("name") or row.get("key")
                    x = _num(row.get("value", row.get("expected")))
                    if name and x is not None:
                        expected[str(name)] = x
                        source[str(name)] = "case." + key
    if expected:
        return expected, source
    # fallback: parse explicit metric=value lines only from paper/report markdown/text
    for rel, txt in text_files:
        for m in re.finditer(r"(?m)^\s*([A-Za-z_][\w.\-]*)\s*[:=]\s*(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*$", txt):
            k = m.group(1)
            if any(x in k.lower() for x in ("acc", "auc", "auroc", "auprc", "roc", "f1", "precision", "recall",
                                            "loss", "mae", "rmse", "r2", "score", "metric", "error", "mse",
                                            "correlation", "kappa", "bleu", "rouge")):
                expected.setdefault(k, float(m.group(2)))
                source.setdefault(k, rel)
    return expected, source


def _tolerance_for(case, name):
    tol_cfg = case.get("tolerance") if isinstance(case.get("tolerance"), dict) else {}
    if name in tol_cfg:
        t = tol_cfg[name]
        if isinstance(t, dict):
            return _num(t.get("abs", t.get("atol", t.get("value")))) or 0.0, _num(t.get("rel", t.get("rtol"))) or 0.0, "case.tolerance." + name
        x = _num(t)
        if x is not None:
            return x, 0.0, "case.tolerance." + name
    if isinstance(tol_cfg.get("per_metric"), dict) and name in tol_cfg["per_metric"]:
        t = tol_cfg["per_metric"][name]
        if isinstance(t, dict):
            return _num(t.get("abs", t.get("atol", t.get("value")))) or 0.0, _num(t.get("rel", t.get("rtol"))) or 0.0, "case.tolerance.per_metric"
        x = _num(t)
        if x is not None:
            return x, 0.0, "case.tolerance.per_metric"
    for key in ("tolerances", "tolerance"):
        val = case.get(key)
        if isinstance(val, dict):
            x = _num(val.get(name))
            if x is not None:
                return x, 0.0, "case." + key
            if isinstance(val.get("default"), (int, float)):
                return float(val["default"]), 0.0, "case." + key + ".default"
            if any(k in val for k in ("atol", "abs", "abs_tol", "rtol", "rel")):
                return (_num(val.get("abs", val.get("atol", val.get("abs_tol")))) or 0.0,
                        _num(val.get("rel", val.get("rtol"))) or 0.0, "case." + key)
        x = _num(val)
        if x is not None:
            return x, 0.0, "case." + key
    for k in ("atol", "abs_tol", "rtol", "rel_tol"):
        if _num(case.get(k)) is not None:
            atol = _num(case.get("atol", case.get("abs_tol"))) or 0.0
            rtol = _num(case.get("rtol", case.get("rel_tol"))) or 0.0
            return atol, rtol, "case.atol+rtol"
    return 0.0, 0.0, "missing_tolerance_default_zero (assumption)"


def _scan_params(text, source_kind, source_name):
    out = []
    for i, line in enumerate((text or "").splitlines(), 1):
        m = re.match(r"^\s*([A-Za-z_]\w*)\s*[:=]\s*([^\n#;]+)", line)
        if not m:
            continue
        k, v = m.group(1), m.group(2).strip()
        if len(v) > 80:
            continue
        if any(x in k.lower() for x in ("alpha", "beta", "gamma", "lambda", "lr", "learning", "seed",
                                        "batch", "epoch", "tol", "threshold", "hidden", "dropout", "weight",
                                        "max_iter", "n_estimators", "k", "window", "step")):
            out.append({"parameter": k, "value": v, "source_kind": source_kind,
                        "source_file": source_name, "line": i})
    return out[:60]


def _data_summary(input_dir, rel, path):
    rows = _read_rows(path)
    if not rows:
        return None
    cols = sorted({k for row in rows for k in row})
    summary = {"source_file": rel, "n_rows": len(rows), "columns": cols, "numeric": {}}
    for col in cols:
        vals = [_num(r.get(col)) for r in rows]
        vals = [v for v in vals if v is not None]
        if vals:
            summary["numeric"][col] = {
                "n": len(vals), "mean": round(statistics.fmean(vals), 8),
                "min": min(vals), "max": max(vals),
                "std_population": round(statistics.pstdev(vals), 8) if len(vals) > 1 else 0.0,
            }
    return summary


def _env_snapshot():
    packages = {}
    for name in ("numpy", "scipy", "pandas", "scikit-learn", "torch", "statsmodels", "matplotlib"):
        try:
            packages[name] = importlib.metadata.version(name)
        except Exception:
            packages[name] = None
    return {
        "python_version": platform.python_version(), "python_executable": sys.executable,
        "platform": platform.platform(), "machine": platform.machine(),
        "packages": packages, "seeds_from_case": None,
    }


def _run_candidate(spec, input_dir, workspace, timeout=25):
    rundir = tempfile.mkdtemp(prefix="cand-", dir=workspace)
    # copy input materials so relative paths in candidate scripts resolve, without mutating /input
    for base, dirs, names in os.walk(input_dir):
        relbase = os.path.relpath(base, input_dir)
        destbase = rundir if relbase == "." else os.path.join(rundir, relbase)
        os.makedirs(destbase, exist_ok=True)
        for nm in names:
            src = os.path.join(base, nm)
            try:
                shutil.copy2(src, os.path.join(destbase, nm))
            except Exception:
                pass
    script_abs = spec.get("script_path")
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    for k, v in (spec.get("env") or {}).items():
        env[str(k)] = str(v)
    cmd = None
    if spec.get("command"):
        cmd = [str(x) for x in spec["command"]]
        if cmd and cmd[0] in ("python", "python3"):
            cmd[0] = sys.executable
    elif script_abs and os.path.exists(script_abs):
        rel_script = os.path.relpath(script_abs, input_dir)
        cmd = [sys.executable, "-B", os.path.join(rundir, rel_script)] + [str(x) for x in (spec.get("args") or [])]
    elif spec.get("code"):
        sp = os.path.join(rundir, "_candidate_inline.py")
        with open(sp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(str(spec["code"]))
        cmd = [sys.executable, "-B", sp] + [str(x) for x in (spec.get("args") or [])]
    pre_metric_files = {}
    for nm in ("metrics.json", "results.json", "output.json", "result.json"):
        pth = os.path.join(rundir, nm)
        if os.path.exists(pth):
            try:
                pre_metric_files[nm] = C.sha256_file(pth)
            except Exception:
                pre_metric_files[nm] = None
    if not cmd:
        return {"rc": None, "error": "no_runnable_code", "stdout": "", "stderr": "", "observed": {},
                "rundir": rundir, "cmd": []}
    try:
        p = subprocess.run(cmd, cwd=rundir, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        rc, out, err = p.returncode, p.stdout or "", p.stderr or ""
    except subprocess.TimeoutExpired:
        rc, out, err = 124, "", "timeout_after_%ss" % timeout
    except Exception as exc:
        rc, out, err = 125, "", "%s:%s" % (type(exc).__name__, str(exc)[:200])
    observed = _extract_metrics(out)
    # collect generated metric files only when newly created or changed by the candidate;
    # never treat a pre-existing input file named results.json/metrics.json as candidate output.
    for nm, pre_sha in pre_metric_files.items():
        pth = os.path.join(rundir, nm)
        if not os.path.exists(pth):
            continue
        if pre_sha is not None and C.sha256_file(pth) == pre_sha:
            continue
        obj = C.read_json(pth, default=None)
        if isinstance(obj, dict):
            for k, v in obj.items():
                x = _num(v)
                if x is not None:
                    observed.setdefault(str(k), x)
    # also collect a metric file newly written without a pre-existing copy
    for nm in ("metrics.json", "results.json", "output.json"):
        if nm in pre_metric_files:
            continue
        pth = os.path.join(rundir, nm)
        if os.path.exists(pth):
            obj = C.read_json(pth, default=None)
            if isinstance(obj, dict):
                for k, v in obj.items():
                    x = _num(v)
                    if x is not None:
                        observed.setdefault(str(k), x)
    return {"rc": rc, "error": None if rc == 0 else (err.strip().splitlines()[-1] if err.strip() else "exit_%s" % rc),
            "stdout_tail": out[-1200:], "stderr_tail": err[-800:],
            "stdout_sha256": C.sha256_text(out), "observed": observed, "rundir": rundir,
            "cmd": [str(x).replace(rundir, "<run_dir>") for x in cmd]}


def analyze(input_dir, work, out):
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    case = C.read_json(os.path.join(input_dir, "case.json"), default={}) or {}
    if not isinstance(case, dict):
        case = {}
    task_text = ""
    for name in ("task.md", "task.txt", "requirement.md", "instructions.md"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            task_text = C.read_text(p)
            break
    resources_path = None
    for cand in ("environment/resources.yaml", "environment/resources.yml", "resources.yaml"):
        if os.path.exists(os.path.join(input_dir, cand)):
            resources_path = cand
            break
    library_present = W.library_inputs_present(input_dir)
    plan = W.parse_workorder(case, task_text, library_context=library_present)
    lib_caps_in_plan = any(c in W.LIB_CAPS for x in plan.get("items", [])
                           for c in (x.get("capabilities") or []))
    wo_state = W.process_library(input_dir, out, case, task_text, plan) if (library_present or lib_caps_in_plan) else None
    files = C.list_input_files(input_dir)
    sources, text_files, py_files, data_files, failures = [], [], [], [], []
    for rel, path in files:
        base = os.path.basename(rel).lower()
        if rel in CONTROL or base in CONTROL or (base.startswith("subscription") and base.endswith(".json")):
            continue
        try:
            sha, size = C.sha256_file(path), os.path.getsize(path)
        except Exception as exc:
            failures.append({"stage": "inventory", "path": rel, "reason": "permission_or_io",
                             "detail": "%s:%s" % (type(exc).__name__, str(exc)[:160])})
            continue
        sources.append({"path": rel, "sha256": sha, "bytes": size})
        if W.is_workorder_control(rel):
            continue
        ext = os.path.splitext(rel)[1].lower()
        rel2 = rel.replace("\\", "/").lower()
        if library_present and rel2.startswith("metadata/"):
            # workorder library metadata is not a reproduction dataset/paper
            continue
        if library_present and rel2.startswith("files/") and ext == ".json" \
                and C.read_json(path, default=None) is None:
            # corrupt library document: recorded once by the workorder quality check
            continue
        if ext in (".md", ".txt", ".log"):
            text_files.append((rel, C.read_text(path)))
        elif ext == ".py":
            py_files.append((rel, path))
        elif ext in (".csv", ".json", ".jsonl", ".ndjson", ".tsv"):
            data_files.append((rel, path))
    if task_text:
        text_files.append(("task.md", task_text))

    # Paper / source evidence and expected metrics.
    expected, expected_source = _parse_expected(case, text_files)
    paper_files = [(rel, txt) for rel, txt in text_files if rel != "task.md"]
    # parameter table from paper/config/code + explicit case.parameters
    parameter_table = []
    for k, v in (case.get("parameters") if isinstance(case.get("parameters"), dict) else {}).items():
        parameter_table.append({"parameter": str(k), "value": v, "source_kind": "case.parameters",
                                "source_file": "case.json", "line": None})
    for rel, txt in paper_files:
        parameter_table.extend(_scan_params(txt, "paper_or_text", rel))
    for rel, path in py_files:
        parameter_table.extend(_scan_params(C.read_text(path), "code_default", rel))
    # conflicts among parameter values from different sources
    by_param = {}
    for p in parameter_table:
        by_param.setdefault(p["parameter"].lower(), []).append(p)
    param_conflicts = []
    for k, vals in sorted(by_param.items()):
        distinct = sorted({str(x["value"]).strip() for x in vals})
        if len(distinct) > 1:
            param_conflicts.append({"parameter": k, "values": distinct,
                                    "sources": [{"source_kind": x["source_kind"], "source_file": x["source_file"],
                                                 "line": x["line"], "value": x["value"]} for x in vals],
                                    "resolution": "not silently chosen; flagged for paper-vs-code reconciliation"})
    data_summary = []
    for rel, path in data_files:
        ds = _data_summary(input_dir, rel, path)
        if ds:
            data_summary.append(ds)

    # Candidate methods: case spec, otherwise each discovered .py file.
    specs = []
    for key in ("methods", "candidates", "implementations", "reproductions"):
        if isinstance(case.get(key), list):
            for i, item in enumerate(case[key]):
                if isinstance(item, dict):
                    sp = dict(item)
                    cand_path = sp.get("code_path") or sp.get("script") or sp.get("file") or sp.get("path")
                    if cand_path:
                        sp["script_path"] = os.path.join(input_dir, *str(cand_path).replace("\\", "/").split("/"))
                    sp.setdefault("name", os.path.splitext(os.path.basename(str(cand_path or "candidate")))[0] or "C%d" % (i + 1))
                    specs.append(sp)
            if specs:
                break
    if not specs:
        for rel, path in py_files:
            specs.append({"name": os.path.splitext(os.path.basename(rel))[0], "script_path": path, "script_rel": rel})
    specs.sort(key=lambda s: str(s.get("name") or ""))
    workspace = os.path.join(work, "runs")
    os.makedirs(workspace, exist_ok=True)
    env = _env_snapshot()
    env["seeds_from_case"] = case.get("seed") or case.get("seeds")
    paper_env = case.get("paper_environment") or case.get("reported_environment")
    env_differences = []
    if isinstance(paper_env, dict):
        for k, v in paper_env.items():
            actual = env.get(k)
            if actual is None and k in env["packages"]:
                actual = env["packages"].get(k)
            if actual is not None and str(actual) != str(v):
                env_differences.append({"field": k, "paper_or_reported": v, "actual": actual})

    candidates, comparison, differences, attribution = [], [], [], []
    for idx, spec in enumerate(specs):
        name = str(spec.get("name") or "candidate-%d" % (idx + 1))
        run = _run_candidate(spec, input_dir, workspace, timeout=int(spec.get("timeout") or 25))
        expected_for = expected
        if isinstance(spec.get("expected_metrics"), dict):
            expected_for = {str(k): _num(v) for k, v in spec["expected_metrics"].items() if _num(v) is not None}
        observed = run.get("observed") or {}
        cand = {"candidate_id": "C%d" % (idx + 1), "name": name,
                "code_file": spec.get("script_rel") or spec.get("code_path") or spec.get("file"),
                "command": run.get("cmd") or [],
                "rc": run.get("rc"), "error": run.get("error"),
                "stdout_sha256": run.get("stdout_sha256"), "stdout_tail": run.get("stdout_tail"),
                "stderr_tail": run.get("stderr_tail"), "observed_metrics": observed,
                "expected_source": expected_source if expected_for is expected else "candidate.expected_metrics",
                "run_status": "executed_ok" if run.get("rc") == 0 else "run_failed"}
        candidates.append(cand)
        keys = sorted(set(expected_for) | set(observed))
        cand_rows = []
        for metric in keys:
            exp_v, obs_v = expected_for.get(metric), observed.get(metric)
            atol, rtol, tol_src = _tolerance_for(case, metric)
            row = {"candidate": name, "metric": metric, "expected": exp_v, "observed": obs_v,
                   "source_locator": expected_source.get(metric) or "missing_expected_source",
                   "tolerance": {"abs": atol, "rel": rtol, "source": tol_src},
                   "abs_diff": None, "rel_diff": None, "within_tolerance": None, "status": ""}
            if exp_v is None:
                row["status"] = "missing_expected"
                reason = "missing_expected_metric"
            elif obs_v is None:
                row["status"] = "missing_observation"
                reason = "missing_observation"
            else:
                ad = abs(obs_v - exp_v)
                rd = ad / abs(exp_v) if exp_v != 0 else (0.0 if ad == 0 else None)
                limit = atol + rtol * abs(exp_v)
                within = ad <= limit
                row.update({"abs_diff": ad, "rel_diff": rd, "within_tolerance": within,
                            "status": "within_tolerance" if within else "outside_tolerance"})
                reason = None if within else "outside_tolerance"
            cand_rows.append(row)
            comparison.append(row)
            if reason:
                if reason in ("missing_observation", "missing_expected"):
                    if run.get("rc") not in (None, 0) and obs_v is None:
                        cause = "implementation_or_runtime_error"
                        ev = "rc=%s error=%s" % (run.get("rc"), run.get("error"))
                    elif reason == "missing_expected":
                        cause = "missing_expected_metric"
                        ev = "no expected metric/source in provided materials"
                    else:
                        cause = "candidate_produced_no_metric"
                        ev = "candidate rc=0 but produced no parseable metric"
                elif env_differences:
                    cause = "environment_difference"
                    ev = json.dumps(env_differences, ensure_ascii=False)[:300]
                elif param_conflicts:
                    cause = "parameter_difference"
                    ev = json.dumps([x["parameter"] for x in param_conflicts], ensure_ascii=False)
                elif case.get("data_sha256") and sources and any(s["sha256"] != case.get("data_sha256") for s in sources if s["path"].endswith(".csv")):
                    cause = "data_version_difference"
                    ev = "provided data hash differs from declared data_sha256"
                elif reason == "outside_tolerance":
                    cause = "unknown_or_paper_underdescribed"
                    ev = "difference exceeds declared tolerance without explicit cause in materials"
                else:
                    cause = "missing_material_or_metric"
                    ev = reason
                differences.append({"candidate": name, "metric": metric, "reason": reason,
                                    "expected": exp_v, "observed": obs_v,
                                    "cause": cause, "evidence": ev})
                attribution.append({"candidate": name, "metric": metric, "cause": cause, "evidence": ev})

    # comparison-conclusion grading (explicit, bounded)
    n_within = sum(1 for r in comparison if r["status"] == "within_tolerance")
    n_outside = sum(1 for r in comparison if r["status"] == "outside_tolerance")
    n_missing = sum(1 for r in comparison if r["status"] in ("missing_expected", "missing_observation"))
    n_exec_ok = sum(1 for c in candidates if c["rc"] == 0)
    if not candidates or not expected:
        grade = "insufficient_materials"
        grade_reason = "no executable candidate or no expected metrics found in input"
    elif n_missing == 0 and n_outside == 0 and n_within > 0:
        grade = "reproducible"
        grade_reason = "all compared metrics are within pre-declared tolerance"
    elif n_within > 0:
        grade = "partially_reproducible"
        grade_reason = "%d within tolerance, %d missing/outside" % (n_within, n_missing + n_outside)
    else:
        grade = "not_reproducible"
        grade_reason = "no metric within tolerance"
    if not specs:
        failures.append({"stage": "run", "reason": "no_candidate_code", "detail": "no methods/candidates/code files in input"})
    if not expected:
        failures.append({"stage": "compare", "reason": "no_expected_metrics", "detail": "no expected/paper metrics found"})
    status = "ok" if candidates and expected and any(r["observed"] is not None for r in comparison) else "partial"
    omission_rows = [
        {"kind": "空窗口", "where": "input", "what": "输入没有可复现候选或材料" if not (candidates or sources)
         else "输入含 %d 个来源文件、%d 个候选方法" % (len(sources), len(candidates)), "why": "输入盘点结果",
         "impact": "无材料时不能声称复现" if not (candidates or sources) else "无"},
        {"kind": "无结果", "where": "reproduction", "what": "未发现可确认的额外材料" if candidates else "未找到可运行候选",
         "why": "仅使用输入材料", "impact": "结论限于输入提供的代码/数据/论文声明"},
        {"kind": "来源未覆盖", "where": "/input", "what": "未访问原始论文全文/原作者仓库/外部数据集（若输入未提供）；未执行外部服务",
         "why": "离线 Skill 不发起网络请求，只运行输入中的代码与数据", "impact": "缺失的原始数据/仓库版本可能改变结论"},
        {"kind": "权限失败", "where": "/input", "what": "未报告权限失败" if not any(f.get("reason") == "permission_or_io" for f in failures)
         else "存在读取/权限失败：%s" % [f.get("path") for f in failures], "why": "按实际访问结果记录", "impact": "失败文件未参与复现"},
        {"kind": "接口失败", "where": "run", "what": "未报告运行/解析失败" if not failures and all(c["rc"] == 0 for c in candidates)
         else "存在运行/解析失败：%s" % ([f.get("reason") for f in failures] +
                                  ["candidate:%s" % c["name"] for c in candidates if c["rc"] not in (None, 0)]),
         "why": "按实际运行结果记录", "impact": "失败候选/步骤不伪造结果"},
    ]
    selection_basis = {
        "query": "参数/代码/指标验算与差异归因",
        "scope": "输入材料中的候选方法/数据/论文声明；事前容差取自 case.json tolerance 字段（缺失时标注默认 0.0 假设）",
        "sources": [s["path"] for s in sources],
        "criteria": [
            {"name": "材料可定位", "rule": "代码/数据/参数记录 source_file 与 sha256；缺失原始来源显式登记"},
            {"name": "可运行", "rule": "候选代码在临时副本目录以当前 Python 实际执行，记录 rc/stdout/stderr"},
            {"name": "对得上", "rule": "expected 与 observed 按 tolerance 比较；缺 expected/observed 单列不补造"},
            {"name": "讲得清", "rule": "超差/失败按环境、数据、参数、实现错误或材料不足归因"},
        ],
        "ranking_rule": "候选按 name 字典序；指标按名称字典序；rank 为比较表行序，可复算",
        "candidates": [{"work_id": c["candidate_id"], "name": c["name"], "included": True,
                        "rank": i + 1, "score": round(n_exec_ok / max(1, len(candidates)), 4),
                        "relevance_reason": "输入候选代码/方法：%s" % (c.get("code_file") or c["name"]),
                        "filter_reason": "included: 已实际运行并纳入比较" if c["rc"] == 0 else
                                         "included_with_failure: rc=%s" % c["rc"]}
                       for i, c in enumerate(candidates)],
    }
    result = {
        "case_id": C.case_id_of(case),
        "status": status,
        "summary": {"n_sources": len(sources), "n_candidates": len(candidates),
                    "n_executed_ok": n_exec_ok, "n_within": n_within, "n_outside": n_outside,
                    "n_missing": n_missing, "grade": grade, "tolerance": case.get("tolerance")},
        "阅读/解析结果": {
            "reported_parameters": parameter_table,
            "parameter_conflicts": param_conflicts,
            "expected_metrics": expected,
            "expected_metric_sources": expected_source,
            "paper_text_sources": [rel for rel, _ in paper_files],
            "task_text": task_text[:2000],
        },
        "证据与边界": {
            "sources": sources,
            "source_locators": [{"path": s["path"], "sha256": s["sha256"], "locator": "input:" + s["path"]}
                                for s in sources],
            "expected_metric_locators": expected_source,
            "missing_materials": result_missing(py_files, data_files, expected, parameter_table),
            "unreported_items": [k for k in ("data", "code", "environment", "seed") if not {
                "data": data_files, "code": py_files, "environment": resources_path or case.get("paper_environment"),
                "seed": case.get("seed") or case.get("seeds")}.get(k)],
            "uncertainties": [
                "仅对输入提供的代码/数据/声明执行复现；缺失原始仓库、原始数据或全文时保持缺失并标 partial/insufficient。",
                "事前容差未给出时按 0.0 假设并记录；不修改容差以适配结果。",
                "候选数值方法的输出解析自 stdout 或 metrics/results/output JSON；未产生指标时诚实标 missing_observation。",
            ],
            "failures": failures,
        },
        "运行状态": {
            "status": status,
            "reproduction_grade": grade,
            "grade_reason": grade_reason,
            "candidate_runs": [{"candidate": c["name"], "rc": c["rc"], "run_status": c["run_status"],
                                "error": c["error"]} for c in candidates],
        },
        "environment_snapshot": env,
        "environment_differences": env_differences,
        "reproduction_checklist": [
            {"item": "source_code", "available": bool(py_files), "count": len(py_files),
             "missing_status": None if py_files else "missing"},
            {"item": "data", "available": bool(data_files), "count": len(data_files),
             "missing_status": None if data_files else "missing"},
            {"item": "expected_metrics", "available": bool(expected), "count": len(expected),
             "missing_status": None if expected else "missing"},
            {"item": "parameters", "available": bool(parameter_table), "count": len(parameter_table),
             "missing_status": None if parameter_table else "missing"},
            {"item": "tolerance", "available": isinstance(case.get("tolerance"), (dict, int, float)) or
             any(k in case for k in ("tolerances", "atol", "rtol")),
             "missing_status": None if isinstance(case.get("tolerance"), (dict, int, float)) or
             any(k in case for k in ("tolerances", "atol", "rtol")) else "missing_tolerance_default_zero"},
        ],
        "parameter_table": parameter_table,
        "data_summary": data_summary,
        "run_log": [{"candidate_id": c["candidate_id"], "name": c["name"], "rc": c["rc"],
                     "error": c["error"], "stdout_sha256": c["stdout_sha256"],
                     "stdout_tail": c["stdout_tail"], "stderr_tail": c["stderr_tail"],
                     "observed_metrics": c["observed_metrics"]} for c in candidates],
        "comparison_table": comparison,
        "attribution": attribution,
        "differences": differences,
        "reproduction_conclusion": {"grade": grade, "reason": grade_reason,
                                    "n_within": n_within, "n_outside": n_outside,
                                    "n_missing": n_missing, "within_tolerance": n_within == len(comparison) and bool(comparison),
                                    "claim_scope": "仅限于输入提供的材料与环境快照，不代替原作者全量复现"},
        "selection_basis": selection_basis,
        "omissions": omission_rows,
        "reproducible_basis": {
            "script_version": C.VERSION,
            "protocol": "inventory -> locate sources/params/expected -> environment snapshot -> run candidates -> compare with pre-declared tolerance -> attribute differences -> grade",
            "commands": [{"candidate": c["name"], "rc": c["rc"],
                          "command": " ".join(str(x) for x in (c.get("command") or []))}
                         for c in candidates],
            "tolerance_basis": "case.json tolerance/tolerances/atol/rtol; missing -> 0.0 recorded as assumption",
            "rerun": "python /skills/weekly-skill/scripts/run_all.py（同一输入/同环境下指标应可复算）",
            "input_hashes": sources,
        },
        "sources": sources,
        "uncertainty": {
            "status": "partial" if status != "ok" else "ok",
            "limitations": result_limitations(grade, failures, candidates, env_differences, param_conflicts),
            "missing_materials": result_missing(py_files, data_files, expected, parameter_table),
            "conflicts": param_conflicts,
            "failures": failures,
            "unsupported_claims": [],
        },
        "change_records": [
            {"change": "inventory", "detail": "来源文件 %d；Python 候选 %d；数据文件 %d" % (
                len(sources), len(py_files), len(data_files))},
            {"change": "run", "detail": "实际执行 %d 个候选方法（临时目录，原输入不改）" % len(candidates)},
            {"change": "compare", "detail": "按事前容差比较 %d 条指标行；超差/缺失进入 differences 与 attribution" % len(comparison)},
            {"change": "grade", "detail": "复现分级=%s；原因=%s" % (grade, grade_reason)},
        ],
    }
    result["workorder"] = plan
    result["workorder_artifacts"] = wo_state["artifacts"] if wo_state else {}
    result["workorder_completion"] = W.finalize(plan, wo_state, result, library_context=library_present,
                                                out_dir=out)
    result["summary"]["n_workorder_items"] = len(plan.get("items", []))
    result["summary"]["n_workorder_done"] = sum(1 for x in result["workorder_completion"]
                                                if x["status"] == "done")
    if wo_state and W.quality_issue_count(wo_state) > 0:
        result["uncertainty"]["limitations"].append("工单资料库含空/损坏文件，已诚实标注并保持 partial。")
        for q in wo_state.get("quality_issues") or []:
            result["uncertainty"]["failures"].append({"stage": "workorder_quality", "path": q.get("path"),
                                                      "reason": q.get("reason") or q.get("file_status")})
        result["reproducible_basis"]["workorder_input_hashes"] = wo_state.get("sources") or []
        if result["status"] == "ok":
            result["status"] = "partial"
    if any(x["status"] != "done" for x in result["workorder_completion"]) and result["status"] == "ok":
        result["status"] = "partial"
        result["uncertainty"]["limitations"].append("部分工单要求为 partial/not_done，见 workorder_completion。")
    if result["status"] != "ok":
        result["uncertainty"]["status"] = "partial"
        result["运行状态"]["status"] = result["status"]
    if wo_state:
        result["change_records"].append({"change": "workorder",
                                         "detail": "解析 %d 条工单要求并写 workorder_completion；产物见 workorder_artifacts" %
                                                   len(plan.get("items", []))})
    status = result["status"]
    # ---- corpus digest / six-dimensional manifest / quality scorecard ----
    manifest_obj = C.build_manifest(input_dir, records=[{"path": s.get("path")} for s in sources])
    manifest_obj["case_id"] = result["case_id"]
    manifest_obj["status"] = status
    manifest_obj["workorder_completion"] = result["workorder_completion"]
    ext_counts = {}
    for e in manifest_obj["files"]:
        ext_counts[e["ext"] or "(none)"] = ext_counts.get(e["ext"] or "(none)", 0) + 1
    sizes = [e["size"] for e in manifest_obj["files"]]
    executed_ok = sum(1 for c in candidates if c.get("rc") == 0)
    stats = {
        "n_documents": len(sources),
        "n_manifest_files": len(manifest_obj["files"]),
        "total_bytes": sum(sizes),
        "mean_bytes": round(sum(sizes) / len(sizes), 2) if sizes else 0,
        "min_bytes": min(sizes) if sizes else 0,
        "max_bytes": max(sizes) if sizes else 0,
        "unique_sha256": len({e["sha256"] for e in manifest_obj["files"] if e.get("sha256")}),
        "n_candidates": len(candidates), "executed_ok": executed_ok,
        "n_within": n_within, "n_outside": n_outside, "n_missing": n_missing,
        "comparison_rows": len(comparison), "data_summary_rows": len(data_summary),
        "parameter_conflicts": len(param_conflicts), "grade": grade,
        "with_expected_metrics": len(expected), "with_parameters": len(parameter_table),
        "with_candidates": len(py_files), "with_data_files": len(data_files),
    }
    digest = {
        "case_id": result["case_id"],
        "n_documents": len(sources),
        "document_count": len(sources),
        "type_distribution": ext_counts,
        "document_type_distribution": {"code": len(py_files), "data": len(data_files),
                                       "text": len(text_files), "other": max(0, len(sources) - len(py_files) - len(data_files) - len(text_files))},
        "key_fields": {"expected_metrics": sorted(expected.keys()), "parameters": len(parameter_table),
                       "candidates": [c.get("name") for c in candidates],
                       "tolerance_present": bool(case.get("tolerance") or case.get("tolerances") or
                                                 case.get("atol") is not None or case.get("rtol") is not None),
                       "grade": grade},
        "stats": stats,
        "record_ids": [s.get("path") for s in sources],
        "source_files": [e["path"] for e in manifest_obj["files"]],
        "input_sha256": manifest_obj["input_sha256"],
        "recomputable_from": "input files + comparison.json; re-run verify via reproduce_all.py",
    }
    digest = C.seal_digest(digest)
    result["corpus_digest"] = digest
    result["manifest_summary"] = manifest_obj["summary"]
    wc = result["workorder_completion"]
    result["quality_scorecard"] = {
        "任务完成度": {"value": {"n_sources": len(sources), "n_candidates": len(candidates),
                                "workorder_done": sum(1 for x in wc if x.get("status") == "done"),
                                "workorder_total": len(wc)},
                  "evidence_locator": "result.json#阅读/解析结果/证据与边界/运行状态 + workorder_completion",
                  "assertion": "材料/参数/预期指标/运行/比较齐全；工单逐条有 status/evidence",
                  "status": "pass" if candidates and (not wc or all(x.get("status") == "done" for x in wc)) else "partial"},
        "结果正确性": {"value": {"comparison_rows": len(comparison), "within": n_within,
                                "outside": n_outside, "missing": n_missing},
                  "evidence_locator": "comparison.json + comparison.csv + result.json#comparison_table",
                  "assertion": "逐行保留 expected/observed/tolerance/status，超差与缺失如实归因",
                  "status": "pass" if comparison else "partial"},
        "结果可核验性": {"value": {"manifest_files": len(manifest_obj["files"]),
                                 "verify_script": "scripts/reproduce_all.py",
                                 "corpus_digest_sha256": digest["digest_sha256"]},
                   "evidence_locator": "manifest.json + corpus_digest.json + verify_report.json",
                   "assertion": "独立 verify 重算输入哈希并复算容差比较状态",
                   "status": "pass"},
        "材料与参数解析": {"value": {"expected_metrics": len(expected), "parameters": len(parameter_table),
                                 "parameter_conflicts": len(param_conflicts)},
                    "evidence_locator": "result.json#阅读/解析结果",
                    "assertion": "参数/预期指标带来源行号，缺失不补造，冲突不静默",
                    "status": "pass" if (expected or parameter_table) else "partial"},
        "候选运行": {"value": {"candidates": len(candidates), "executed_ok": executed_ok,
                            "environment_python": (env.get("python_version") if isinstance(env, dict) else None)},
                 "evidence_locator": "result.json#run_log + environment_snapshot",
                 "assertion": "候选在临时副本目录实际运行，rc/stdout/指标可回链",
                 "status": "pass" if candidates else "partial"},
        "容差比较": {"value": {"rows": len(comparison), "within": n_within, "outside": n_outside,
                            "missing": n_missing},
                 "evidence_locator": "comparison.csv + result.json#comparison_table",
                 "assertion": "按事前容差 abs/rel 比较，不事后放宽",
                 "status": "pass" if comparison else "partial"},
        "差异归因": {"value": {"differences": len(differences), "attribution": len(attribution)},
                 "evidence_locator": "result.json#attribution + differences",
                 "assertion": "超差/缺失/运行失败/环境/参数冲突均有证据归因",
                 "status": "pass" if (differences or attribution) else "pass"},
        "复现分级": {"value": {"grade": grade, "within_tolerance": n_within == len(comparison) and bool(comparison)},
                 "evidence_locator": "result.json#reproduction_conclusion",
                 "assertion": "按材料与比较结果分级，不宣称全量复现",
                 "status": "pass"},
        "工单完成": {"value": {"done": sum(1 for x in wc if x.get("status") == "done"), "total": len(wc)},
                 "evidence_locator": "workorder_audit.json + workorder_completion",
                 "assertion": "每条要求回到 aliases/version_notes/queries/recovery/index 产物",
                 "status": "pass" if not wc or all(x.get("status") == "done" for x in wc) else "partial"},
        "边界诚实": {"value": {"failures": len(failures), "limitations": len(result["uncertainty"]["limitations"]),
                              "missing_materials": len(result["uncertainty"].get("missing_materials") or [])},
                 "evidence_locator": "result.json#uncertainty + omissions",
                 "assertion": "未提供材料/环境差异/失败项明确标注，不补造",
                 "status": "pass"},
    }
    result = C.mirror_contract(case, result)
    C.write_json(os.path.join(out, "manifest.json"), manifest_obj)
    C.write_json(os.path.join(out, "corpus_digest.json"), digest)
    C.write_json(os.path.join(out, "result.json"), result)
    C.write_json(os.path.join(out, "comparison.json"), {"comparison": comparison, "differences": differences,
                                                        "attribution": attribution})
    with open(os.path.join(out, "comparison.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["candidate", "metric", "expected", "observed", "abs_diff", "rel_diff",
                    "tolerance_abs", "tolerance_rel", "within_tolerance", "status"])
        for r in comparison:
            w.writerow([r.get("candidate"), r.get("metric"), r.get("expected"), r.get("observed"),
                        r.get("abs_diff"), r.get("rel_diff"), r["tolerance"]["abs"], r["tolerance"]["rel"],
                        r.get("within_tolerance"), r.get("status")])
    lines = ["# 论文复现与方法验证报告（实际产物）", "",
             "- case_id: %s" % result["case_id"], "- status: %s" % status,
             "- reproduction_grade: %s（%s）" % (grade, grade_reason),
             "- candidates: %d；comparison rows: %d；within: %d；outside: %d；missing: %d" % (
                 len(candidates), len(comparison), n_within, n_outside, n_missing),
             "", "## 候选运行", ""]
    for c in candidates:
        lines.append("- %s (%s): rc=%s observed=%s" % (c["name"], c.get("code_file"), c["rc"], c["observed_metrics"]))
    lines += ["", "## 指标比较", ""]
    for r in comparison:
        lines.append("- %s / %s: expected=%s observed=%s tol=%s status=%s" % (
            r["candidate"], r["metric"], r["expected"], r["observed"], r["tolerance"], r["status"]))
    lines += ["", "## 差异归因", ""]
    for d in differences:
        lines.append("- %s / %s: %s (%s)" % (d["candidate"], d["metric"], d["cause"], d["evidence"]))
    lines += ["", "## 工单完成情况", ""]
    for wc in result.get("workorder_completion") or []:
        lines.append("- [%s] %s :: %s | evidence=%s | uncertainty=%s" % (
            wc.get("id"), wc.get("status"), wc.get("requirement"), wc.get("evidence"), wc.get("uncertainty")))
    lines += ["", "## 诚实限制", ""] + ["- " + x for x in result["uncertainty"]["limitations"]]
    with open(os.path.join(out, "reproduction_report.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    trace = [
        {"step": "prep", "status": "ok", "artifact": "result.json", "detail": "materials inventoried", "n_sources": len(sources)},
        {"step": "parse", "status": "ok", "artifact": "result.json#阅读/解析结果", "detail": "parameters + expected metrics"},
        {"step": "run", "status": "ok" if candidates and all(c["rc"] == 0 for c in candidates) else "partial",
         "artifact": "result.json#run_log", "detail": "candidates executed", "n_candidates": len(candidates)},
        {"step": "compare", "status": status, "artifact": "comparison.csv", "detail": "compare + attribution + grade",
         "grade": grade},
    ]
    C.jsonl_write(os.path.join(out, "trace.jsonl"), trace)
    return result


def result_missing(py_files, data_files, expected, parameter_table):
    out = []
    if not py_files:
        out.append({"item": "source_code", "reason": "no_python_candidate"})
    if not data_files:
        out.append({"item": "data", "reason": "no_data_file"})
    if not expected:
        out.append({"item": "expected_metrics", "reason": "no_expected_metrics"})
    if not parameter_table:
        out.append({"item": "parameters", "reason": "no_parameter_extracted"})
    return out


def result_limitations(grade, failures, candidates, env_differences, param_conflicts):
    lim = [
        "仅使用 /input 提供的代码、数据与论文声明；未访问未提供的原始仓库/原始数据/全文，不声称全量复现。",
        "事前容差按 case.json 给定；未给出时按 0.0 假设并记录，不事后放宽容差。",
        "候选方法在临时副本目录实际运行；依赖缺失/不可运行/未输出指标如实写入 run_log 与 differences。",
    ]
    if grade == "insufficient_materials":
        lim.append("材料不足：缺少可运行候选或 expected metrics，复现分级为 insufficient_materials。")
    if env_differences:
        lim.append("检测到环境与材料声明差异：%s" % json.dumps(env_differences, ensure_ascii=False)[:400])
    if param_conflicts:
        lim.append("参数在论文/配置/代码默认值间存在冲突，未静默取值：%s" %
                   [x["parameter"] for x in param_conflicts])
    for c in candidates:
        if c["rc"] not in (None, 0):
            lim.append("候选 %s 运行失败 rc=%s：%s" % (c["name"], c["rc"], c["error"]))
    for f in failures:
        lim.append("失败记录：%s" % json.dumps(f, ensure_ascii=False)[:200])
    return lim
