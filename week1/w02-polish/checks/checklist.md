# 交付自查清单（30 项）

交付前逐项过。**A–C 组任何一项不过就不要交。**

## A. 输入与运行（4 项）

- [ ] A1 `case.json` 的 `case_id` 已回填进 `result.json`，与案例编号一致
- [ ] A2 `style`、`target_language`、`audience` 三个字段都读到了，且改写时按 `style` 取语域
- [ ] A3 `work/prep.json` 的 `status` 为 `ok`（非 `ok` 请先看 `docs/ERROR_HANDLING.md` 的材料层表）
- [ ] A4 三段流水线跑完的退出码为 `0`（`2` = 材料不可用或缺改后全文，不是"跑完了"）

## B. 改得对（8 项）

- [ ] B1 `revised.md` 段落数与原文一致（`paragraphs_source == paragraphs_revised`）
- [ ] B2 段落顺序未变，没有段落被合并或拆分（`paragraph_added`/`paragraph_dropped` 为空）
- [ ] B3 `metrics.protected_preserved_rate == 1.0`（数字、单位、引用、图表指向、公式、URL、DOI 逐字守恒）
- [ ] B4 `metrics.protected_missing == 0` 且 `protected_extra == 0`
- [ ] B5 `metrics.unexplained_changes == 0`（没有"改了但没声明"的段落）
- [ ] B6 `metrics.similarity` 落在 0.85–0.97（低于 0.8 是重写，不是润色）
- [ ] B7 `metrics.edits` 的密度合理（约每千字符 3–5 条；远超说明在重写）
- [ ] B8 每条 `edits` 的 `before` 在原文对应段、`after` 在改后对应段**逐字**存在（`edit_before_not_found`/`edit_after_not_found` 为空）

## C. 没改坏（6 项）

- [ ] C1 `hedging_strengthened` 为空（或全部带声明）
- [ ] C2 `boost_added` 为空
- [ ] C3 `quantifier_strengthened` 为空；`universal_quantifier_removed` 若存在必须每条都已声明
- [ ] C4 `negation_lost` 为空
- [ ] C5 `conditional_lost` 为空
- [ ] C6 `causal_downgraded`、`correlation_upgraded` 为空（因果与相关的方向不许动）

## D. 术语与说明（5 项）

- [ ] D1 `glossary.tsv` 每一行的 `preferred` 已填、`status=locked`
- [ ] D2 `metrics.term_unified_rate == 1.0`（`term_not_unified` 为空）
- [ ] D3 缩写首次出现处给了全称（prep 的 `notes` 里若有"缩写先于全称定义"已处理）
- [ ] D4 `edits` 的 `type` 全部来自 10 类受控表（`edit_type_unknown` 为空）
- [ ] D5 `metrics.edits_with_reason == metrics.edits`（每条修改都有 ≥6 字符的理由）

## E. 产物齐备（4 项）

- [ ] E1 8 份产物齐：`revised.md`/`edits.jsonl`/`diff.md`/`glossary.tsv`/`consistency.json`/`check.json`/`review.md`/`result.json`
- [ ] E2 文件名与 `output_contract` 的键一一对应（键 → 默认文件名）
- [ ] E3 `result.json` 含 `status`、`case_id`、`primary_result`、`evidence`、`uncertainty`
- [ ] E4 `diff.md` 的条目数与 `edits` 条数一致，且每条含原文/改文/类型/理由四要素

## F. 可核验与可复用（3 项）

- [ ] F1 `check.json` 的 `issues` 里 high 为 0（medium 若存在，`review.md` 里逐条说明了为什么接受）
- [ ] F2 `python tests/selftest.py` 输出 `{"passed": 19, "failed": 0}`（现场真跑，不是读历史报告）
- [ ] F3 对照实验已按 `docs/BASELINE_PROTOCOL.md` 跑过，`tests/baseline-report.json` 里三约束与盲评标记齐全

---

### 快速机械自查

```bash
python - <<'PY'
import json
d = json.load(open("out/check.json", encoding="utf-8"))
m = d["metrics"]
hi = [i for i in d["issues"] if i["level"] == "high"]
print("status:", d["status"], "| high:", len(hi), "| medium:",
      len([i for i in d["issues"] if i["level"] == "medium"]))
print("protected:", m["protected_preserved_rate"], "| unexplained:", m["unexplained_changes"],
      "| term:", m["term_unified_rate"], "| sim:", m["similarity"])
print("reason rate:", f'{m["edits_with_reason"]}/{m["edits"]}')
assert not hi, hi
assert m["protected_preserved_rate"] == 1.0
assert m["unexplained_changes"] == 0
PY
```
