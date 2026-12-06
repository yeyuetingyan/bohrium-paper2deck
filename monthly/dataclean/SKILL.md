---
name: paper-data-clean
description: 把多篇文献的抽取记录清洗成可统计的数据表——字段归一、单位换算、重复记录与同义名归一去重、缺失与异常报告、行级变更记录与待确认清单，每个改动都能沿规则编号回到输入行。当任务要求"文献数据清洗""抽取结果标准化""单位统一""去重与同义词归一""可追溯导出"时使用。
---

# paper-data-clean

## 两条硬规矩（先读）

1. **原始记录永不改动**。单位换算只生成 `value_std` 新列，`value_raw` / `unit_raw` 原样留档；每个改动写进 `change_log.json`，带 `rule_id` 与输入行号。
2. **不敢确认的一律不猜**。缺值保持 `null`；区间与 ± 值不自动取中值；未知单位不换算；未映射列不硬塞；重复候选不自动合并 —— 全部进 `pending.json`，等人或 Agent 显式裁决。

## 何时触发

- 一组从 PDF/表格里抽出来的数据，列名不统一（`substance` / `材料` / `compound`）、单位混杂（`µM` 与 `mM` 并存）、有重复录入
- 下游要做汇总统计，但作者不敢确定"这几行是不是同一条记录"
- 需要向审稿人或合作者交代"每个数值是从哪篇哪页来的"

## 输入

- `/input/case.json`：`rows` / `records` / `table`（CSV 文本）之一，或
- `/input/materials/` 下的 `*.csv` / `*.tsv` / `*.json`（数组行）
- 可选 `materials/` 里的规则或说明文本（仅作文档，不做语义解析）

## 流程（三步，第一与第三步确定性）

### 第 1 步：`scripts/clean_prep.py`

```bash
python scripts/clean_prep.py --case /input/case.json --out /app/work
```

产出 `work/plan.json`（列映射、单位现状与换算建议、缺值/区间/未知单位、重复候选）与 `work/rows.json`（逐行原始记录）、`work/issues.md`（人读清单）。

### 第 2 步：Agent 裁决（唯一需要判断的一步）

读 `plan.json`，把"需要裁决"的东西写成 `work/decisions.json`：

```json
{
  "point_estimates": {"R006": {"value": 1.5, "reason": "汇总时取区间中值；原区间保留在 value_raw"}},
  "merges": [{"candidate_id": "D01", "keep": "R001", "drop": ["R002"],
              "reason": "同材料+指标+条件+实验，两位抽取者录入同一条记录"}],
  "unit_overrides": {"R005": {"unit": "mM", "reason": "原文写作 mM，抽取时丢了前缀"}},
  "field_overrides": {"sample": "material"}
}
```

裁决规则：

| 情况 | 做法 |
|---|---|
| 同一 material + metric + condition + **experiment** 出现多行 | **可能是重复记录也可能是多次读数**：只有确认是同一记录才合并，并写 reason |
| 同材料不同 experiment | 一律**不合并**（不同实验的相同读数必须留两行） |
| 缺值 | 不填补，留 `null` 并进待确认 |
| 区间 / ± | 默认不取中值；要汇总才声明 `point_estimates` 并写理由 |
| 未知单位 | 查 `references/unit-table.md` 后再 `unit_overrides`；查不到就保持原样 |
| 未映射列 | `field_overrides` 给规范字段名；给不出就保留并说明 |

### 第 3 步：`scripts/clean_assemble.py`

```bash
python scripts/clean_assemble.py --case /input/case.json --work /app/work --out /app/output
```

产出：`clean.csv` / `clean.json`（可统计表）、`change_log.json`（行级变更）、`pending.json`（待确认）、`report.md`（覆盖度与异常报告）、`result.json` + `verification.json`。

## Validation（十项，脚本执行并逐条落盘）

| 检查 | 判据 | 硬/软 |
|---|---|---|
| `rows_accounted` | 输入行 = 输出行 + 已声明合并行 | 硬 |
| `missing_not_filled` | 缺值行不得出现值 | 硬 |
| `conversion_recomputes` | 用变更记录里的公式重算，结果必须与 `value_std` 一致 | 硬 |
| `merges_declared` | 只允许合并 `plan` 里的重复候选，且被合并行必须属于该候选 | 硬 |
| `fields_in_dictionary` | 出现的规范字段必须在 `references/field-map.json` 里 | 硬 |
| `units_allowed` | 输出单位必须在白名单内 | 硬 |
| `changes_have_rule` | 每条变更必须带 `rule_id` | 硬 |
| `value_coverage` | 标准值覆盖率（诊断用，低于 50% 视为软伤） | 软 |
| `pending_listed` | 待确认清单存在且条数可核 | 软 |
| `no_point_estimate_without_reason` | 每次区间取值都必须写理由 | 软 |

## 两个状态怎么读

- `status = ok`：十项全过
- `status = partial`：无硬伤但有软伤（覆盖率低 / 区间取值缺理由）→ 看 `failed_soft`
- `status = blocked` + 退出码 2：出现硬伤（合并未声明 / 缺值被填 / 换算对不上 / 单位越界）→ **不要交付**

## Failure modes

| 症状 | 动作 |
|---|---|
| `reason=no_rows`（退出码 2） | 检查 `case.json` 是否有 `rows/table`，或 `materials/` 里是否有 csv |
| 列全未映射 | 往 `references/field-map.json` 的 `fields` 里加同义词（不写死在脚本里） |
| 单位全未知 | 查 `references/unit-table.md`；仍没有就进待确认，不要换算 |
| 合并被判违规 | 只能在 `plan.json` 的 `duplicate_candidates` 里合并；行号必须属于该候选 |
| 覆盖率过低 | 通常是缺值或区间太多：先裁决，再重跑 assemble |

## 规则库 / 单位表 / 字段字典

- `references/rules.md`：**编号规则 R01–R10**，含适用条件、失效情形、冲突优先级
- `references/unit-table.md`：单位换算表（含复合单位与量级前缀）
- `references/field-map.json`：字段同义词与允许单位白名单（改这里就能适配新数据）

## 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
```

23 项断言真跑「预处理 → 裁决 → 清洗 → 核验」，含 5 组"故意做错"的裁决（合并不存在的候选、区间取值不写理由、未知单位、不给裁决、空表）与 2 条降级路径。

## 预算与边界

- 预处理与清洗都是纯脚本，Agent 只做一遍裁决；3 个案例不需要 64 次模型请求。
- 只处理**表格型抽取记录**；不做 PDF 解析、不做文献检索、不判断数值的物理合理性。
- 单位表覆盖浓度 / 质量浓度 / 时间 / 温度 / 压力 / 质量 / 长度 / 比例 / 电流电压等常见类别；学科特有单位需扩表。
