#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py — 端到端自检：一组正例 + 一组反例（每个反例都必须被抓住）

反例不是"跑一下看看"，而是**注入一个具体错误，断言核验器必定报硬伤**。
跑法：python tests/selftest.py [--json report.json]
退出码：全部通过 0；有断言失败 1。
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent if (HERE.parent / "scripts").exists() else HERE
SCRIPTS = PKG / "scripts"
PY = sys.executable

sys.path.insert(0, str(SCRIPTS))


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", **kw)


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


class Case:
    def __init__(self, name, root: Path, tmp: Path):
        self.name = name
        self.root = Path(root)
        self.tmp = Path(tmp)
        self.work = self.tmp / "work"
        self.out = self.tmp / "out"

    def prep(self, input_dir=None):
        r = run([PY, str(SCRIPTS / "schematic_prep.py"),
                 "--input", str(input_dir or self.root), "--work", str(self.work)])
        return r.returncode, r.stdout + r.stderr

    def assemble(self, figure=None, patch=None):
        cmd = [PY, str(SCRIPTS / "schematic_assemble.py"),
               "--work", str(self.work), "--output", str(self.out), "--input", str(self.root)]
        if figure:
            cmd += ["--figure", str(figure)]
        if patch:
            cmd += ["--patch", str(patch)]
        r = run(cmd)
        return r.returncode, (r.stdout + r.stderr)

    def verification(self):
        return read(self.out / "verification.json")

    def status(self):
        return self.verification()["status"]


RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append({"assertion": name, "ok": bool(ok), "detail": detail})
    print(("  ✔ " if ok else "  ✘ ") + name + (("  — " + detail) if detail and not ok else ""))


def hard_ids(v):
    return set(v.get("hard_failures", []))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)

    example = PKG / "examples" / "example_case"
    tmp = Path(tempfile.mkdtemp(prefix="schematic-selftest-"))
    passed = True
    try:
        # ---------------- A. 正例：跑通且全过
        print("\n[A] 正例：材料 → 图稿 → 导出")
        a = Case("happy", example, tmp / "A")
        rc, log = a.prep()
        check("A1 prep 退出码 0（材料可读）", rc == 0, log[-300:])
        rc, log = a.assemble()
        check("A2 assemble 退出码 0（status=ok）", rc == 0, log[-400:])
        v = a.verification()
        check("A3 核验全部通过", v["counts"]["hard_failed"] == 0 and v["counts"]["soft_failed"] == 0,
              json.dumps(v["counts"]))
        check("A4 交付了 SVG/PNG/PDF 三件套",
              all((a.out / f).exists() for f in ("figure.svg", "figure.png", "figure.pdf")))
        check("A5 SVG 是可编辑文字（不是路径描边）",
              len([x for x in (a.out / "figure.svg").read_text(encoding="utf-8").split("<text")]) >= 4)
        res = read(a.out / "result.json")
        check("A6 result.json 带 case_id 与 artifacts",
              res.get("case_id") == "example_editable_relationship_schematic" and res.get("artifacts"))
        check("A7 合同字段已替换为内容（非文件名）",
              isinstance(res.get("editable_source"), (dict, str)) and res.get("exports"),
              str(res.get("exports"))[:120])
        ex = read(a.out / "export_check.json")
        check("A8 PNG 导出参数合规（300dpi / RGB）",
              abs(ex["png"].get("dpi_effective", 0) - 300) < 5 and ex["png"].get("colorspace") == "DeviceRGB",
              json.dumps(ex["png"])[:200])
        check("A9 PDF 含可提取文字层", ex["pdf"].get("text_chars", 0) > 0)

        # ---------------- B. 数据改动 → 重绘同步
        print("\n[B] 数据改动后的重绘同步")
        b = Case("sync", example, tmp / "B")
        b.prep()
        patch = tmp / "patch.json"
        patch.write_text(json.dumps({"set_entity_label": [{"id": "E02", "value": "SOD2 (MnSOD)"}]}),
                         encoding="utf-8")
        rc, log = b.assemble(patch=patch)
        check("B1 带补丁运行成功", rc in (0, 1), log[-300:])
        sr = read(b.out / "sync_report.json")
        check("B2 报出确有元素被改", sr["changed_count"] >= 1, json.dumps(sr)[:200])
        check("B3 图稿被真正重绘（不是只改了数据）", sr["render"]["redrawn"] is True)
        check("B4 改动可逐条列出 before/after",
              sr["patch_applied"] and sr["patch_applied"][0].get("before") != sr["patch_applied"][0].get("after"))

        # ---------------- C. 反例 1：图上编造实体
        print("\n[C] 反例：图上出现材料里没有的实体")
        c = Case("invented_entity", example, tmp / "C")
        c.prep()
        fig = json.loads((c.work / "figure.auto.json").read_text(encoding="utf-8")) if (c.work / "figure.auto.json").exists() else None
        if fig is None:
            c.assemble()
            fig = json.loads((c.work / "figure.auto.json").read_text(encoding="utf-8"))
        fig["entities"].append({"id": "E99", "label": "TP53", "claim": "材料中出现的实体名",
                                "source": "primary-source-figure03 | FOXO3 activates transcription of SOD2"})
        fig["lanes"][0]["entities"].append("E99")
        fp = tmp / "fig_invented.json"
        fp.write_text(json.dumps(fig, ensure_ascii=False), encoding="utf-8")
        rc, log = c.assemble(figure=fp)
        check("C1 编造实体被判硬伤", rc == 2 and "V02_no_invented_entities" in hard_ids(c.verification()),
              json.dumps(c.verification()["hard_failures"]))

        # ---------------- D. 反例 2：把抑制画成激活
        print("\n[D] 反例：把「抑制」画成「激活」（方向画反）")
        d = Case("reversed", example, tmp / "D")
        d.prep()
        d.assemble()
        fig = json.loads((d.work / "figure.auto.json").read_text(encoding="utf-8"))
        fig["relations"].append({
            "id": "R90", "subject": "E03", "object": "E01", "type": "activates", "label": "激活",
            "claim": "材料句子中的关系线索",
            "source": "primary-source-figure03 | Under basal conditions AKT1 phosphorylates FOXO3 at Ser253, and this modification inhibits FOXO3 activity by promoting its export from the nucleus.",
        })
        fp = tmp / "fig_reversed.json"
        fp.write_text(json.dumps(fig, ensure_ascii=False), encoding="utf-8")
        rc, log = d.assemble(figure=fp)
        check("D1 反向证据被判硬伤", rc == 2 and "V05_relation_direction_matches_evidence" in hard_ids(d.verification()),
              json.dumps(d.verification()["hard_failures"]))

        # ---------------- E. 反例 3：编造数值
        print("\n[E] 反例：图上出现材料里没有的数值")
        e = Case("invented_number", example, tmp / "E")
        e.prep()
        e.assemble()
        fig = json.loads((e.work / "figure.auto.json").read_text(encoding="utf-8"))
        fig["values_shown"] = [{"value": "87%", "text": "87%"}]
        fp = tmp / "fig_nums.json"
        fp.write_text(json.dumps(fig, ensure_ascii=False), encoding="utf-8")
        rc, log = e.assemble(figure=fp)
        check("E1 编造数值被判硬伤", rc == 2 and "V07_no_invented_numbers" in hard_ids(e.verification()),
              json.dumps(e.verification()["hard_failures"]))

        # ---------------- F. 反例 4：把「材料说没有」的关系画出来
        print("\n[F] 反例：把否定语境里的关系画成正向")
        f = Case("negated", example, tmp / "F")
        f.prep()
        f.assemble()
        fig = json.loads((f.work / "figure.auto.json").read_text(encoding="utf-8"))
        fig["relations"].append({
            "id": "R91", "subject": "E04", "object": "E02", "type": "binds", "label": "结合",
            "claim": "材料句子中的关系线索",
            "source": "primary-source-figure03 | Note on evidence boundaries: the source does not report a direct physical interaction between SIRT1 and SOD2",
        })
        fp = tmp / "fig_negated.json"
        fp.write_text(json.dumps(fig, ensure_ascii=False), encoding="utf-8")
        rc, log = f.assemble(figure=fp)
        check("F1 否定句关系被判硬伤",
              rc == 2 and "V05c_no_relation_from_negated_sentence" in hard_ids(f.verification()),
              json.dumps(f.verification()["hard_failures"]))

        # ---------------- G. 反例 5：缺来源引文
        print("\n[G] 反例：图面元素缺来源记录")
        g = Case("no_source", example, tmp / "G")
        g.prep()
        g.assemble()
        fig = json.loads((g.work / "figure.auto.json").read_text(encoding="utf-8"))
        fig["entities"][0]["source"] = ""
        fp = tmp / "fig_nosource.json"
        fp.write_text(json.dumps(fig, ensure_ascii=False), encoding="utf-8")
        rc, log = g.assemble(figure=fp)
        check("G1 缺来源被判硬伤", rc == 2 and "V03_elements_have_traceable_source" in hard_ids(g.verification()),
              json.dumps(g.verification()["hard_failures"]))

        # ---------------- H. 反例 6：引文与材料对不上
        print("\n[H] 反例：来源引文在材料中找不到")
        h = Case("fake_quote", example, tmp / "H")
        h.prep()
        h.assemble()
        fig = json.loads((h.work / "figure.auto.json").read_text(encoding="utf-8"))
        fig["entities"][0]["source"] = "primary-source-figure03 | FOXO3 directly phosphorylates SOD2 at Ser106 in the nucleus"
        fp = tmp / "fig_fakequote.json"
        fp.write_text(json.dumps(fig, ensure_ascii=False), encoding="utf-8")
        rc, log = h.assemble(figure=fp)
        check("H1 伪造引文被判硬伤", rc == 2 and "V03_elements_have_traceable_source" in hard_ids(h.verification()),
              json.dumps(h.verification()["hard_failures"]))

        # ---------------- I. 反例 7：材料缺失
        print("\n[I] 反例：材料缺失/不可读")
        empty = tmp / "I_input"
        empty.mkdir(parents=True, exist_ok=True)
        (empty / "case.json").write_text("{}", encoding="utf-8")
        i = Case("no_material", empty, tmp / "I")
        rc, log = i.prep(input_dir=empty)
        check("I1 无材料时 prep 退出码 2", rc == 2, log[-200:])
        rc2, log2 = i.assemble()
        check("I2 无材料时 assemble 退出码 2（不许假装成功）", rc2 == 2, log2[-200:])
        res = read(i.out / "result.json")
        check("I3 如实记录降级原因", "no_material" in json.dumps(res, ensure_ascii=False),
              json.dumps(res, ensure_ascii=False)[:200])

        # ---------------- J. 反例 8：关系类型不在受控词表
        print("\n[J] 反例：关系类型不在受控词表内")
        j = Case("bad_type", example, tmp / "J")
        j.prep()
        j.assemble()
        fig = json.loads((j.work / "figure.auto.json").read_text(encoding="utf-8"))
        fig["relations"][0]["type"] = "causes_something_vibes"
        fp = tmp / "fig_badtype.json"
        fp.write_text(json.dumps(fig, ensure_ascii=False), encoding="utf-8")
        rc, log = j.assemble(figure=fp)
        check("J1 词表外关系类型被判硬伤",
              rc == 2 and "V04_relation_type_in_vocabulary" in hard_ids(j.verification()),
              json.dumps(j.verification()["hard_failures"]))

        # ---------------- K. 反例 9：关系悬空（端点不存在）
        print("\n[K] 反例：关系两端指向不存在的实体")
        k = Case("dangling", example, tmp / "K")
        k.prep()
        k.assemble()
        fig = json.loads((k.work / "figure.auto.json").read_text(encoding="utf-8"))
        fig["relations"][0]["object"] = "E77"
        fp = tmp / "fig_dangling.json"
        fp.write_text(json.dumps(fig, ensure_ascii=False), encoding="utf-8")
        rc, log = k.assemble(figure=fp)
        check("K1 悬空关系被判硬伤", rc == 2 and "V06_relation_endpoints_drawn" in hard_ids(k.verification()),
              json.dumps(k.verification()["hard_failures"]))

        # ---------------- L. 反例 10：图例与类别对不上
        print("\n[L] 反例：图例项与实体类别不一致")
        l = Case("legend", example, tmp / "L")
        l.prep()
        l.assemble()
        fig = json.loads((l.work / "figure.auto.json").read_text(encoding="utf-8"))
        fig["categories"] = [{"name": "上调", "color": "#c8322b"}, {"name": "下调", "color": "#2b6fc8"}]
        for i2, e2 in enumerate(fig["entities"]):
            e2["category"] = "上调" if i2 % 2 == 0 else "下调"
        fig["legend"] = [{"label": "上调", "color": "#c8322b", "count": 3},
                         {"label": "下调", "color": "#2b6fc8", "count": 1}]
        fp = tmp / "fig_legend.json"
        fp.write_text(json.dumps(fig, ensure_ascii=False), encoding="utf-8")
        rc, log = l.assemble(figure=fp)
        v = l.verification()
        ok = any(c["id"] == "V08_legend_matches_categories" and not c["ok"] for c in v["checks"])
        check("L1 图例计数与实体不符被报出（软伤）", ok, json.dumps(v["counts"]))

        # ---------------- M. 反例 11：图例用了错的颜色
        print("\n[M] 反例：图例颜色与类别配色不一致")
        m = Case("legend_color", example, tmp / "M")
        m.prep()
        m.assemble()
        fig = json.loads((m.work / "figure.auto.json").read_text(encoding="utf-8"))
        fig["categories"] = [{"name": "上调", "color": "#c8322b"}]
        for e2 in fig["entities"]:
            e2["category"] = "上调"
        fig["legend"] = [{"label": "上调", "color": "#00ff00"}]
        fp = tmp / "fig_legendcolor.json"
        fp.write_text(json.dumps(fig, ensure_ascii=False), encoding="utf-8")
        rc, log = m.assemble(figure=fp)
        v = m.verification()
        ok = any(c["id"] == "V08_legend_matches_categories" and not c["ok"] for c in v["checks"])
        check("M1 颜色映射不一致被报出（软伤）", ok, json.dumps(v["counts"]))

        # ---------------- 汇总
        failed = [r for r in RESULTS if not r["ok"]]
        passed = not failed
        print(f"\n=== 断言：{len(RESULTS)} 项，通过 {len(RESULTS) - len(failed)}，失败 {len(failed)} ===")
        if args.json:
            Path(args.json).write_text(json.dumps(
                {"total": len(RESULTS), "failed": len(failed), "results": RESULTS},
                ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
