"""按 docs/BASELINE_PROTOCOL.md 的口径比较两份输出，判定增益是否可验证。

用法：
    python scripts/compare_baseline.py <skill_out> <baseline_out> [--truth truth.json] [--json r.json]

两个目录都应是 `run_cite.py --out` 的产物（至少含 check.json；有
references_gbt7714.txt 时才算格式合规率）。

判定规则（预登记，见 docs/BASELINE_PROTOCOL.md 第 3.2 节）：
    1. false_positives 不高于基线
    2. 四项 recall 中至少三项严格高于基线，其余不低
    3. renumber_order_ok 为 true，且 after_dedupe 与真值（若有）一致
    4. gbt_compliance_rate 不低于基线
全部满足才 gain_verified=true；否则 false 并给出 reasons。
没有 --truth 时无法算 recall，退化为"结构可比对"，gain_verified 恒为 false
（口径要求召回必须对真值算，不允许自证）。
"""
import argparse
import json
import os
import re
import sys

NUM_RE = re.compile(r"\[(\d+(?:\s*[,\-–]\s*\d+)*)\]")


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def first_appearance_order(text):
    seen, order = set(), []
    for m in NUM_RE.finditer(text):
        for part in m.group(1).split(","):
            part = part.strip()
            if part.isdigit():
                lo = hi = int(part)
            else:
                bits = re.split(r"[–\-]", part)
                if len(bits) != 2 or not all(b.strip().isdigit() for b in bits):
                    continue
                lo, hi = int(bits[0]), int(bits[1])
            for n in range(lo, hi + 1):
                if n not in seen:
                    seen.add(n)
                    order.append(n)
    return order


def text_of(out, *names):
    for n in names:
        p = os.path.join(out, n)
        if os.path.isfile(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                return f.read()
    return ""


def gbt_compliance(out):
    txt = text_of(out, "references_gbt7714.txt").strip()
    lines = [l for l in txt.splitlines() if l.strip()]
    if not lines:
        return None, 0
    ok = 0
    for l in lines:
        numbered = re.match(r"^\[\d+\]\s+\S", l)
        caps = re.search(r"\[\d+\]\s+[A-Z][A-Z'\-]*\s+[A-Z]\b", l)
        etal_ok = ("et al" in l) or (l.count(",") <= 3)
        doi_ok = ("doi" not in l.lower()) or ("DOI: 10." in l)
        if numbered and caps and etal_ok and doi_ok:
            ok += 1
    return round(ok / len(lines), 4), len(lines)


def vector(out):
    ck = load(os.path.join(out, "check.json"))
    res_path = os.path.join(out, "result.json")
    res = load(res_path) if os.path.isfile(res_path) else {}
    rev = text_of(out, "manuscript_revised.md", "manuscript_revised.tex", "manuscript_revised.txt")
    order = first_appearance_order(rev)
    order_ok = bool(order) and order == sorted(order) and order[0] == 1
    rate, n_lines = gbt_compliance(out)
    primary = res.get("primary_result") or {}
    return {
        "dangling": sorted(ck.get("dangling") or []),
        "uncited": sorted(ck.get("uncited") or []),
        "missing": [i for i in ck.get("issues", []) if i.get("kind") == "missing_fields"],
        "duplicates_merged": ck.get("n_duplicates_merged") or 0,
        "n_entries": ck.get("n_entries") or 0,
        "after_dedupe": ck.get("after_dedupe") or primary.get("entries_after_dedupe") or 0,
        "status": res.get("status") or ck.get("status"),
        "renumber_order_ok": order_ok,
        "order_len": len(order),
        "gbt_compliance_rate": rate,
        "gbt_lines": n_lines,
    }


def missing_set(issues):
    s = set()
    for i in issues:
        for d in i.get("detail") or []:
            if isinstance(d, dict) and isinstance(d.get("index"), int):
                for f in d.get("missing") or []:
                    s.add((d["index"], f))
    return s


def recall(got, truth):
    if not truth:
        return None
    return round(len(set(got) & set(truth)) / len(set(truth)), 4)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("skill_out")
    ap.add_argument("baseline_out")
    ap.add_argument("--truth")
    ap.add_argument("--json")
    a = ap.parse_args()

    try:
        sk = vector(a.skill_out)
        bl = vector(a.baseline_out)
    except FileNotFoundError as e:
        print(json.dumps({"error": "missing check.json", "detail": str(e)}, ensure_ascii=False))
        return 2

    truth = load(a.truth) if a.truth else None
    out = {"skill": sk, "baseline": bl, "truth": bool(truth), "gain_verified": False,
           "reasons": []}

    if truth:
        t_dang = truth.get("dangling") or []
        t_unc = truth.get("uncited") or []
        t_dup = [p[0] for p in (truth.get("duplicates") or [])]
        t_miss = {(d["index"], f) for d in (truth.get("missing_fields") or [])
                  for f in d.get("missing") or []}
        sk_dup = [r.get("keep", r.get("new")) for r in
                  load(os.path.join(a.skill_out, "citation_map.json")).get("merged", [])]
        bl_dup = [r.get("keep", r.get("new")) for r in
                  load(os.path.join(a.baseline_out, "citation_map.json")).get("merged", [])]
        pairs = {
            "recall_dangling": (recall(sk["dangling"], t_dang), recall(bl["dangling"], t_dang)),
            "recall_uncited": (recall(sk["uncited"], t_unc), recall(bl["uncited"], t_unc)),
            "recall_duplicates": (recall(sk_dup, t_dup), recall(bl_dup, t_dup)),
            "recall_missing": (recall(list(missing_set(sk["missing"])), list(t_miss)),
                               recall(list(missing_set(bl["missing"])), list(t_miss))),
        }
        out["recalls"] = {k: {"skill": v[0], "baseline": v[1]} for k, v in pairs.items()}
        sk_fp = (len(set(sk["dangling"]) - set(t_dang)) + len(set(sk["uncited"]) - set(t_unc)) +
                 len(missing_set(sk["missing"]) - t_miss))
        bl_fp = (len(set(bl["dangling"]) - set(t_dang)) + len(set(bl["uncited"]) - set(t_unc)) +
                 len(missing_set(bl["missing"]) - t_miss))
        out["false_positives"] = {"skill": sk_fp, "baseline": bl_fp}

        if sk_fp > bl_fp:
            out["reasons"].append(f"误报增加 {bl_fp}→{sk_fp}")
        strictly_higher = [k for k, (s_, b_) in pairs.items() if s_ is not None and b_ is not None and s_ > b_]
        any_lower = [k for k, (s_, b_) in pairs.items() if s_ is not None and b_ is not None and s_ < b_]
        if len(strictly_higher) < 3:
            out["reasons"].append(f"严格更高的召回不足 3 项（{len(strictly_higher)}/4）")
        if any_lower:
            out["reasons"].append(f"以下召回低于基线：{any_lower}")
        if not sk["renumber_order_ok"]:
            out["reasons"].append("重排顺序不是按首次出现的 1..k")
        if sk["after_dedupe"] != bl["after_dedupe"]:
            out["reasons"].append(f"去重后条目数不一致 {bl['after_dedupe']}→{sk['after_dedupe']}")
        if (sk["gbt_compliance_rate"] is not None and bl["gbt_compliance_rate"] is not None
                and sk["gbt_compliance_rate"] < bl["gbt_compliance_rate"]):
            out["reasons"].append(
                f"GB/T 合规率下降 {bl['gbt_compliance_rate']}→{sk['gbt_compliance_rate']}")
        out["gain_verified"] = not out["reasons"]
    else:
        out["reasons"].append("未提供 --truth：按口径不允许自证增益，gain_verified 固定为 false")

    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps({"gain_verified": out["gain_verified"], "reasons": out["reasons"],
                      "skill": sk, "baseline": bl}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
