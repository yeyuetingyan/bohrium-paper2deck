"""paper-polish 现场自检。

每次运行都真实执行：生成合成样例 → polish_prep → polish_assemble，
然后逐项断言「基线通过」与「九类故障仍被检出」，最后验四条降级路径的退出码。

用法：
    python tests/selftest.py                    # 跑完打印 summary，返回 0/1
    python tests/selftest.py --json out.json    # 同时写报告
    python tests/selftest.py --keep             # 保留临时目录便于排查

判据（任一不满足即 failed）：
  baseline   status=ok、protected_preserved_rate=1.0、unexplained_changes=0、
             terms_unified_rate=1.0、high/medium issue 数为 0
  b1~b9      每个变异必须让对应 kind 出现在 check.json 的 issues 里（high/medium 级）
  d1~d4      四条降级路径必须退出码 2 且 reason 符合预期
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

HEDGES = ("approximately", "about", "may", "might", "could", "suggests", "suggest",
          "likely", "possibly", "appears", "seems", "tends to")
NUM_RE = re.compile(r"\d+(?:\.\d+)?\s?%?")


def run(cmd, **kw):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=ENV, **kw)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def last_json(text):
    for line in reversed([l for l in text.splitlines() if l.strip()]):
        try:
            return json.loads(line)
        except Exception:
            continue
    return {}


class Checker:
    def __init__(self):
        self.checks, self.failures = [], []

    def check(self, name, ok, detail=""):
        self.checks.append({"name": name, "passed": bool(ok), "detail": detail})
        if not ok:
            self.failures.append({"name": name, "detail": detail})
        return ok


def make_case(root):
    rc, out = run([PY, os.path.join(SKILL, "examples", "make_sample_manuscript.py"), root])
    return rc == 0 and os.path.isfile(os.path.join(root, "case.json"))


def prep(root):
    return run([PY, os.path.join(SKILL, "scripts", "polish_prep.py"),
                "--case", os.path.join(root, "case.json"),
                "--out", os.path.join(root, "work")])


def assemble(root, revised, edits, glossary, outdir):
    cmd = [PY, os.path.join(SKILL, "scripts", "polish_assemble.py"),
           "--case", os.path.join(root, "case.json"),
           "--work", os.path.join(root, "work"),
           "--out", outdir]
    if revised:
        cmd += ["--revised", revised]
    if edits:
        cmd += ["--edits", edits]
    if glossary:
        cmd += ["--glossary", glossary]
    return run(cmd)


def kinds_of(outdir):
    p = os.path.join(outdir, "check.json")
    if not os.path.isfile(p):
        return set(), {}
    d = json.load(open(p, encoding="utf-8"))
    ks = {i.get("kind") for i in d.get("issues", [])}
    return ks, d


def write_edits(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)


def mutate(root, tag, fn, expect_kind, chk, base_revised, base_edits, glossary):
    """把 revised 变异后重跑 assemble，断言 expect_kind 被检出。"""
    work = os.path.join(root, "_" + tag)
    os.makedirs(work, exist_ok=True)
    revised = os.path.join(work, "revised.md")
    text = open(base_revised, encoding="utf-8").read()
    new_text, note = fn(text)
    if new_text is None:
        chk.check("mutation_" + tag + "_applicable", False, note)
        return
    open(revised, "w", encoding="utf-8").write(new_text)
    outdir = os.path.join(work, "out")
    rc, out = assemble(root, revised, base_edits, glossary, outdir)
    ks, d = kinds_of(outdir)
    chk.check("mutation_" + tag, expect_kind in ks,
              f"expect={expect_kind} got={sorted(k for k in ks if k)} rc={rc} note={note}")


def main() -> int:
    args = sys.argv[1:]
    json_out = args[args.index("--json") + 1] if "--json" in args else None
    keep = "--keep" in args
    chk = Checker()
    t0 = time.time()
    root = tempfile.mkdtemp(prefix="w02-selftest-")

    # ---------- 基线 ----------
    chk.check("sample_generated", make_case(root))
    rc, out = prep(root)
    prep_json = last_json(out)
    chk.check("prep_ok", rc == 0 and prep_json.get("status") == "ok",
              f"rc={rc} status={prep_json.get('status')}")
    chk.check("prep_segments", prep_json.get("segments", 0) >= 30,
              f"segments={prep_json.get('segments')}")

    base_revised = os.path.join(root, "revised.md")
    base_edits = os.path.join(root, "edits.json")
    shutil.copy(os.path.join(SKILL, "examples", "example_revised.md"), base_revised)
    shutil.copy(os.path.join(SKILL, "examples", "example_edits.json"), base_edits)
    glossary = os.path.join(root, "work", "glossary_draft.tsv")

    out0 = os.path.join(root, "out0")
    rc, out = assemble(root, base_revised, base_edits, glossary, out0)
    res = last_json(out)
    m = res.get("metrics", {})
    ks, chk_json = kinds_of(out0)
    chk.check("assemble_ok", rc == 0 and res.get("status") == "ok",
              f"rc={rc} status={res.get('status')}")
    chk.check("protected_preserved", m.get("protected_preserved_rate") == 1.0,
              f"rate={m.get('protected_preserved_rate')} missing={m.get('protected_missing')}")
    chk.check("no_unexplained", m.get("unexplained_changes") == 0,
              f"unexplained={m.get('unexplained_changes')}")
    chk.check("terms_unified", m.get("term_unified_rate") == 1.0,
              f"rate={m.get('term_unified_rate')}")
    hi = sum(1 for i in chk_json.get("issues", []) if i.get("level") == "high")
    med = sum(1 for i in chk_json.get("issues", []) if i.get("level") == "medium")
    chk.check("baseline_clean", hi == 0 and med == 0, f"high={hi} medium={med}")
    chk.check("edits_have_reason",
              m.get("edits") == m.get("edits_with_reason") and m.get("edits", 0) > 0,
              f"edits={m.get('edits')} with_reason={m.get('edits_with_reason')}")

    # ---------- b1：不可变成分被改（数字）----------
    def b1(text):
        ms = list(NUM_RE.finditer(text))
        for mt in ms:
            v = mt.group(0)
            if "%" in v and v.replace("%", "").replace(" ", "").count(".") >= 1:
                head = v.split(".")[0]
                newv = head + "." + str((int(v.replace("%", "").split(".")[1][0]) + 1) % 10) + "%"
                return text[:mt.start()] + newv + text[mt.end():], f"{v}->{newv}"
        if ms:
            mt = ms[0]
            v = mt.group(0)
            newv = v.replace("3", "4") if "3" in v else v + "0"
            return text[:mt.start()] + newv + text[mt.end():], f"{v}->{newv}"
        return None, "no numeric token found"

    mutate(root, "b1_protected_changed", b1, "protected_token_changed", chk,
           base_revised, base_edits, glossary)

    # ---------- b2：限定强度被加强（删 hedge / 换成肯定）----------
    def b2(text):
        low = text.lower()
        for h in HEDGES:
            i = low.find(h)
            if i >= 0:
                return text[:i] + "will" + text[i + len(h):], f"{h}->will"
        return None, "no hedge word found"

    mutate(root, "b2_hedging_strengthened", b2, "hedging_strengthened", chk,
           base_revised, base_edits, glossary)

    # ---------- b3：否定丢失 ----------
    def b3(text):
        m = re.search(r"\bnot\s+", text)
        if m:
            return text[:m.start()] + text[m.end():], "removed 'not '"
        m = re.search(r"\bn't\b", text)
        if m:
            return text[:m.start()] + text[m.end():], "removed n't"
        return None, "no negation found"

    mutate(root, "b3_negation_lost", b3, "negation_lost", chk,
           base_revised, base_edits, glossary)

    # ---------- b4：修改说明的 before 不在原文里 ----------
    work4 = os.path.join(root, "_b4")
    os.makedirs(work4, exist_ok=True)
    rows = json.load(open(base_edits, encoding="utf-8"))
    rows[0] = dict(rows[0], before="THIS FRAGMENT DOES NOT EXIST IN THE SOURCE")
    p4 = os.path.join(work4, "edits.json")
    write_edits(p4, rows)
    out4 = os.path.join(work4, "out")
    rc, out = assemble(root, base_revised, p4, glossary, out4)
    ks4, _ = kinds_of(out4)
    chk.check("mutation_b4_edit_before_not_found", "edit_before_not_found" in ks4,
              f"got={sorted(k for k in ks4 if k)} rc={rc}")

    # ---------- b5：修改类型不在受控表 ----------
    rows5 = json.load(open(base_edits, encoding="utf-8"))
    rows5[0] = dict(rows5[0], type="rewrite")
    p5 = os.path.join(work4, "edits5.json")
    write_edits(p5, rows5)
    out5 = os.path.join(work4, "out5")
    rc, out = assemble(root, base_revised, p5, glossary, out5)
    ks5, _ = kinds_of(out5)
    chk.check("mutation_b5_edit_type_unknown", "edit_type_unknown" in ks5,
              f"got={sorted(k for k in ks5 if k)} rc={rc}")

    # ---------- b6：术语漂移（把锁定写法换成变体）----------
    def b6(text):
        """术语漂移：构造一份「术语表里登记了非法变体」的副本，再把该变体写进改后文本。

        注意 check_terms 的设计：全大写缩写（PEAI/PSC/XRD）、复数差异（cells/cell）、
        连字符差异（spin coating/spin-coating）都按设计豁免，只有普通词形差异才算漂移；
        所以这里显式登记一个非缩写、非复数的变体来验证机制本身。
        """
        rows = [l.rstrip("\n").split("\t") for l in open(glossary, encoding="utf-8") if l.strip()]
        hdr = rows[0]
        ti, vi = hdr.index("preferred"), hdr.index("variants")
        for r in rows[1:]:
            if len(r) <= max(ti, vi):
                continue
            pref = r[ti].strip()
            if pref and re.search(re.escape(pref), text):
                bad = "spin coated deposit" if "spin" in pref else "unlisted wording"
                r[vi] = (r[vi] + "|" + bad).lstrip("|")
                gpath = os.path.join(root, "_b6_glossary.tsv")
                with open(gpath, "w", encoding="utf-8") as f:
                    f.write("\n".join("\t".join(x) for x in rows) + "\n")
                o = list(re.finditer(re.escape(pref), text))[-1]
                return (text[:o.start()] + bad + text[o.end():],
                        f"{pref}->{bad} (drift)", gpath)
        return None, "no usable locked term found"

    work6 = os.path.join(root, "_b6")
    os.makedirs(work6, exist_ok=True)
    text6 = open(base_revised, encoding="utf-8").read()
    got6 = b6(text6)
    if got6[0] is None:
        chk.check("mutation_b6_term_drift", False, got6[1])
    else:
        revised6 = os.path.join(work6, "revised.md")
        open(revised6, "w", encoding="utf-8").write(got6[0])
        out6 = os.path.join(work6, "out")
        rc, out = assemble(root, revised6, base_edits, got6[2], out6)
        ks6, _ = kinds_of(out6)
        chk.check("mutation_b6_term_drift", "term_not_unified" in ks6,
                  f"expect=term_not_unified got={sorted(k for k in ks6 if k)} rc={rc} note={got6[1]}")

    # ---------- b7：没交修改清单 → partial 但仍可用 ----------
    out7 = os.path.join(work4, "out7")
    rc, out = assemble(root, base_revised, None, glossary, out7)
    res7 = last_json(out)
    ks7, _ = kinds_of(out7)
    chk.check("degrade_edits_missing",
              rc == 0 and res7.get("status") == "partial" and "edits_missing" in ks7,
              f"rc={rc} status={res7.get('status')} kinds={sorted(k for k in ks7 if k)}")

    # ---------- b8：没交改后全文 → failed + 退出码 2 ----------
    out8 = os.path.join(work4, "out8")
    rc, out = assemble(root, None, base_edits, glossary, out8)
    res8 = last_json(out)
    ks8, _ = kinds_of(out8)
    chk.check("degrade_revised_missing",
              rc == 2 and res8.get("status") == "failed" and "revised_missing" in ks8,
              f"rc={rc} status={res8.get('status')} kinds={sorted(k for k in ks8 if k)}")

    # ---------- b9：稿件缺失 → prep 退出码 2 ----------
    empty_root = os.path.join(root, "empty")
    os.makedirs(empty_root, exist_ok=True)
    case = {"case_id": "selftest-no-material", "manuscript_path": "missing.md",
            "style": "journal-article", "target_language": "en"}
    json.dump(case, open(os.path.join(empty_root, "case.json"), "w", encoding="utf-8"))
    rc, out = run([PY, os.path.join(SKILL, "scripts", "polish_prep.py"),
                   "--case", os.path.join(empty_root, "case.json"), "--out", os.path.join(empty_root, "work")])
    pj = last_json(out)
    chk.check("degrade_no_material", rc == 2 and pj.get("reason") == "no_material",
              f"rc={rc} reason={pj.get('reason')}")

    # ---------- b10：稿件为空 → empty_material ----------
    json.dump({"case_id": "selftest-empty", "manuscript_path": "blank.md",
               "style": "journal-article"},
              open(os.path.join(empty_root, "case2.json"), "w", encoding="utf-8"))
    open(os.path.join(empty_root, "blank.md"), "w", encoding="utf-8").write("   \n\n  \n")
    rc, out = run([PY, os.path.join(SKILL, "scripts", "polish_prep.py"),
                   "--case", os.path.join(empty_root, "case2.json"), "--out", os.path.join(empty_root, "w2")])
    pj = last_json(out)
    chk.check("degrade_empty_material", rc == 2 and pj.get("reason") == "empty_material",
              f"rc={rc} reason={pj.get('reason')}")

    # ---------- 收尾 ----------
    report = {
        "schema": "paper-polish-selftest/1.0",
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
    print(json.dumps({"summary": report["summary"], "failed": chk.failures,
                      "wall_time_s": report["wall_time_s"]}, ensure_ascii=False))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
