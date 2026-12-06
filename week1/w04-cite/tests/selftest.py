"""cite-manager 现场自检。

真跑 scripts/run_cite.py：先验自带样例的基线结论，再用六组构造输入证明检查器真的会拦，
最后验三条降级路径的状态与产物。

用法：
    python tests/selftest.py                 # 打印 summary，返回 0/1
    python tests/selftest.py --json r.json   # 同时写报告
    python tests/selftest.py --keep          # 保留临时目录

说明：run_cite.py 在材料不可用时**仍然退出 0**，失败通过 `result.json.status=failed`
与 `check.json` 承载（见 docs/ERROR_HANDLING.md 第 5 节的理由），所以这里的降级断言看
`status` 而不是退出码。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
PY = sys.executable
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
RUN = os.path.join(SKILL, "scripts", "run_cite.py")
LIB = os.path.join(SKILL, "examples", "library.bib")
MS = os.path.join(SKILL, "examples", "manuscript.md")
NUM_RE = re.compile(r"\[(\d+(?:\s*[,\-–]\s*\d+)*)\]")


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return path


def run(manuscript, library, out, insert=None):
    cmd = [PY, RUN, "--manuscript", manuscript, "--library", library, "--out", out]
    if insert:
        cmd += ["--insert", insert]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=ENV)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def load(out, name="check.json"):
    p = os.path.join(out, name)
    if not os.path.isfile(p):
        return {}
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def first_appearance_order(text):
    """按出现顺序取正文引用编号的首次出现序列（展开区间）。"""
    seen, order = set(), []
    for m in NUM_RE.finditer(text):
        for part in m.group(1).split(","):
            part = part.strip()
            if re.match(r"^\d+$", part):
                lo = hi = int(part)
            else:
                a, b = re.split(r"[–\-]", part)
                lo, hi = int(a), int(b)
            for n in range(lo, hi + 1):
                if n not in seen:
                    seen.add(n)
                    order.append(n)
    return order


class Checker:
    def __init__(self):
        self.checks, self.failures = [], []

    def check(self, name, ok, detail=""):
        self.checks.append({"name": name, "passed": bool(ok), "detail": detail})
        if not ok:
            self.failures.append({"name": name, "detail": detail})
        return ok


def main() -> int:
    args = sys.argv[1:]
    json_out = args[args.index("--json") + 1] if "--json" in args else None
    keep = "--keep" in args
    chk = Checker()
    t0 = time.time()
    root = tempfile.mkdtemp(prefix="w04-selftest-")

    # ---------- 基线：自带样例 ----------
    out0 = os.path.join(root, "base")
    rc, log = run(MS, LIB, out0)
    ck = load(out0)
    res = load(out0, "result.json")
    cmap = load(out0, "citation_map.json")
    files = sorted(os.listdir(out0)) if os.path.isdir(out0) else []
    for f in ("manuscript_revised.md", "references_gbt7714.txt", "references_deduped.bib",
              "citation_map.json", "check.json", "result.json"):
        chk.check("artifact_" + f, f in files, f"files={files}")
    chk.check("dedupe_one", ck.get("n_duplicates_merged") == 1,
              f"merged={ck.get('n_duplicates_merged')} entries={ck.get('n_entries')}")
    chk.check("dangling_12", ck.get("dangling") == [12], f"dangling={ck.get('dangling')}")
    chk.check("uncited_9_10", ck.get("uncited") == [9, 10], f"uncited={ck.get('uncited')}")
    miss = [i for i in ck.get("issues", []) if i.get("kind") == "missing_fields"]
    chk.check("missing_year_reported", bool(miss) and "year" in json.dumps(miss, ensure_ascii=False),
              f"issues={[i.get('kind') for i in ck.get('issues', [])]}")
    chk.check("status_partial", res.get("status") == "partial", f"status={res.get('status')}")
    chk.check("case_id_present", bool(res.get("case_id")), f"case_id={res.get('case_id')}")
    chk.check("evidence_present", bool(res.get("evidence")), "evidence 为空")
    chk.check("uncertainty_present", bool(res.get("uncertainty")), "uncertainty 为空")

    rev = open(os.path.join(out0, "manuscript_revised.md"), encoding="utf-8").read()
    order = first_appearance_order(rev)
    chk.check("renumber_first_appearance",
              order[:8] == list(range(1, 9)),
              f"首次出现序列={order[:10]}")
    chk.check("dangling_kept_as_is", "[12]" in rev, "悬空引用被改动或删除")

    gbt = open(os.path.join(out0, "references_gbt7714.txt"), encoding="utf-8").read()
    lines = [l for l in gbt.splitlines() if l.strip()]
    chk.check("gbt_numbered", all(re.match(r"^\[\d+\]\s+\S", l) for l in lines),
              f"首个不合规行={next((l for l in lines if not re.match(r'^\\[\\d+\\]\\s+\\S', l)), None)}")
    chk.check("gbt_author_uppercase", bool(re.search(r"\[\d+\]\s+[A-Z][A-Z'\-]+ [A-Z]",
                                                    gbt)), "作者姓未全大写")
    chk.check("gbt_et_al", "et al" in gbt, "超过 3 位作者未用 et al")
    chk.check("gbt_doi_form", ("DOI: 10." in gbt) or ("doi" not in gbt.lower()),
              "DOI 形态不合 'DOI: 10.xxxx/...'")

    # ---------- b1：新增悬空引用必须被报出 ----------
    d1 = os.path.join(root, "b1")
    ms = write(os.path.join(d1, "m.md"), "有结论 [1]，另有报告 [99]。\n")
    rc, log = run(ms, LIB, os.path.join(d1, "out"))
    ck1 = load(os.path.join(d1, "out"))
    chk.check("mutation_b1_dangling", 99 in (ck1.get("dangling") or []),
              f"dangling={ck1.get('dangling')}")

    # ---------- b2：重复 DOI 必须被合并且记录依据 ----------
    d2 = os.path.join(root, "b2")
    lib2 = write(os.path.join(d2, "lib.bib"),
                 open(LIB, encoding="utf-8").read() +
                 "\n@inproceedings{vaswani2017third,\n  author={Vaswani, Ashish},\n"
                 "  title={Attention Is All You Need},\n  year={2017},\n"
                 "  doi={10.48550/arXiv.1706.03762}\n}\n")
    ms2 = write(os.path.join(d2, "m.md"), "结论详见 [1] 与 [2]。\n")
    rc, log = run(ms2, lib2, os.path.join(d2, "out"))
    ck2 = load(os.path.join(d2, "out"))
    cm2 = load(os.path.join(d2, "out"), "citation_map.json")
    chk.check("mutation_b2_dup_doi", (ck2.get("n_duplicates_merged") or 0) >= 2,
              f"merged={ck2.get('n_duplicates_merged')} entries={ck2.get('n_entries')}")
    chk.check("mutation_b2_merge_basis",
              "basis" in json.dumps(cm2, ensure_ascii=False),
              f"citation_map keys={list(cm2)}")

    # ---------- b3：同一条标记内的乱序编号必须压缩成区间 ----------
    d3 = os.path.join(root, "b3")
    ms3 = write(os.path.join(d3, "m.md"), "A [3,1,2]. B [5].\n")
    rc, log = run(ms3, LIB, os.path.join(d3, "out"))
    rev3 = open(os.path.join(d3, "out", "manuscript_revised.md"), encoding="utf-8").read()
    chk.check("mutation_b3_range_compress", "[1-3]" in rev3, f"revised={rev3.strip()[:60]}")

    # ---------- b4：一条都没引时全部条目都应进 uncited ----------
    d4 = os.path.join(root, "b4")
    ms4 = write(os.path.join(d4, "m.md"), "这段完全没有任何引用标记。\n")
    rc, log = run(ms4, LIB, os.path.join(d4, "out"))
    ck4 = load(os.path.join(d4, "out"))
    chk.check("mutation_b4_all_uncited", len(ck4.get("uncited") or []) == ck4.get("n_entries"),
              f"uncited={len(ck4.get('uncited') or [])} entries={ck4.get('n_entries')}")

    # ---------- b5：缺年份的条目必须进 missing_fields ----------
    d5 = os.path.join(root, "b5")
    lib5 = write(os.path.join(d5, "lib.bib"),
                 "@article{a1,\n  author={Doe, John},\n  title={A study},\n"
                 "  journal={J. Test}\n}\n")
    ms5 = write(os.path.join(d5, "m.md"), "结论见 [1]。\n")
    rc, log = run(ms5, lib5, os.path.join(d5, "out"))
    ck5 = load(os.path.join(d5, "out"))
    kinds5 = [i.get("kind") for i in ck5.get("issues", [])]
    chk.check("mutation_b5_missing_fields", "missing_fields" in kinds5, f"kinds={kinds5}")

    # ---------- b6：\cite{} 正文不许被改号 ----------
    d6 = os.path.join(root, "b6")
    ms6 = write(os.path.join(d6, "m.md"), "见 \\cite{vaswani2017attention} 与 \\cite{devlin2019bert}.\n")
    rc, log = run(ms6, LIB, os.path.join(d6, "out"))
    p6 = os.path.join(d6, "out", "manuscript_revised.md")
    rev6 = open(p6, encoding="utf-8").read() if os.path.isfile(p6) else ""
    chk.check("mutation_b6_latex_untouched",
              "\\cite{vaswani2017attention}" in rev6 or rev6 == "",
              f"revised={rev6.strip()[:80]}")

    # ---------- b7：插入计划真的落到句末，并参与重排 ----------
    d10 = os.path.join(root, "b7")
    ms10 = write(os.path.join(d10, "m.md"),
                 "自注意力替代循环结构，在翻译上取得提升。\n"
                 "另有研究把注意力用于图像分类，显示出跨模态潜力。\n")
    plan = write(os.path.join(d10, "plan.json"), json.dumps(
        {"items": [{"anchor": "显示出跨模态潜力", "key": "dosovitskiy2021image"}]},
        ensure_ascii=False))
    rc, log = run(ms10, LIB, os.path.join(d10, "out"), insert=plan)
    rev10 = open(os.path.join(d10, "out", "manuscript_revised.md"), encoding="utf-8").read()
    cm10 = load(os.path.join(d10, "out"), "citation_map.json")
    chk.check("mutation_b7_insert_applied",
              "[1]" in rev10 and "潜力[1]" in rev10.replace(" ", ""),
              f"revised={rev10.strip()[:80]}")
    chk.check("mutation_b7_insert_recorded", len(cm10.get("insertions") or []) == 1,
              f"insertions={len(cm10.get('insertions') or [])}")

    # ---------- b8：锚点找不到时不许静默跳过 ----------
    d11 = os.path.join(root, "b8")
    ms11 = write(os.path.join(d11, "m.md"), "只有一句话，没有任何引用。\n")
    plan2 = write(os.path.join(d11, "plan.json"), json.dumps(
        {"items": [{"anchor": "不存在的锚点字符串", "key": "devlin2019bert"}]}, ensure_ascii=False))
    rc, log = run(ms11, LIB, os.path.join(d11, "out"), insert=plan2)
    ck11 = load(os.path.join(d11, "out"))
    res11 = load(os.path.join(d11, "out"), "result.json")
    kinds11 = [i.get("kind") for i in ck11.get("issues", [])]
    chk.check("mutation_b8_anchor_miss_reported",
              "insert_anchor_not_found" in kinds11 and res11.get("status") != "ok",
              f"kinds={kinds11} status={res11.get('status')}")

    # ---------- 降级路径 ----------
    d7 = os.path.join(root, "d1")
    ms7 = write(os.path.join(d7, "m.md"), "结论 [1]。\n")
    rc, log = run(ms7, os.path.join(d7, "nolib.bib"), os.path.join(d7, "out"))
    res7 = load(os.path.join(d7, "out"), "result.json")
    chk.check("degrade_no_library", res7.get("status") == "failed", f"status={res7.get('status')}")

    d8 = os.path.join(root, "d2")
    ms8 = write(os.path.join(d8, "m.md"), "结论 [1]。\n")
    lib8 = write(os.path.join(d8, "empty.bib"), "\n")
    rc, log = run(ms8, lib8, os.path.join(d8, "out"))
    res8 = load(os.path.join(d8, "out"), "result.json")
    chk.check("degrade_empty_library", res8.get("status") == "failed", f"status={res8.get('status')}")

    d9 = os.path.join(root, "d3")
    lib9 = write(os.path.join(d9, "lib.bib"), open(LIB, encoding="utf-8").read())
    rc, log = run(os.path.join(d9, "nomanuscript.md"), lib9, os.path.join(d9, "out"))
    res9 = load(os.path.join(d9, "out"), "result.json")
    chk.check("degrade_no_manuscript", res9.get("status") == "failed", f"status={res9.get('status')}")

    report = {
        "schema": "cite-manager-selftest/1.0",
        "status": "pass" if not chk.failures else "fail",
        "summary": {"checks": len(chk.checks),
                    "passed": len(chk.checks) - len(chk.failures),
                    "failed": len(chk.failures)},
        "wall_time_s": round(time.time() - t0, 2),
        "checks": chk.checks,
        "failures": chk.failures,
        "tmp_dir": root,
    }
    if json_out:
        with open(json_out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    if not keep:
        shutil.rmtree(root, ignore_errors=True)
        report["tmp_dir"] = None
    print(json.dumps({"summary": report["summary"], "failed": chk.failures},
                     ensure_ascii=False))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
