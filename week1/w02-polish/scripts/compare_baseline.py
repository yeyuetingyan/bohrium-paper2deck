"""按 docs/BASELINE_PROTOCOL.md 的口径对比两组产物（Skill 组 vs 基线组）。

用法：
    python scripts/compare_baseline.py <skill_out_dir> <baseline_out_dir> [--json report.json]

它只读两边的 check.json（指标来自同一套核验脚本，可比），按预先登记的口径判定：

    增益成立 ⇔ protected_preserved_rate 严格更高
               或 issues_high+issues_medium 不升且至少少 2 条；
    且 term_unified_rate 不低于基线。

任何一边缺 check.json 都会如实标注为"该组无核验账本"，而不是猜一个分数。
"""
import json
import os
import sys

HIGHER_BETTER = ("protected_preserved_rate", "term_unified_rate",
                 "edits_with_reason", "edits")
LOWER_BETTER = ("unexplained_changes", "issues_high", "issues_medium",
                "protected_missing", "protected_extra", "terms_drifted")
NEUTRAL = ("similarity", "edits_per_1k_chars", "minimal_edit_rate", "paragraphs_changed")


def load(out_dir):
    p = os.path.join(out_dir, "check.json")
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    return d.get("metrics") or {}


def verdict(skill, base):
    if not skill or not base:
        return {"gain_verified": None, "reason": "missing check.json on one side"}
    pp_s, pp_b = skill.get("protected_preserved_rate"), base.get("protected_preserved_rate")
    hi_b = (base.get("issues_high") or 0) + (base.get("issues_medium") or 0)
    hi_s = (skill.get("issues_high") or 0) + (skill.get("issues_medium") or 0)
    strict_up = (pp_s is not None and pp_b is not None and pp_s > pp_b)
    fewer = (hi_s <= hi_b and (hi_b - hi_s) >= 2)
    term_ok = (skill.get("term_unified_rate") or 0) >= (base.get("term_unified_rate") or 0)
    ok = (strict_up or fewer) and term_ok
    return {
        "gain_verified": bool(ok),
        "protected_preserved_rate": {"skill": pp_s, "baseline": pp_b, "strictly_higher": strict_up},
        "issues_high_medium": {"skill": hi_s, "baseline": hi_b, "at_least_two_fewer": fewer},
        "term_unified_not_worse": term_ok,
        "reason": "protected rate 严格更高" if strict_up else
                  ("硬错误至少少 2 条" if fewer else "两条主判据都没满足"),
    }


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out_json = sys.argv[sys.argv.index("--json") + 1] if "--json" in sys.argv else None
    if len(args) < 2:
        print(json.dumps({"error": "usage: compare_baseline.py <skill_out> <baseline_out>"}, ensure_ascii=False))
        return 2
    skill, base = load(args[0]), load(args[1])
    rows = []
    for k in HIGHER_BETTER:
        rows.append({"metric": k, "better": "higher", "skill": (skill or {}).get(k),
                     "baseline": (base or {}).get(k)})
    for k in LOWER_BETTER:
        rows.append({"metric": k, "better": "lower", "skill": (skill or {}).get(k),
                     "baseline": (base or {}).get(k)})
    for k in NEUTRAL:
        rows.append({"metric": k, "better": "neutral", "skill": (skill or {}).get(k),
                     "baseline": (base or {}).get(k)})
    rep = {"skill_out": args[0], "baseline_out": args[1],
           "verdict": verdict(skill, base), "rows": rows}

    print(f"{'metric':28s} {'better':8s} {'skill':>10s} {'baseline':>10s}")
    for r in rows:
        print(f"{r['metric']:28s} {r['better']:8s} {str(r['skill']):>10s} {str(r['baseline']):>10s}")
    print("\n增益判定：" + json.dumps(rep["verdict"], ensure_ascii=False))
    if out_json:
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
