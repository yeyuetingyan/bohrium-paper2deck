#!/usr/bin/env python3
"""check_result.py —— 只拿最终输出目录做独立复核（不依赖 clean_prep/assemble 的内存状态）。

用法：
    python scripts/check_result.py --out /app/output
    python scripts/check_result.py --out /app/output --strict --json verify.json

复核项：
  1. result.json 可读，status/case_id/schema 存在且 status 合法；
  2. result.result.files 声明的文件都在输出目录中，且 clean.csv / clean.json /
     change_log.json / pending.json / report.md / faults.json / verification.json 存在；
  3. clean.csv 行数 == clean.json 行数 == result.result.rows_out，
     行号/row_id 可回溯且 row_id 唯一；
  4. clean.csv 含 value_raw/unit_raw（原值列），有 value 的行必须有原值记录；
  5. report.md 至少包含输出行数与状态，不能和 result.json 自相矛盾；
  6. change_log.json 条数与 result.change_records.count（若声明）一致；
  7. result.checks 中的硬检查没有 fail（--strict 还要求 status == "ok"）。
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clean_kit as K  # noqa: E402


def _rows_of_clean_json(obj):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for k in ("rows", "cleaned_rows", "data", "records"):
            v = obj.get(k)
            if isinstance(v, list):
                return v
    return None


def _change_count(obj):
    if isinstance(obj, list):
        return len(obj)
    if isinstance(obj, dict):
        for k in ("changes", "records", "items", "log"):
            v = obj.get(k)
            if isinstance(v, list):
                return len(v)
        if isinstance(obj.get("count"), int):
            return obj["count"]
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--json")
    ap.add_argument("--strict", action="store_true",
                    help="要求 status=ok 且所有 checks 都 pass")
    args = ap.parse_args()

    out = os.path.abspath(args.out)
    checks = []

    def add(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail)[:500]})

    res_path = os.path.join(out, "result.json")
    result, err = K.read_json_checked(res_path)
    if not isinstance(result, dict):
        add("result_json_readable", False, err or "result.json 不存在或不是对象")
        report = {"ok": False, "checks": checks, "total": 1, "passed": 0,
                  "failed": 1, "out": out}
        print(json.dumps(report, ensure_ascii=False))
        return 2

    add("result_json_readable", True, res_path)
    status = result.get("status")
    add("status_valid", status in ("ok", "partial", "blocked", "failed"),
        f"status={status}")
    add("case_id_present", bool(result.get("case_id")), result.get("case_id"))
    add("schema_present", bool(result.get("schema")), result.get("schema"))

    inner = result.get("result") if isinstance(result.get("result"), dict) else {}
    declared = inner.get("files") if isinstance(inner.get("files"), list) else []
    missing_declared = [f for f in declared if not os.path.exists(os.path.join(out, f))]
    add("declared_files_exist", not missing_declared,
        f"missing={missing_declared}")
    required = ["clean.csv", "clean.json", "change_log.json", "pending.json",
                "report.md", "faults.json", "verification.json"]
    missing_req = [f for f in required if not os.path.exists(os.path.join(out, f))]
    add("required_files_exist", not missing_req, f"missing={missing_req}")

    rows_out = inner.get("rows_out")
    if rows_out is None and isinstance(result.get("rows"), int):
        rows_out = result["rows"]

    # clean.csv
    csv_path = os.path.join(out, "clean.csv")
    csv_rows = None
    csv_header = []
    if os.path.exists(csv_path):
        text = K.read_text(csv_path)
        csv_header, parsed = K.parse_csv_lines(text)
        csv_rows = parsed
        add("clean_csv_has_rows", bool(csv_rows), f"rows={len(csv_rows or [])}")
        header_set = set(csv_header)
        add("clean_csv_lineage_columns",
            {"row_id", "line", "value_raw", "unit_raw"} <= header_set,
            f"header={csv_header[:12]}")
        ids = [K.text((r.get("cells") or {}).get("row_id")).strip() for r in (csv_rows or [])]
        add("clean_csv_row_id_unique",
            bool(ids) and len(ids) == len(set(ids)) and all(ids),
            f"n={len(ids)} unique={len(set(ids))}")
        bad_value = []
        for r in csv_rows or []:
            cells = r.get("cells") or {}
            if K.text(cells.get("value")).strip() and not K.text(cells.get("value_raw")).strip():
                bad_value.append(cells.get("row_id"))
        add("clean_csv_value_has_raw", not bad_value, f"bad_rows={bad_value[:10]}")
    else:
        add("clean_csv_has_rows", False, "missing clean.csv")
        add("clean_csv_lineage_columns", False, "missing clean.csv")
        add("clean_csv_row_id_unique", False, "missing clean.csv")
        add("clean_csv_value_has_raw", False, "missing clean.csv")

    # clean.json
    cj_path = os.path.join(out, "clean.json")
    cj, cj_err = K.read_json_checked(cj_path)
    cj_rows = _rows_of_clean_json(cj)
    add("clean_json_rows", cj_rows is not None,
        f"error={cj_err} rows={len(cj_rows) if cj_rows is not None else 'n/a'}")
    if csv_rows is not None and cj_rows is not None:
        add("csv_json_row_count_equal", len(csv_rows) == len(cj_rows),
            f"csv={len(csv_rows)} json={len(cj_rows)}")
    if rows_out is not None:
        add("rows_out_matches_clean_json",
            cj_rows is not None and len(cj_rows) == rows_out,
            f"rows_out={rows_out} clean.json={len(cj_rows) if cj_rows is not None else 'n/a'}")
        add("rows_out_matches_clean_csv",
            csv_rows is not None and len(csv_rows) == rows_out,
            f"rows_out={rows_out} csv={len(csv_rows) if csv_rows is not None else 'n/a'}")

    # report.md
    rp = os.path.join(out, "report.md")
    if os.path.exists(rp):
        rtext = K.read_text(rp)
        add("report_nonempty", bool(rtext.strip()), f"bytes={len(rtext)}")
        if rows_out is not None:
            add("report_mentions_rows", str(rows_out) in rtext,
                f"rows_out={rows_out}")
        if status:
            add("report_mentions_status", str(status) in rtext, f"status={status}")
    else:
        add("report_nonempty", False, "missing report.md")

    # change_log.json
    cl_path = os.path.join(out, "change_log.json")
    cl, cl_err = K.read_json_checked(cl_path)
    cl_count = _change_count(cl)
    add("change_log_readable", cl_count is not None, f"error={cl_err} count={cl_count}")
    cr = result.get("change_records")
    declared_changes = None
    if isinstance(cr, dict):
        declared_changes = cr.get("count")
    if declared_changes is None and isinstance(result.get("result"), dict):
        declared_changes = result["result"].get("changes")
    if declared_changes is not None and cl_count is not None:
        add("change_log_count_matches", cl_count == declared_changes,
            f"declared={declared_changes} file={cl_count}")

    # 内建 checks 的硬结果
    failed_checks = [c.get("check") or c.get("name") for c in
                     (result.get("checks") or [])
                     if isinstance(c, dict) and c.get("status") != "pass"]
    failed_hard = result.get("failed_hard")
    add("no_failed_internal_checks", not failed_checks and not failed_hard,
        f"failed_checks={failed_checks[:12]} failed_hard={failed_hard}")
    add("status_ok_for_ok_result", status != "ok" or
        (not failed_checks and not failed_hard),
        f"status={status} failed={len(failed_checks)}")
    if args.strict:
        add("strict_status_ok", status == "ok", f"status={status}")

    passed = sum(1 for c in checks if c["ok"])
    # 非 strict 时，status=partial/blocked 仍可做一致性复核，但 status=failed 判不通过
    core_ok = passed == len(checks) and status != "failed"
    report = {"ok": core_ok, "out": out, "status": status,
              "checks": checks, "total": len(checks), "passed": passed,
              "failed": len(checks) - passed}
    print(json.dumps({k: report[k] for k in ("ok", "status", "total", "passed", "failed")},
                     ensure_ascii=False))
    if args.json:
        K.write_json(args.json, report)
    if not core_ok:
        for c in checks:
            if not c["ok"]:
                print("FAIL:", c["name"], "|", c["detail"])
    return 0 if core_ok else 1


if __name__ == "__main__":
    sys.exit(main())
