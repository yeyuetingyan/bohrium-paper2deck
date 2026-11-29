"""Self-test for paper-method: one real run, nine deliberate breakages, five degradations.

The point is not "the code imports". It is to prove, on every run, that

  1. the frozen example goes through the whole pipeline and lands at status=ok,
  2. each of the nine documented failure modes is still caught by the checker
     (a checker that stops catching a class of error is worse than no checker),
  3. the five "there is nothing to write" exits still return code 2 with the
     documented reason, instead of pretending to succeed.

Everything below runs the real scripts in a temporary directory. Nothing here
calls a model. The report it writes is the measured result of this run, not a
stored claim -- rerun it after any change and read `report["summary"]`.

    python tests/selftest.py                      # prints a summary, writes tests/selftest-report.json
    python tests/selftest.py --report /tmp/r.json # write somewhere else
    python tests/selftest.py --keep               # keep the temp tree for inspection
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
EXAMPLES = ROOT / "examples"
PREP = SCRIPTS / "method_prep.py"
ASSEMBLE = SCRIPTS / "method_assemble.py"

DELIVERABLES = {
    "methods": ("example_methods.md", "methods.md"),
    "params": ("example_params.txt", "params.tsv"),
    "elements": ("example_elements.json", "elements.json"),
    "gaps": ("example_gaps.json", "gaps.json"),
    "repro": ("example_repro.json", "repro.json"),
    "source_map": ("example_source_map.json", "source_map.json"),
}


def run(args: list[str], timeout: int = 300) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def assemble(case: Path, work: Path, out: Path, files: dict[str, Path]) -> tuple[int, dict | None, str]:
    code, blob = run([str(ASSEMBLE), "--case", str(case), "--work", str(work),
                      "--methods", str(files["methods"]), "--params", str(files["params"]),
                      "--elements", str(files["elements"]), "--gaps", str(files["gaps"]),
                      "--repro", str(files["repro"]), "--source-map", str(files["source_map"]),
                      "--out", str(out)])
    check = None
    path = out / "check.json"
    if path.is_file():
        try:
            check = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            check = None
    return code, check, blob


def kinds(check: dict | None) -> list[str]:
    if not check:
        return []
    return [str(i.get("kind")) for i in (check.get("issues") or [])]


def stage(tmp: Path, name: str) -> tuple[Path, dict[str, Path]]:
    """Copy the six example deliverables into a private dir so a case can mutate them."""
    d = tmp / name
    d.mkdir(parents=True, exist_ok=True)
    files = {}
    for slot, (src, dst) in DELIVERABLES.items():
        target = d / dst
        shutil.copyfile(EXAMPLES / src, target)
        files[slot] = target
    return d, files


def edit_text(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise RuntimeError(f"mutation anchor not found in {path.name}: {old[:60]!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")


def edit_json(path: Path, mutate) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    mutate(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")


def drop_section(path: Path, start: str, stop: str) -> None:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    begin = next(i for i, ln in enumerate(lines) if ln.startswith(start))
    end = next(i for i, ln in enumerate(lines) if ln.startswith(stop))
    path.write_text("".join(lines[:begin] + lines[end:]), encoding="utf-8", newline="\n")


# --- the nine documented breakages -------------------------------------------------
def b1_number_not_in_material(files: dict[str, Path]) -> None:
    edit_text(files["methods"], "learning_rate 3e-5", "learning_rate 4e-5")


def b2_param_value_not_in_material(files: dict[str, Path]) -> None:
    edit_text(files["params"], "sparse.window_size\t64", "sparse.window_size\t48")


def b3_seed_missing(files: dict[str, Path]) -> None:
    edit_text(files["methods"], "随机种子固定为 1234。", "")


def b4_section_missing(files: dict[str, Path]) -> None:
    drop_section(files["methods"], "## 4. Datasets", "## 5. Baselines")


def b5_source_quote_fabricated(files: dict[str, Path]) -> None:
    def mutate(data):
        data["items"][0]["evidence"][0]["quote"] = "本节描述的流程在真实论文里并不存在，这是一句伪造的引用。"
    edit_json(files["source_map"], mutate)


def b6_source_fact_unknown(files: dict[str, Path]) -> None:
    def mutate(data):
        data["items"][0]["fact_ids"] = ["f-m-001-s999"]
        data["items"][0]["evidence"][0]["fact_id"] = "f-m-001-s999"
    edit_json(files["source_map"], mutate)


def b7_split_mismatch(files: dict[str, Path]) -> None:
    edit_text(files["methods"], "划分是 8:1:1", "划分是 7:2:1")


def b8_limit_vague(files: dict[str, Path]) -> None:
    edit_text(files["methods"],
              "限制一（具体）：当文档长度超过 8192 token 时，局部窗口会漏掉远距离依赖，此时 Recall@20 会明显下降。",
              "限制一：模型的性能还有待进一步研究。")


def b9_repro_incomplete(files: dict[str, Path]) -> None:
    def mutate(data):
        data.pop("commands", None)
    edit_json(files["repro"], mutate)


BREAKAGES = [
    ("b1_number_not_in_material", b1_number_not_in_material, "number_not_in_material"),
    ("b2_param_value_not_in_material", b2_param_value_not_in_material, "param_value_not_in_material"),
    ("b3_seed_missing", b3_seed_missing, "seed_missing"),
    ("b4_section_missing", b4_section_missing, "section_missing"),
    ("b5_source_quote_fabricated", b5_source_quote_fabricated, "source_quote_not_found"),
    ("b6_source_fact_unknown", b6_source_fact_unknown, "source_fact_unknown"),
    ("b7_split_mismatch", b7_split_mismatch, "split_mismatch"),
    ("b8_limit_vague", b8_limit_vague, "limit_too_vague"),
    ("b9_repro_incomplete", b9_repro_incomplete, "repro_incomplete"),
]


# --- the five "nothing to write" exits ---------------------------------------------
def degradation_cases(tmp: Path) -> list[tuple[str, Path, str, str]]:
    """(name, case path, expected reason, why this one is a degradation)"""
    cases = []

    no_case = tmp / "deg-no-case" / "case.json"
    no_case.parent.mkdir(parents=True, exist_ok=True)
    cases.append(("no_case", no_case, "no_case", "case 文件根本不存在"))

    d = tmp / "deg-no-material"
    d.mkdir(parents=True, exist_ok=True)
    (d / "case.json").write_text(json.dumps(
        {"case_id": "deg-empty-list", "material_files": []}, ensure_ascii=False),
        encoding="utf-8", newline="\n")
    cases.append(("no_material", d / "case.json", "no_material", "case 里没有任何材料路径"))

    d = tmp / "deg-empty-material"
    d.mkdir(parents=True, exist_ok=True)
    (d / "blank.md").write_text("", encoding="utf-8", newline="\n")
    (d / "case.json").write_text(json.dumps(
        {"case_id": "deg-empty", "material_files": ["blank.md"]}, ensure_ascii=False),
        encoding="utf-8", newline="\n")
    cases.append(("empty_material", d / "case.json", "empty_material", "材料文件是空的"))

    d = tmp / "deg-unreadable"
    d.mkdir(parents=True, exist_ok=True)
    (d / "broken.pdf").write_bytes(b"%PDF-1.4\nthis is not a real pdf body\n")
    (d / "case.json").write_text(json.dumps(
        {"case_id": "deg-broken", "material_files": ["broken.pdf"]}, ensure_ascii=False),
        encoding="utf-8", newline="\n")
    cases.append(("unreadable_material", d / "case.json", "unreadable_material", "PDF 打不开，读不出文字层"))

    d = tmp / "deg-no-paragraphs"
    d.mkdir(parents=True, exist_ok=True)
    (d / "only_title.md").write_text("# Title\n", encoding="utf-8", newline="\n")
    (d / "case.json").write_text(json.dumps(
        {"case_id": "deg-title-only", "material_files": ["only_title.md"]}, ensure_ascii=False),
        encoding="utf-8", newline="\n")
    cases.append(("no_paragraphs", d / "case.json", "no_paragraphs", "材料只剩标题，凑不出正文"))

    return cases


def main() -> int:
    ap = argparse.ArgumentParser(description="run the paper-method self-test")
    ap.add_argument("--report", default=str(HERE / "selftest-report.json"))
    ap.add_argument("--keep", action="store_true", help="keep the temporary tree")
    args = ap.parse_args()

    started = time.time()
    tmp = Path(tempfile.mkdtemp(prefix="method-selftest-"))
    report: dict = {"schema": "paper-method-selftest/1.0",
                    "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "python": sys.version.split()[0],
                    "checks": [], "failures": []}
    try:
        # 1. deterministic prep on the frozen example
        prep_out = tmp / "prep"
        code, blob = run([str(PREP), "--case", str(EXAMPLES / "example_case.json"),
                          "--out", str(prep_out)])
        prep = {}
        pj = prep_out / "prep.json"
        if pj.is_file():
            prep = json.loads(pj.read_text(encoding="utf-8"))
        report["checks"].append({
            "check": "prep_example", "exit_code": code, "status": prep.get("status"),
            "facts": prep.get("facts"), "pass": code == 0 and prep.get("status") in
            ("ok", "ok_with_conflicts", "ok_with_gaps"),
            "note": blob.strip().splitlines()[-1] if blob.strip() else "",
        })

        # 2. the good run must land at ok / high 0 / medium 0
        work = tmp / "work"
        shutil.copytree(prep_out, work)
        _, files = stage(tmp, "good")
        out = tmp / "out-good"
        code, check, blob = assemble(EXAMPLES / "example_case.json", work, out, files)
        good = {"check": "baseline_ok", "exit_code": code,
                "status": (check or {}).get("status"),
                "issues": kinds(check),
                "metrics": (check or {}).get("metrics"),
                "pass": bool(check) and check.get("status") == "ok"
                        and not [i for i in (check.get("issues") or []) if i.get("level") == "high"]}
        report["checks"].append(good)
        if not good["pass"]:
            report["failures"].append("baseline_ok: 冻结样例没有跑到 status=ok")
            raise SystemExit(1)

        # 3. each documented breakage must still be caught
        for name, mutate, expect in BREAKAGES:
            case_dir, mfiles = stage(tmp, name)
            try:
                mutate(mfiles)
            except Exception as exc:  # noqa: BLE001 - a stale anchor is itself a failure
                report["checks"].append({"check": name, "expect_kind": expect, "pass": False,
                                         "error": f"变异锚点失效：{exc}"})
                report["failures"].append(f"{name}: 变异锚点失效")
                continue
            out = tmp / ("out-" + name)
            code, check, _ = assemble(EXAMPLES / "example_case.json", work, out, mfiles)
            got = kinds(check)
            report["checks"].append({
                "check": name, "expect_kind": expect, "exit_code": code,
                "status": (check or {}).get("status"),
                "observed_kinds": got, "pass": expect in got,
            })
            if expect not in got:
                report["failures"].append(f"{name}: 期望 {expect}，实际 {got}")

        # 4. the five degradations must exit 2 with the documented reason
        for name, case_path, expect_reason, why in degradation_cases(tmp):
            out = tmp / ("deg-" + name)
            code, blob = run([str(PREP), "--case", str(case_path), "--out", str(out)])
            prep = {}
            pj = out / "prep.json"
            if pj.is_file():
                prep = json.loads(pj.read_text(encoding="utf-8"))
            reason = prep.get("reason")
            report["checks"].append({
                "check": "degrade_" + name, "why": why, "exit_code": code,
                "reason": reason, "pass": code == 2 and reason == expect_reason,
            })
            if not (code == 2 and reason == expect_reason):
                report["failures"].append(f"degrade_{name}: 期望 exit 2 / {expect_reason}，"
                                          f"实际 exit {code} / {reason}")

        report["rtk_note"] = ("本报告由 tests/selftest.py 现场跑出；每一次改动后请重跑，"
                              "不要把它当历史存档。")
    except SystemExit:
        pass
    except Exception:  # noqa: BLE001 - any crash is a failed self-test, not a silent pass
        report["failures"].append("自检脚本异常：\n" + traceback.format_exc(limit=4))
    finally:
        report["wall_time_s"] = round(time.time() - started, 2)
        checks = report["checks"]
        report["summary"] = {
            "checks": len(checks),
            "passed": sum(1 for c in checks if c.get("pass")),
            "failed": len(report["failures"]),
            "ok": not report["failures"],
        }
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                     encoding="utf-8", newline="\n")
        if args.keep:
            print(f"工作目录保留在：{tmp}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)

    print(json.dumps(report["summary"], ensure_ascii=False))
    for f in report["failures"]:
        print("  FAIL", f)
    return 0 if report["summary"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
