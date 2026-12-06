# paper-data-clean

把多篇文献的抽取记录清洗成**可统计、可追溯**的数据表。

一句话：**原始值永不改动，不敢确认的一律不猜。**

## 它做什么

| 步骤 | 脚本 | 产物 |
|---|---|---|
| 1 预处理（确定性） | `scripts/clean_prep.py` | `plan.json`（列映射 / 单位 / 问题 / 重复候选）、`rows.json`、`issues.md` |
| 2 裁决（Agent） | 写 `work/decisions.json` | 区间取值、合并、单位覆盖 |
| 3 清洗 + 核验（确定性） | `scripts/clean_assemble.py` | `clean.csv`、`clean.json`、`change_log.json`、`pending.json`、`report.md`、`result.json`、`verification.json` |

## 三类"看起来一样"的行

| 情况 | 例子 | 处理 |
|---|---|---|
| 同一条记录被录两遍 | 两行 MAPbI3 / PCE / 1 sun / exp-A | 可合并（须声明理由） |
| 同一次测量两种单位 | 35 ns 与 0.035 µs | 可合并，并记录换算公式 |
| **同一材料不同实验** | exp-A 与 exp-B 都是 23.5% | **绝不合并**（保留两行） |

`plan.json` 只给"重复候选"，合并必须由 `decisions.json` 显式声明；合并幽灵候选会被核验抓出来。

## 十项核验

硬伤（`blocked` + 退出码 2）：`rows_accounted`、`missing_not_filled`、`conversion_recomputes`、
`merges_declared`、`fields_in_dictionary`、`units_allowed`、`changes_have_rule`
软伤（`partial`）：`value_coverage`、`pending_listed`、`no_point_estimate_without_reason`

## 用法

```bash
# 1) 预处理
python scripts/clean_prep.py --case /input/case.json --out /app/work

# 2) Agent 读 plan.json，写 work/decisions.json

# 3) 清洗 + 核验 + 交付
python scripts/clean_assemble.py --case /input/case.json --work /app/work --out /app/output
```

`decisions.json`：

```json
{
  "point_estimates": {"R006": {"value": 1.5, "reason": "区间中值，用于汇总；原区间保留"}},
  "merges": [{"candidate_id": "D01", "keep": "R001", "drop": ["R002"], "reason": "同一记录重复录入"}],
  "unit_overrides": {"R005": {"unit": "mM", "reason": "原文为 mM，抽取丢前缀"}},
  "field_overrides": {"sample": "material"}
}
```

## 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
```

23 项断言，含 5 组"故意做错"的裁决（合并幽灵候选 / 区间无理由 / 未知单位 / 不给裁决 / 空表）与 2 条降级路径。

## 目录

```
SKILL.md                    入口（frontmatter + 流程 + 十项核验 + 失败模式）
SUBMISSION.md               题面要求的提交说明（好任务 / 好作品 / 好效果）
README.md                   本文件
scripts/clean_kit.py        单位表、区间解析、字段归一、安全换算
scripts/clean_prep.py       预处理
scripts/clean_assemble.py   清洗 + 核验 + 交付
references/rules.md         规则库 R01–R10（编号/适用条件/失效情形/优先级）
references/unit-table.md    单位换算表与量级保护
references/field-map.json   字段同义词 + 允许单位白名单
examples/case.json          合成脏数据集（11 行）
examples/decisions.json     裁决样例
tests/selftest.py           23 项断言
tests/selftest-report.json  最近一次自检结果
```

## 边界

- 不解析 PDF、不检索文献、不判断数值物理合理性
- 同义不同物只做建议，不落表
- 单位表需按学科扩（改 `clean_kit.py` 的 `UNITS` + `field-map.json` 的 `allowed_units`）
