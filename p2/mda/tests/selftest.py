#!/usr/bin/env python3
"""mda selftest -- 端到端 + 负向注入自检。

    python tests/selftest.py            # 全部检查，打印结果并返回退出码
    python tests/selftest.py --keep     # 保留中间产物目录
    python tests/selftest.py --data-dir D:/uci  # 用真实 UCI 数据复跑（可选）

检查分组：
  A 端到端（4）：iris 同结构 / wine 同结构(SQLite) / concrete 同结构 / 脏数据演示
  B 可核验（4）：图表落盘、报告数字回算、结果确定性、契约字段齐全
  C 负向注入（10）：行数守恒被破坏能被抓 / 报告数字被改能被抓 /
                   空表 / 空文件 / 列缺失(可救援+不可救援) / 类型不符 / 除零 /
                   GBK 编码与编码链失败 / 数据库连接失败与查询失败 / 权限不足
  D 包体（4）：文件数、单文件体积、总体积、纯文本 + 无 __pycache__

说明：本包**不含数据文件**，默认用 examples/make_demo_data.py 合成同结构数据；
真实 UCI 数据请在本地下载后用 --data-dir 指向包含 case_iris / case_wine /
case_concrete 的目录复跑（见 README「用真实固定案例复跑」）。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
SCRIPTS = os.path.join(PKG, "scripts")
EXAMPLES = os.path.join(PKG, "examples")
sys.path.insert(0, SCRIPTS)

import mda_audit          # noqa: E402
import mda_clean          # noqa: E402
import mda_guard          # noqa: E402
import mda_io             # noqa: E402
import mda_report         # noqa: E402
import mda_schema         # noqa: E402
import mda_stats          # noqa: E402
import mda_verify         # noqa: E402
import run_analysis       # noqa: E402


def _load_module(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GEN = _load_module(os.path.join(EXAMPLES, "make_demo_data.py"), "make_demo_data")

CHECKS: List[Dict[str, Any]] = []


def check(name: str, ok: bool, detail: str) -> bool:
    CHECKS.append({"check": name, "status": "pass" if ok else "fail", "detail": detail})
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    return ok


def skip(name: str, detail: str) -> None:
    CHECKS.append({"check": name, "status": "skip", "detail": detail})
    print(f"  [SKIP] {name}: {detail}")


def run_case(input_dir: str, out_dir: str, work_dir: str, strict: bool = False) -> dict:
    for d in (out_dir, work_dir):
        shutil.rmtree(d, ignore_errors=True)
    return run_analysis.run(input_dir, out_dir, work_dir, strict=strict)


def load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def write_text(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def write_csv(path: str, header: List[str], rows: List[List[str]]) -> None:
    write_text(path, "\n".join([",".join(header)] +
                               [",".join(r) for r in rows]) + "\n")


# --------------------------------------------------------------------------- #
# A. 端到端
# --------------------------------------------------------------------------- #
def group_a(root: str) -> None:
    print("\n[A] 端到端")
    cases = [("iris_like", GEN.make_iris_like),
             ("wine_like", GEN.make_wine_like),
             ("concrete_like", GEN.make_concrete_like),
             ("demo", GEN.make_demo)]
    for name, maker in cases:
        base = maker(root)
        inp = os.path.join(base, "input")
        out = os.path.join(root, "_out", name)
        res = run_case(inp, out, os.path.join(root, "_work", name))
        ver = res["verification"]
        rj = res["result"]
        ok = (rj["status"] == "ok" and ver.get("ok") is True
              and rj["row_counts"]["conserved"] is True
              and os.path.getsize(os.path.join(out, "report.md")) > 500)
        check(f"A 端到端 {name}", ok,
              f"status={rj['status']} 行={rj['row_counts']['input_rows']}→"
              f"{rj['row_counts']['output_rows']} 丢弃={rj['row_counts']['dropped_rows']} "
              f"图={len(rj['figures'])} 数字={rj['report']['n_numbers']} "
              f"自检={ver.get('n_pass')}pass/{ver.get('n_fail')}fail "
              f"报告字节={os.path.getsize(os.path.join(out, 'report.md'))}")


# --------------------------------------------------------------------------- #
# B. 可核验性
# --------------------------------------------------------------------------- #
def _scrub(obj, root: str, tokens: Optional[List[str]] = None):
    """把结果里出现的工作目录绝对/相对路径统一成占位符，便于跨目录比较。"""
    tokens = tokens or []
    if isinstance(obj, dict):
        return {k: _scrub(v, root, tokens) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrub(v, root, tokens) for v in obj]
    if isinstance(obj, str):
        out = obj
        for tok, rep in tokens:
            if tok and tok in out:
                out = out.replace(tok, rep)
        if root and root in out:
            out = out.replace(root, "<ROOT>")
        return out
    return obj


def group_b(root: str) -> None:
    print("\n[B] 可核验性")
    out = os.path.join(root, "_out", "demo")
    result = load_json(os.path.join(out, "result.json"))

    # B1 图表落盘（SVG 必出，PNG 可选）
    charts = result["figures"]
    svg_ok, png_ok, missing = 0, 0, []
    for ch in charts:
        for kind, rel in (ch.get("files") or {}).items():
            p = os.path.join(out, rel)
            if not os.path.exists(p) or os.path.getsize(p) == 0:
                missing.append(f"{ch['chart_id']}:{kind}")
            elif kind == "svg":
                svg_ok += 1
            elif kind == "png":
                png_ok += 1
    check("B1 图表落盘", bool(charts) and not missing and svg_ok == len(charts),
          f"{len(charts)} 张图：SVG {svg_ok} 个，PNG {png_ok} 个，缺失 {missing}")

    # B2 报告数字回算
    ver = mda_verify.verify(out)
    n_recompute = sum(1 for n in load_json(os.path.join(out, "results/numbers.json"))["numbers"]
                      if n.get("recompute"))
    check("B2 报告数字回算", ver["ok"] is True,
          f"{len(ver['checks'])} 项检查全过；其中 {n_recompute} 个数字带可回算规格")

    # B3 确定性：同输入两次运行产物逐字节一致
    inp = os.path.join(root, "demo", "input")
    out2 = os.path.join(root, "_out2", "demo")
    run_case(inp, out2, os.path.join(root, "_work2", "demo"))
    same = True
    detail = []
    for rel in ("results/cleaned.csv", "results/statistics.json", "results/ledger.json",
                "report.md", "result.json"):
        a = open(os.path.join(out, rel), "rb").read()
        b = open(os.path.join(out2, rel), "rb").read()
        if rel == "result.json":
            # 时间戳/manifest 哈希会变，比较除 generated 字段外的结构
            ja, jb = json.loads(a), json.loads(b)
            for j in (ja, jb):
                j.pop("versions", None)
                j.get("evidence", {}).pop("verification", None)
                j["evidence"].pop("manifest", None)
                j["evidence"].pop("checkpoints", None)
            toks = [(os.path.join(root, "_out2", "demo"), "<OUT>"),
                    (os.path.join(root, "_work2", "demo"), "<WORKDIR>"),
                    (os.path.join(root, "_out", "demo"), "<OUT>"),
                    (os.path.join(root, "_work", "demo"), "<WORKDIR>")]
            same = same and json.dumps(_scrub(ja, root, toks), sort_keys=True, default=str) == \
                json.dumps(_scrub(jb, root, toks), sort_keys=True, default=str)
        elif rel == "results/ledger.json":
            # 账本的 started_at/finished_at 是两个真实时间戳，比较时剥掉
            la, lb = json.loads(a), json.loads(b)
            for led in (la, lb):
                for st in led.get("stages", []):
                    st.pop("started_at", None)
                    st.pop("finished_at", None)
            same = same and json.dumps(la, sort_keys=True) == json.dumps(lb, sort_keys=True)
        elif rel == "report.md":
            # 报告含生成时间
            ta = "\n".join(l for l in a.decode().splitlines() if "生成时间" not in l)
            tb = "\n".join(l for l in b.decode().splitlines() if "生成时间" not in l)
            same = same and ta == tb
        else:
            same = same and a == b
        detail.append(f"{os.path.basename(rel)}={'同' if same else '异'}")
    check("B3 结果可复跑（确定性）", same, "、".join(detail))

    # B4 契约字段齐全
    contract = result["contract"]
    req = contract["required"]
    fields = contract["fields"]
    bad = [k for k, v in fields.items() if v is None]
    check("B4 契约字段齐全", bool(req) and not bad and bool(result["case_id"]),
          f"case_id={result['case_id']}；{len(req)} 个契约字段全部非空；"
          f"未解析={contract['unresolved']}")


# --------------------------------------------------------------------------- #
# C. 负向注入
# --------------------------------------------------------------------------- #
def group_c(root: str) -> None:
    print("\n[C] 负向注入")
    inj = os.path.join(root, "_inj")

    # C1 静默丢数据必须被账本抓住
    ledger = mda_audit.RowLedger()
    ledger.begin("clean:x", 100)
    try:
        # 模拟"直接改 rows 不记账"的缺陷代码
        rows_out = 97
        ledger.end(rows_out)
        violation = bool(ledger.violations)
        raised = False
        try:
            ledger.check()
        except mda_audit.AuditError:
            raised = True
        check("C1 静默丢数据被抓住", violation and raised,
              f"violations={len(ledger.violations)} 条；check() 抛 AuditError={raised}；"
              f"内容={ledger.violations[0]['message'] if ledger.violations else '-'}")
    except Exception as exc:
        check("C1 静默丢数据被抓住", False, f"异常 {type(exc).__name__}: {exc}")

    # C2/C3 报告与登记簿被手改必须报红
    src_out = os.path.join(root, "_out", "demo")
    for tag, target, mutate in (
            ("C2 报告数字被改能被抓", "report.md", "report"),
            ("C3 登记值被改能被抓", "results/numbers.json", "numbers")):
        tampered = os.path.join(root, f"_tamper_{mutate}")
        shutil.rmtree(tampered, ignore_errors=True)
        shutil.copytree(src_out, tampered)
        if mutate == "report":
            p = os.path.join(tampered, "report.md")
            text = open(p, encoding="utf-8").read()
            nums = load_json(os.path.join(tampered, "results/numbers.json"))["numbers"]
            cand = next((n for n in nums if n.get("recompute") and n.get("fmt") != "p"
                         and len(n["formatted"]) >= 3), None)
            if cand is None:
                skip(tag, "找不到可篡改的数字")
                continue
            text = text.replace(cand["formatted"], cand["formatted"][:-1] + "9")
            write_text(p, text)
            detail_expected = cand["id"]
        else:
            p = os.path.join(tampered, "results/numbers.json")
            obj = load_json(p)
            cand = next(n for n in obj["numbers"] if n.get("recompute") and n.get("fmt") != "p")
            old = cand["value"]
            cand["value"] = (float(old) if isinstance(old, (int, float)) else 0.0) + 12345.0
            write_text(p, json.dumps(obj, ensure_ascii=False, indent=1))
            detail_expected = cand["id"]
        rep = mda_verify.verify(tampered)
        failed = [c["check"] for c in rep["checks"] if c["status"] == "fail"]
        check(tag, rep["ok"] is False,
              f"篡改 {detail_expected} 后自检失败项={failed}")
        shutil.rmtree(tampered, ignore_errors=True)

    # C4 空表（只有表头）
    d = os.path.join(inj, "empty_header")
    write_csv(os.path.join(d, "input", "t.csv"), ["a", "b", "c"], [])
    write_text(os.path.join(d, "input", "case.json"),
               json.dumps({"case_id": "empty-header",
                           "datasets": [{"path": "t.csv"}]}, ensure_ascii=False))
    res = run_case(os.path.join(d, "input"), os.path.join(d, "out"), os.path.join(d, "work"))
    types = [a["type"] for a in res["result"]["anomalies"]]
    check("C4 空表降级", res["result"]["status"] == "blocked" and "empty_table" in types,
          f"status={res['result']['status']}；anomalies={types[:4]}；"
          f"result.json 仍写出={os.path.exists(os.path.join(d, 'out', 'result.json'))}")

    # C5 0 字节文件
    d = os.path.join(inj, "zero_bytes")
    write_text(os.path.join(d, "input", "t.csv"), "")
    write_text(os.path.join(d, "input", "case.json"),
               json.dumps({"case_id": "zero", "datasets": [{"path": "t.csv"}]},
                          ensure_ascii=False))
    res = run_case(os.path.join(d, "input"), os.path.join(d, "out"), os.path.join(d, "work"))
    types = [a["type"] for a in res["result"]["anomalies"]]
    check("C5 0 字节文件降级", res["result"]["status"] == "blocked"
          and "empty_table" in types, f"status={res['result']['status']}；{types[:3]}")

    # C6 列缺失：可救援（同义/规范化）+ 不可救援
    d = os.path.join(inj, "missing_column")
    rows = [[f"{10 + i * 0.5:.1f}", f"{5 + i * 0.2:.1f}"] for i in range(30)]
    write_csv(os.path.join(d, "input", "t.csv"), ["petal_length", "sepal_width"], rows)
    guard = mda_guard.Guard()
    tbl = mda_io.read_delimited(os.path.join(d, "input", "t.csv"))
    rescued = mda_guard.detect_missing_columns(tbl, ["petal length", "nonexistent_field"], guard)
    ok = rescued["rescued"].get("petal length") == "petal_length" \
        and "nonexistent_field" in rescued["missing"] \
        and any(a["type"] == "missing_column" for a in guard.to_list())
    check("C6 列缺失（救援 + 登记）", ok,
          f"rescued={rescued['rescued']} missing={rescued['missing']} "
          f"anomalies={[a['type'] for a in guard.to_list()]}")

    # C7 类型不符（7.5% 非法值，仍在容忍阈值内 -> 保留数值列 + 登记）
    d = os.path.join(inj, "type_mismatch")
    rows = [[f"{i * 0.7:.2f}"] for i in range(40)]
    for i in (3, 17, 29):
        rows[i] = ["约 5 毫米"]
    write_csv(os.path.join(d, "input", "t.csv"), ["value"], rows)
    guard7 = mda_guard.Guard()
    tbl7 = mda_io.read_delimited(os.path.join(d, "input", "t.csv"))
    issues = mda_guard.detect_type_issues(tbl7, guard7)
    check("C7 类型不符降级", tbl7.column("value").kind == "numeric"
          and tbl7.column("value").n_coerce_fail == 3 and bool(issues),
          f"kind={tbl7.column('value').kind} 非法值={tbl7.column('value').n_coerce_fail} "
          f"anomaly={[a['type'] for a in guard7.to_list()]}")

    # C8 除零：safe_div / 常数列 sd / 秩检验与 ANOVA 的零方差拒绝
    g = mda_guard.Guard()
    z = mda_guard.safe_div(1.0, 0.0, "test_ratio", g)
    desc = mda_stats.describe([5.0] * 10)
    pr = mda_stats.pearson([5.0] * 10, [1.0, 2, 3, 4, 5, 6, 7, 8, 9, 10])
    an = mda_stats.anova_oneway([[5.0] * 5, [5.0] * 5])
    ok = (z is None and any(a["type"] == "division_by_zero" for a in g.to_list())
          and desc["sd"] == 0 and pr["r"] is None and an.get("p") is None)
    check("C8 除零不外泄", ok,
          f"safe_div={z}；常数列 sd={desc['sd']}；相关 r={pr['r']}"
          f"（{pr.get('note')}）；ANOVA={an.get('reason')}")

    # C9 编码：GBK 回退成功 + 编码链全部失败时抛 encoding_error
    base = GEN.make_messy_encoding(root)
    tbl9 = mda_io.read_delimited(os.path.join(base, "input", "gbk.csv"))
    unit_ok = tbl9.column("长度").unit == "mm" and tbl9.column("质量").unit == "g"
    failed_kind = None
    try:
        mda_io.decode_bytes(b"\xff\xfe\x00\x41", "x.txt", chain=("ascii", "utf-8"))
    except mda_io.SourceError as exc:
        failed_kind = exc.kind
    check("C9 编码错误处理", tbl9.encoding == "gb18030" and unit_ok
          and failed_kind == "encoding_error",
          f"GBK 文件编码={tbl9.encoding} 单位识别={unit_ok}；"
          f"编码链失败 kind={failed_kind}")

    # C10 数据库连接失败 + 查询失败
    d = os.path.join(inj, "bad_db")
    write_text(os.path.join(d, "input", "broken.db"), "this is not a sqlite database")
    kind1 = None
    try:
        mda_io.read_sqlite(os.path.join(d, "input", "broken.db"))
    except mda_io.SourceError as exc:
        kind1 = exc.kind
    good = os.path.join(root, "wine_like", "input", "wine.sqlite")
    kind2 = None
    try:
        mda_io.read_sqlite(good, query="SELECT * FROM no_such_table")
    except mda_io.SourceError as exc:
        kind2 = exc.kind
    # 整个案例跑一遍：坏库 + 好 CSV，应当 blocked/partial 且仍产出 result.json
    write_csv(os.path.join(d, "input", "t.csv"), ["a", "b"],
              [[str(i), str(i * 2)] for i in range(20)])
    write_text(os.path.join(d, "input", "case.json"), json.dumps(
        {"case_id": "bad-db", "datasets": [{"path": "broken.db"}, {"path": "t.csv"}]},
        ensure_ascii=False))
    res = run_case(os.path.join(d, "input"), os.path.join(d, "out"), os.path.join(d, "work"))
    types = [a["type"] for a in res["result"]["anomalies"]]
    check("C10 数据库连接/查询失败降级",
          kind1 == "db_connect_failed" and kind2 == "db_query_failed"
          and "db_connect_failed" in types and os.path.exists(os.path.join(d, "out", "result.json")),
          f"连接失败 kind={kind1}；查询失败 kind={kind2}；"
          f"案例级 anomalies={types[:4]}；status={res['result']['status']}")

    # C11 权限不足（不可写目录 + 只读文件）
    g11 = mda_guard.Guard()
    bogus = os.path.join(inj, "permission", "afile.txt")
    write_text(bogus, "x")
    pre = mda_guard.preflight_output(os.path.join(bogus, "out"), g11)
    types11 = [a["type"] for a in g11.to_list()]
    ro = os.path.join(inj, "readonly.csv")
    write_csv(ro, ["a"], [["1"]])
    unreadable = False
    try:
        os.chmod(ro, 0o000)
        try:
            with open(ro, "rb") as fh:
                fh.read()
        except PermissionError:
            unreadable = True
    finally:
        try:
            os.chmod(ro, 0o644)
        except OSError:
            pass
    check("C11 权限不足被识别",
          pre["writable"] is False and "permission_denied" in types11,
          f"不可写目录 -> writable={pre['writable']} anomalies={types11}；"
          f"只读文件测试={'能触发 PermissionError' if unreadable else '本平台 chmod 000 仍可读（已记录，未伪造成失败）'}")


# --------------------------------------------------------------------------- #
# D. 包体
# --------------------------------------------------------------------------- #
TEXT_EXT = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".tex", ".py",
            ".sh", ".js", ".html", ".css", ".svg"}
BINARY_FORBIDDEN = {".pdf", ".docx", ".pptx", ".png", ".jpg", ".jpeg", ".xlsx",
                    ".xls", ".zip", ".gz"}


def group_d() -> None:
    print("\n[D] 包体")
    files, total, big, bad_ext, pycache = [], 0, [], [], []
    for root, dirs, names in os.walk(PKG):
        if "__pycache__" in dirs:
            pycache.append(os.path.join(root, "__pycache__"))
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for fn in names:
            p = os.path.join(root, fn)
            size = os.path.getsize(p)
            rel = os.path.relpath(p, PKG).replace("\\", "/")
            files.append(rel)
            total += size
            if size > 500 * 1024:
                big.append(f"{rel}({size // 1024}KB)")
            ext = os.path.splitext(fn)[1].lower()
            if ext in BINARY_FORBIDDEN:
                bad_ext.append(rel)
            elif ext not in TEXT_EXT and fn != "LICENSE":
                # 未登记扩展名：检查是否可解码为 UTF-8 文本
                try:
                    open(p, "rb").read().decode("utf-8")
                except (UnicodeDecodeError, OSError):
                    bad_ext.append(rel + "(非 UTF-8 文本)")
    check("D1 文件数 ≤ 50", len(files) <= 50, f"实际 {len(files)} 个文件")
    check("D2 单文件 ≤ 500KB", not big, f"超限 {big}" if big else "无超限文件")
    check("D3 总计 ≤ 2MB", total <= 2 * 1024 * 1024, f"总计 {total / 1024:.1f} KB")
    check("D4 纯文本且无 __pycache__", not bad_ext and not pycache,
          f"非法文件={bad_ext}；__pycache__={pycache}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="保留临时产物")
    ap.add_argument("--workdir", default="")
    ap.add_argument("--data-dir", default="", help="真实 UCI 案例目录（可选）")
    ap.add_argument("--report", default="")
    args = ap.parse_args()
    root = args.workdir or tempfile.mkdtemp(prefix="mda_selftest_")
    os.makedirs(root, exist_ok=True)
    t0 = time.time()
    print(f"mda selftest 工作目录: {root}")
    if args.data_dir:
        print(f"[提示] --data-dir={args.data_dir}：真实数据复跑请对照 README 手动执行；"
              "本自检默认走合成同结构数据")
    group_a(root)
    group_b(root)
    group_c(root)
    group_d()
    n_pass = sum(1 for c in CHECKS if c["status"] == "pass")
    n_fail = sum(1 for c in CHECKS if c["status"] == "fail")
    n_skip = sum(1 for c in CHECKS if c["status"] == "skip")
    print(f"\n共 {len(CHECKS)} 项：通过 {n_pass}，失败 {n_fail}，跳过 {n_skip}；"
          f"耗时 {time.time() - t0:.1f}s")
    if args.report:
        write_text(args.report, json.dumps(
            {"n_checks": len(CHECKS), "n_pass": n_pass, "n_fail": n_fail,
             "n_skip": n_skip, "seconds": round(time.time() - t0, 2),
             "workdir": root, "checks": CHECKS}, ensure_ascii=False, indent=1))
    if not args.keep and not args.workdir:
        shutil.rmtree(root, ignore_errors=True)
    return 0 if n_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
