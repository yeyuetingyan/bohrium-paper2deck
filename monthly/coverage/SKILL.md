---
name: search-coverage-audit
description: 审计检索策略对「已知相关文献参考集」的覆盖率——冻结参考集当分母、逐条判定命中/遗漏、把漏检归因落到具体查询式与字段、验证补检是否真的带来新增命中，并保留残余遗漏。当任务要求"检索覆盖率""遗漏分析""补检是否有效""参考集比对""检索策略评估"时使用。
---

# search-coverage-audit

## 三条底线（先读）

1. **分母只能来自冻结的参考集**。脚本会记下参考集的 sha256；报告里若把参考集改小或改大，核验会报 `refset_unchanged` 失败 —— 这就是防"以结果定义分母"。
2. **没找到 ≠ 不相关**。未命中条目必须留在清单里、逐条归类原因；不许从清单里划掉。
3. **补检要有实质新增**。声称"补检降低了遗漏"就必须指出新命中了参考集里的哪几条；换同义词重跑（无新增命中）会被判 `iteration_has_new_hits` 失败。

## 何时触发

- 系统综述 / 指南制定前的检索策略自检
- 想知道"我的检索漏了哪些已知文献、漏在哪一步"
- 补检之后要证明"遗漏真的下降了"

## 输入

- `/input/case.json`（含 `output_contract`）与 `task.md`
- `materials/reference-set.json`：**冻结的已知相关文献**（分母），字段 `ref_id / title / year / doi`
- `materials/search-results.json`：检索结果（`id / title / year / doi / source / query_id`）
- `materials/queries.json`：查询日志（`id / query / field / year_from / year_to / source / iteration`）
- 以上键名可换（`known-set.json` / `results.json` / `query-log.json` 都会被识别）

## 流程（三步，第一与第三步确定性）

### 第 1 步：`scripts/coverage_prep.py`

```bash
python scripts/coverage_prep.py --input /input --out /app/work
```

产出 `work/plan.json`（冻结参考集 + 哈希、查询日志、**命中矩阵**、覆盖率、漏检候选、受控归因词表）与 `work/frozen_refset.json`、`work/materials.json`。

命中判定顺序：`exact_doi` → `title_year` → `fuzzy_title`（题名相似度 ≥ 0.85）。

### 第 2 步：Agent 写 `work/report.json`

```json
{
  "verdicts": [
    {"ref_id": "K003", "status": "miss", "cause": "query_term_gap",
     "evidence": {"query_id": "Q01", "field": "title,abstract",
                  "note": "查询式未含 interface/passivation 同义表达，2024 年新记录未被召回"}}
  ],
  "iterations": [
    {"iteration": 1, "queries_added": ["Q01","Q02"], "new_hits": ["K001","K002"]},
    {"iteration": 2, "queries_added": ["Q03"], "new_hits": ["K006"]}
  ],
  "coverage_after": 0.8333,
  "notes": "残余遗漏已归因；未声称对全部数据库实时覆盖。"
}
```

受控归因词表（`cause`）：`query_term_gap`（同义表达未覆盖）/ `field_restriction`（字段过窄）/ `time_window`（时间窗截断）/ `source_not_indexed`（来源未收录）/ `identifier_anomaly`（标识异常）/ `metadata_missing`（元数据缺失）/ `unclassified`（归不了，但必须写清为什么）。

### 第 3 步：`scripts/coverage_assemble.py`

```bash
python scripts/coverage_assemble.py --work /app/work --out /app/output
```

产出 `result.json`（合同字段在根上）、`coverage.md`（含逐条遗漏表）、`misses.csv`、`iteration-effect.json`、`report.md`、`verification.json`。

## Validation（十项，脚本执行并逐条落盘）

| 检查 | 判据 | 硬/软 |
|---|---|---|
| `report_present` | 有归因结论 | 硬 |
| `misses_covered` | 每条漏检都被归类 | 硬 |
| `causes_valid` | 原因在受控词表内 | 硬 |
| `cause_evidence_present` | 每条归因带查询/字段/说明（`unclassified` 要写为什么） | 硬 |
| `new_hits_from_refset` | 声称的新命中必须来自参考集 | 硬 |
| `iteration_has_new_hits` | 加了查询却没有新增命中 → 判"补检空转" | 硬 |
| `refset_unchanged` | 参考集 sha256 与冻结值一致、条数未变 | 硬 |
| `no_forbidden_claims` | 不冒称"实时覆盖全部数据库 / 无遗漏"（**否定语境会跳过**，如"未声称实时覆盖"） | 硬 |
| `contract_fields_present` | 合同字段齐全 | 硬 |
| `coverage_reported` | 覆盖率前后都可核 | 软 |

## 两个状态怎么读

- `status = ok`：十项全过
- `status = partial`：无硬伤但有软伤
- `status = blocked` + 退出码 2：出现硬伤 → 不要交，按 `failed_hard` 修

## Failure modes

| 症状 | 动作 |
|---|---|
| `reason=no_reference_set`（rc2） | 缺 `materials/reference-set.json`；没有分母就不能算覆盖率 |
| `reason=no_results`（rc2） | 缺检索结果文件 |
| `misses_covered` 失败 | 把漏检逐条补进 `verdicts`（宁写 `unclassified` + 说明，也不要漏） |
| `cause_evidence_present` 失败 | 归因要落到具体 `query_id` / `field` / 备注，不能只写"数据库覆盖不足" |
| `iteration_has_new_hits` 失败 | 那次补检没有新命中：如实写成"未产生新增"，或改检索式后重跑 |
| `refset_unchanged` 失败 | 参考集是分母，不许事后改动；要新增已知文献必须显式标注为新版本并重新冻结 |
| `no_forbidden_claims` 失败 | 把"已实时覆盖全部数据库"改成"本报告只对冻结参考集计算覆盖率" |

## 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
python demos/fail_demo.py
```

23 项断言真跑「冻结参考集 → 命中判定 → 归因核验」，含 8 组"故意做错"的报告（漏归类 / 原因非法 / 无证据 / 幽灵命中 / 补检空转 / 冒称全库覆盖 / 诚实否认不误报 / 分母被改）与 2 条降级路径。

## 预算与边界

- 预处理与核验是纯脚本，Agent 只写一遍归因；3 个案例不需要 64 次请求。
- **不联网检索**：覆盖率只对给定参考集与给定结果集成立，不声称对全网穷尽（这一点写进 `uncertainties`）。
- 命中判定是 DOI/题名规则，不做语义相似；标题近似匹配阈值 0.85，可能漏判（漏判会让覆盖率偏低，不会虚高）。
- 不做文献质量评价、不做纳排决策。
