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


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


class Case:
    def __init__(self, name, root: Path, tmp: Path):
        self.name, self.root, self.tmp = name, Path(root), Path(tmp)
        self.work, self.out = self.tmp / "work", self.tmp / "out"

    def prep(self, input_dir=None):
        r = run([PY, str(SCRIPTS / "bio_prep.py"),
                 "--input", str(input_dir or self.root), "--work", str(self.work)])
        return r.returncode, r.stdout + r.stderr

    def assemble(self, mechanism=None, patch=None):
        cmd = [PY, str(SCRIPTS / "bio_assemble.py"),
               "--work", str(self.work), "--output", str(self.out), "--input", str(self.root)]
        if mechanism:
            cmd += ["--mechanism", str(mechanism)]
        if patch:
            cmd += ["--patch", str(patch)]
        r = run(cmd)
        return r.returncode, r.stdout + r.stderr

    def verification(self):
        return read(self.out / "verification.json")

    def base_mech(self):
        p = self.work / "mechanism.auto.json"
        if not p.exists():
            self.assemble()
        return read(p)


RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append({"assertion": name, "ok": bool(ok), "detail": detail})
    print(("  ✔ " if ok else "  ✘ ") + name + (("  — " + detail) if detail and not ok else ""))


def hard_ids(v):
    return set(v.get("hard_failures", []))


def soft_ids(v):
    return set(v.get("soft_failures", []))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)

    example = PKG / "examples" / "example_case"
    tmp = Path(tempfile.mkdtemp(prefix="biomech-selftest-"))
    try:
        # ---------------- A. 正例
        print("\n[A] 正例：机制材料 → 机制图 → 导出")
        a = Case("happy", example, tmp / "A")
        rc, log = a.prep()
        check("A1 prep 退出码 0", rc == 0, log[-300:])
        rc, log = a.assemble()
        check("A2 assemble 退出码 0（status=ok）", rc == 0, log[-400:])
        v = a.verification()
        check("A3 核验全部通过",
              v["counts"]["hard_failed"] == 0 and v["counts"]["soft_failed"] == 0,
              json.dumps(v["counts"]))
        check("A4 交付 SVG/PNG/PDF 三件套",
              all((a.out / f).exists() for f in ("figure.svg", "figure.png", "figure.pdf")))
        check("A5 交付实体表 / 边表 / 图例表",
              all((a.out / f).exists() for f in ("entities.json", "edges.json", "legend.json")))
        ents = read(a.out / "entities.json")["entities"]
        edges = read(a.out / "edges.json")["interactions"]
        check("A6 实体带区室归属与来源", all(e.get("compartment") for e in ents) and
              all(e.get("source") for e in ents))
        check("A7 每条边带相互作用类型与端点样式",
              all(e.get("type") and e.get("endpoint_style") for e in edges))
        ex = read(a.out / "export_check.json")
        check("A8 PNG 导出合规（300dpi / RGB）",
              abs(ex["png"].get("dpi_effective", 0) - 300) < 5 and
              ex["png"].get("colorspace") == "DeviceRGB", json.dumps(ex["png"])[:200])
        check("A9 PDF 文字层可提取", ex["pdf"].get("text_chars", 0) > 0)
        svg = (a.out / "figure.svg").read_text(encoding="utf-8")
        check("A10 分区按区室分层渲染",
              all(lbl in svg for lbl in ("细胞外", "细胞膜", "细胞核")))
        check("A11 端点样式按相互作用类型区分（不止一种）",
              len({e["endpoint_style"] for e in edges}) >= 3,
              str(sorted({e["endpoint_style"] for e in edges})))

        # ---------------- B. 数据改动 → 重绘同步
        print("\n[B] 数据改动后的重绘同步")
        b = Case("sync", example, tmp / "B")
        b.prep()
        patch = tmp / "patch.json"
        patch.write_text(json.dumps({"set_entity_label": [{"id": "E01", "value": "FOXO3a"}]}),
                         encoding="utf-8")
        rc, log = b.assemble(patch=patch)
        check("B1 带补丁运行成功", rc in (0, 1), log[-300:])
        sr = read(b.out / "sync_report.json")
        check("B2 报出确有元素被改", sr["changed_count"] >= 1, json.dumps(sr)[:200])
        check("B3 图稿被真正重绘", sr["render"]["redrawn"] is True)
        check("B4 改动可逐条列出 before/after",
              sr["patch_applied"] and sr["patch_applied"][0].get("before") != sr["patch_applied"][0].get("after"))

        # ---------------- C. 反例 1：编造实体
        print("\n[C] 反例：图上出现材料里没有的实体")
        c = Case("invented", example, tmp / "C")
        c.prep()
        mech = c.base_mech()
        mech["entities"].append({"id": "E99", "label": "BRCA1", "kind": "gene",
                                 "compartment": "nucleus",
                                 "claim": "材料中出现的生物实体", "source": ""})
        fp = tmp / "mech_invented.json"
        fp.write_text(json.dumps(mech, ensure_ascii=False), encoding="utf-8")
        rc, log = c.assemble(mechanism=fp)
        check("C1 编造实体被判硬伤", rc == 2 and "B02_entities_traceable" in hard_ids(c.verification()),
              json.dumps(c.verification()["hard_failures"]))

        # ---------------- D. 反例 2：把抑制画成激活
        print("\n[D] 反例：把「抑制」画成「激活」")
        d = Case("reversed", example, tmp / "D")
        d.prep()
        mech = d.base_mech()
        mech["interactions"].append({
            "id": "R90", "subject": "E01", "object": "E06", "type": "activates", "label": "激活",
            "claim": "材料句子中的相互作用线索",
            "source": "primary-source-figure03 | AKT1 phosphorylates FOXO3 at Ser253 in the cytoplasm and thereby inhibits FOXO3 activity by promoting its export from the nucleus.",
        })
        fp = tmp / "mech_reversed.json"
        fp.write_text(json.dumps(mech, ensure_ascii=False), encoding="utf-8")
        rc, log = d.assemble(mechanism=fp)
        check("D1 反向证据被判硬伤", rc == 2 and "B06_direction_matches_evidence" in hard_ids(d.verification()),
              json.dumps(d.verification()["hard_failures"]))

        # ---------------- E. 反例 3：否定语境的关系被画出来
        print("\n[E] 反例：把「材料说没有」的相互作用画出来")
        e = Case("negated", example, tmp / "E")
        e.prep()
        mech = e.base_mech()
        mech["interactions"].append({
            "id": "R91", "subject": "E05", "object": "E03", "type": "binds", "label": "结合",
            "claim": "材料句子中的相互作用线索",
            "source": "primary-source-figure03 | the source does not report a direct physical interaction between SIRT1 and TNFRSF1A",
        })
        fp = tmp / "mech_negated.json"
        fp.write_text(json.dumps(mech, ensure_ascii=False), encoding="utf-8")
        rc, log = e.assemble(mechanism=fp)
        check("E1 否定句关系被判硬伤",
              rc == 2 and "B06c_no_edge_from_negated_sentence" in hard_ids(e.verification()),
              json.dumps(e.verification()["hard_failures"]))

        # ---------------- F. 反例 4：跨膜受体放错区室
        print("\n[F] 反例：跨膜受体被放到细胞核")
        f = Case("membrane", example, tmp / "F")
        f.prep()
        mech = f.base_mech()
        for ent in mech["entities"]:
            if ent["label"] == "TNFRSF1A":
                ent["compartment"] = "nucleus"
        fp = tmp / "mech_membrane.json"
        fp.write_text(json.dumps(mech, ensure_ascii=False), encoding="utf-8")
        rc, log = f.assemble(mechanism=fp)
        v = f.verification()
        # 跨膜实体错位会**同时**触发膜规则与区室拓扑两条硬伤：只要其中一条报出即算抓住
        caught = {"B08_membrane_entities_placed_correctly", "B07_compartment_topology"} & hard_ids(v)
        check("F1 跨膜实体错位被判硬伤", rc == 2 and bool(caught),
              json.dumps(v["hard_failures"]))

        # ---------------- G. 反例 5：跨区室跨度不支持
        print("\n[G] 反例：用「结合」表示跨两层的区室跨度")
        g = Case("span", example, tmp / "G")
        g.prep()
        mech = g.base_mech()
        mech["interactions"].append({
            "id": "R92", "subject": "E08", "object": "E04", "type": "binds", "label": "结合",
            "claim": "材料句子中的相互作用线索",
            "source": "primary-source-figure03 | The secreted ligand TNF is released into the extracellular space and binds the plasma membrane receptor TNFRSF1A.",
        })
        fp = tmp / "mech_span.json"
        fp.write_text(json.dumps(mech, ensure_ascii=False), encoding="utf-8")
        rc, log = g.assemble(mechanism=fp)
        v = g.verification()
        check("G1 不支持的区室跨度被判硬伤",
              rc == 2 and "B07_compartment_topology" in hard_ids(v),
              json.dumps(v["hard_failures"]))

        # ---------------- H. 反例 6：相互作用类型不在词表
        print("\n[H] 反例：相互作用类型不在受控词表")
        h = Case("badtype", example, tmp / "H")
        h.prep()
        mech = h.base_mech()
        mech["interactions"][0]["type"] = "does_something"
        fp = tmp / "mech_badtype.json"
        fp.write_text(json.dumps(mech, ensure_ascii=False), encoding="utf-8")
        rc, log = h.assemble(mechanism=fp)
        check("H1 词表外类型被判硬伤",
              rc == 2 and "B05_interaction_type_in_vocabulary" in hard_ids(h.verification()),
              json.dumps(h.verification()["hard_failures"]))

        # ---------------- I. 反例 7：伪造引文
        print("\n[I] 反例：来源引文在材料中找不到")
        i = Case("fakequote", example, tmp / "I")
        i.prep()
        mech = i.base_mech()
        mech["interactions"][0]["source"] = "primary-source-figure03 | TNF directly phosphorylates NFKB1 at Ser536 in the nucleus"
        fp = tmp / "mech_fake.json"
        fp.write_text(json.dumps(mech, ensure_ascii=False), encoding="utf-8")
        rc, log = i.assemble(mechanism=fp)
        check("I1 伪造引文被判硬伤",
              rc == 2 and "B04_elements_have_traceable_source" in hard_ids(i.verification()),
              json.dumps(i.verification()["hard_failures"]))

        # ---------------- J. 反例 8：材料缺失
        print("\n[J] 反例：材料缺失")
        empty = tmp / "J_input"
        empty.mkdir(parents=True, exist_ok=True)
        (empty / "case.json").write_text("{}", encoding="utf-8")
        j = Case("nomaterial", empty, tmp / "J")
        rc, log = j.prep(input_dir=empty)
        check("J1 无材料时 prep 退出码 2", rc == 2, log[-200:])
        rc2, log2 = j.assemble()
        check("J2 无材料时 assemble 退出码 2（不许假装成功）", rc2 == 2, log2[-200:])

        # ---------------- K. 反例 9：关系悬空
        print("\n[K] 反例：相互作用两端指向不存在的实体")
        k = Case("dangling", example, tmp / "K")
        k.prep()
        mech = k.base_mech()
        mech["interactions"][0]["object"] = "E77"
        fp = tmp / "mech_dangling.json"
        fp.write_text(json.dumps(mech, ensure_ascii=False), encoding="utf-8")
        rc, log = k.assemble(mechanism=fp)
        check("K1 悬空边被判硬伤",
              rc == 2 and "B10_edge_endpoints_drawn" in hard_ids(k.verification()),
              json.dumps(k.verification()["hard_failures"]))

        # ---------------- L. 反例 10：编造数值
        print("\n[L] 反例：图上出现材料里没有的数值")
        l = Case("num", example, tmp / "L")
        l.prep()
        mech = l.base_mech()
        mech["values_shown"] = [{"value": "88%", "text": "88%"}]
        fp = tmp / "mech_num.json"
        fp.write_text(json.dumps(mech, ensure_ascii=False), encoding="utf-8")
        rc, log = l.assemble(mechanism=fp)
        check("L1 编造数值被判硬伤",
              rc == 2 and "B12_no_invented_numbers" in hard_ids(l.verification()),
              json.dumps(l.verification()["hard_failures"]))

        # ---------------- 汇总
        failed = [r for r in RESULTS if not r["ok"]]
        print(f"\n=== 断言：{len(RESULTS)} 项，通过 {len(RESULTS) - len(failed)}，失败 {len(failed)} ===")
        if args.json:
            Path(args.json).write_text(json.dumps(
                {"total": len(RESULTS), "failed": len(failed), "results": RESULTS},
                ensure_ascii=False, indent=2), encoding="utf-8")
        return 0 if not failed else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
