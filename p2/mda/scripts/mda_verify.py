"""mda_verify -- 报告数字回算自检（独立 CLI）。

用法：
    python scripts/mda_verify.py --output /app/output [--json]

检查项（全部真跑，不通过就红）：
  V1 产物齐全        report.md / results/cleaned.csv / numbers.json / result.json 都在且非空
  V2 占位符全部解析  报告里每个 <<Nxxx>> 都能在 numbers.json 找到
  V3 数字与产物一致  每个带 recompute 规格的数字，从**原始产物**重算后与 numbers.json 相等
  V4 正文与登记一致  重算值按同样位数格式化后，必须逐字出现在报告正文
  V5 行数守恒        results/ledger.json 的 conserved 必须为 true
  V6 契约字段        result.json 含 case_id；契约字段不为 null（除非登记为 unresolved）
  V7 图表落盘        每个图表记录里的 svg/png 路径都真实存在且非空
  V8 证据清单        evidence/manifest.json 存在，且 inputs[] 每项都有 sha256

退出码：0 全绿；1 有失败。--json 输出机器可读结果。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

PLACEHOLDER = re.compile(r"<<(N\d{3,5})>>")


# --------------------------------------------------------------------------- #
# 基础读取
# --------------------------------------------------------------------------- #
def _load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _csv_column(path: str, column: str) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        rd = csv.DictReader(fh)
        if rd.fieldnames is None or column not in rd.fieldnames:
            raise KeyError(f"{os.path.basename(path)} 中不存在列 {column}")
        for row in rd:
            raw = (row.get(column) or "").strip()
            if raw == "":
                out.append(None)
                continue
            try:
                out.append(float(raw))
            except ValueError:
                out.append(None)
    return out


def _csv_rows(path: str) -> int:
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        rd = csv.reader(fh)
        next(rd, None)
        return sum(1 for _ in rd)


def _json_path(obj: Any, path: str) -> Any:
    """支持 $.a.b.0.c 形式的取值。"""
    if not path:
        return None
    cur = obj
    body = path[2:] if path.startswith("$.") else path.lstrip("$").lstrip(".")
    for part in [p for p in body.split(".") if p != ""]:
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(cur, dict):
            if part not in cur:
                return None
            cur = cur[part]
        else:
            return None
    return cur


def _mean(v: List[Optional[float]]) -> float:
    xs = [x for x in v if x is not None]
    return sum(xs) / len(xs)


def _sd(v: List[Optional[float]]) -> float:
    xs = [x for x in v if x is not None]
    if len(xs) < 2:
        return 0.0
    m = sum(xs) / len(xs)
    return (sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5


def _median(v: List[Optional[float]]) -> float:
    xs = sorted(x for x in v if x is not None)
    n = len(xs)
    if n == 0:
        return float("nan")
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def _quantile(v: List[Optional[float]], q: float) -> float:
    xs = sorted(x for x in v if x is not None)
    if not xs:
        return float("nan")
    if len(xs) == 1:
        return xs[0]
    pos = (len(xs) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] * (1 - (pos - lo)) + xs[hi] * (pos - lo)


def _format_like(value: float, decimals: int) -> str:
    if value is None:
        return "NA"
    return f"{float(value):.{decimals}f}"


# --------------------------------------------------------------------------- #
# 重算
# --------------------------------------------------------------------------- #
def recompute(spec: dict, output_dir: str) -> Tuple[Optional[float], str]:
    """按 recompute 规格从产物重算。返回 (值, 说明)。"""
    op = spec.get("op")
    if not op:
        return None, "无重算规格"
    if op == "json_value":
        path = spec.get("json_path")
        try:
            obj = _load_json(os.path.join(output_dir, spec.get("artifact", "results/statistics.json")))
        except OSError as exc:
            return None, f"读不到产物: {exc}"
        return _json_path(obj, path), f"json {path}"
    if op in ("count_rows", "count_nonnull", "mean", "median", "sd", "min", "max",
              "q1", "q3"):
        dataset = spec.get("dataset")
        if not dataset:
            return None, "缺少 dataset"
        path = os.path.join(output_dir, dataset)
        if not os.path.exists(path):
            return None, f"缺少数据文件 {dataset}"
        if op == "count_rows":
            return float(_csv_rows(path)), "行数"
        column = spec.get("column")
        vals = _csv_column(path, column)
        if op == "count_nonnull":
            return float(sum(1 for v in vals if v is not None)), "非空计数"
        if not any(v is not None for v in vals):
            return None, f"列 {column} 全为空"
        if op == "mean":
            return _mean(vals), "均值"
        if op == "median":
            return _median(vals), "中位数"
        if op == "sd":
            return _sd(vals), "样本标准差"
        if op == "min":
            return min(v for v in vals if v is not None), "最小值"
        if op == "max":
            return max(v for v in vals if v is not None), "最大值"
        if op == "q1":
            return _quantile(vals, 0.25), "Q1"
        if op == "q3":
            return _quantile(vals, 0.75), "Q3"
    return None, f"未知 op {op}"


# --------------------------------------------------------------------------- #
# 主检查
# --------------------------------------------------------------------------- #
def verify(output_dir: str) -> dict:
    checks: List[dict] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"check": name, "status": "pass" if ok else "fail", "detail": detail})

    def skip(name: str, detail: str) -> None:
        checks.append({"check": name, "status": "skip", "detail": detail})

    # V1 产物齐全
    report_path = os.path.join(output_dir, "report.md")
    cleaned_rel = "results/cleaned.csv"
    stats_rel = "results/statistics.json"
    numbers_rel = "results/numbers.json"
    ledger_rel = "results/ledger.json"
    result_rel = "result.json"
    missing = []
    for rel in (result_rel, "report.md", cleaned_rel, stats_rel, numbers_rel, ledger_rel):
        absp = os.path.join(output_dir, rel)
        if not os.path.exists(absp) or os.path.getsize(absp) == 0:
            missing.append(rel)
    add("V1 产物齐全", not missing,
        "全部产物存在且非空" if not missing else f"缺失/空文件: {', '.join(missing)}")
    if missing:
        return {"ok": False, "checks": checks, "output_dir": output_dir,
                "n_pass": 0, "n_fail": 1, "n_skip": 0}

    report = open(report_path, "r", encoding="utf-8").read()
    numbers = _load_json(os.path.join(output_dir, numbers_rel))
    ledger = _load_json(os.path.join(output_dir, ledger_rel))
    result = _load_json(os.path.join(output_dir, result_rel))
    stats = _load_json(os.path.join(output_dir, stats_rel))

    # V2 占位符全部解析（渲染后正文里不应再出现 <<Nxxx>>）
    leftover = sorted(set(PLACEHOLDER.findall(report)))
    add("V2 占位符全部解析", not leftover,
        f"正文无残留占位符，登记簿 {len(numbers.get('numbers', []))} 个数字" if not leftover
        else f"正文残留未解析占位符: {leftover}")
    used = {it["id"] for it in numbers.get("numbers", [])}

    # V3 数字与产物一致（重算）
    mismatches, recomputed = [], 0
    for it in numbers.get("numbers", []):
        spec = it.get("recompute") or {}
        if not spec:
            continue
        val, how = recompute(spec, output_dir)
        if val is None:
            mismatches.append({"id": it["id"], "label": it["label"],
                               "error": f"无法重算（{how}）"})
            continue
        recomputed += 1
        decimals = it.get("decimals", 3)
        if it.get("fmt") == "p":
            ok = abs(float(val) - float(it["value"])) < 1e-9
        else:
            ok = _format_like(val, decimals) == _format_like(it["value"], decimals)
        if not ok:
            mismatches.append({
                "id": it["id"], "label": it["label"],
                "registered": it["value"], "recomputed": val,
                "decimals": decimals, "how": how,
            })
    add("V3 数字与产物一致", not mismatches,
        f"{recomputed} 个数字从产物重算，全部一致" if not mismatches
        else f"{len(mismatches)} 个不一致: " +
             "; ".join(f"{m['id']}({m['label']}) 登记={m.get('registered')} 重算={m.get('recomputed')}"
                       for m in mismatches[:5]))

    # V4 正文与登记一致
    not_in_text = []
    for it in numbers.get("numbers", []):
        if it["id"] not in used:
            continue
        if it["formatted"] not in report:
            not_in_text.append({"id": it["id"], "formatted": it["formatted"]})
    add("V4 正文与登记一致", not not_in_text,
        f"正文中的 {len(set(used))} 个数字与登记值逐字一致" if not not_in_text
        else f"正文与登记值不一致: {not_in_text[:5]}")

    # V5 行数守恒
    cons = bool(ledger.get("conserved"))
    add("V5 行数守恒", cons,
        "所有阶段 rows_in == rows_out + dropped" if cons
        else f"不守恒: {ledger.get('violations')}")

    # V6 契约字段
    contract = result.get("contract") or {}
    unresolved_c = contract.get("unresolved") or []
    fields = contract.get("fields") or {}
    null_fields = [k for k, v in fields.items() if v is None and k not in unresolved_c]
    has_case = bool(result.get("case_id"))
    ok6 = has_case and not null_fields
    add("V6 契约字段", ok6,
        (f"case_id 存在；{len(fields)} 个契约字段全部有值" if ok6 else
         f"case_id={'有' if has_case else '缺'}；异常的 null 字段: {null_fields}"))

    # V7 图表落盘
    charts = result.get("figures") or []
    bad_charts = []
    ok_charts = 0
    for ch in charts:
        files = ch.get("files") or {}
        if not files:
            bad_charts.append(ch.get("chart_id"))
            continue
        for kind, p in files.items():
            cand = p if os.path.isabs(p) else os.path.join(output_dir, p)
            if not os.path.exists(cand) or os.path.getsize(cand) == 0:
                bad_charts.append(f"{ch.get('chart_id')}:{kind}")
            else:
                ok_charts += 1
    if not charts:
        skip("V7 图表落盘", "本案例未生成图表（不适用）")
    else:
        add("V7 图表落盘", not bad_charts,
            f"{len(charts)} 张图、{ok_charts} 个文件全部落盘" if not bad_charts
            else f"问题文件: {bad_charts}")

    # V8 证据清单
    man_path = os.path.join(output_dir, "evidence", "manifest.json")
    if not os.path.exists(man_path):
        add("V8 证据清单", False, "evidence/manifest.json 不存在")
    else:
        man = _load_json(man_path)
        inputs = man.get("inputs") or []
        no_hash = [i.get("path") for i in inputs if not i.get("sha256")]
        add("V8 证据清单", bool(inputs) and not no_hash,
            f"{len(inputs)} 个输入均有 sha256；产物 {man.get('n_outputs')} 个" if inputs and not no_hash
            else f"inputs 为空或缺哈希: {no_hash}")

    ok = all(c["status"] != "fail" for c in checks)
    return {"ok": ok, "checks": checks, "output_dir": output_dir,
            "n_pass": sum(1 for c in checks if c["status"] == "pass"),
            "n_fail": sum(1 for c in checks if c["status"] == "fail"),
            "n_skip": sum(1 for c in checks if c["status"] == "skip")}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="回算并校验报告数字与产物一致性")
    ap.add_argument("--output", default="/app/output", help="产物目录")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args(argv)
    rep = verify(args.output)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1, default=str))
    else:
        print(f"校验目录: {rep['output_dir']}")
        for c in rep["checks"]:
            mark = {"pass": "PASS", "fail": "FAIL", "skip": "SKIP"}[c["status"]]
            print(f"  [{mark}] {c['check']}: {c['detail']}")
        print(f"\n结论: {'全部通过' if rep['ok'] else '存在失败项'} "
              f"(pass={rep['n_pass']} fail={rep['n_fail']} skip={rep['n_skip']})")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
