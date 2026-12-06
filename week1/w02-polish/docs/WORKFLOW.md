# 完整调用流程

从空目录到可交付产物的最短路径，含每步的输入、输出与验收点。所有路径按平台运行契约书写（`/input/` 输入、`/app/work/` 中间、`/app/output/` 产物）。

## 0. 环境

```bash
python --version          # ≥3.9，纯标准库可跑 .md/.txt/.tex/.docx
pip install pymupdf       # 仅当输入是 .pdf
```

## 1. 看清输入（约 1 分钟）

```bash
cat /input/case.json
```

要确认的字段：

| 字段 | 为什么必须先看 |
|---|---|
| `case_id` | 回填进 `result.json`，评分按它对齐案例 |
| `manuscript_path` | 稿件路径；缺失时脚本按 `manuscript.md`/`draft.md`/`document.md`/`source.md`/`paper.md` 兜底 |
| `style` | `journal-article` / `thesis` / `grant-proposal` / `reviewer-response` / `abstract`，决定语域判据 |
| `glossary` | 任务给定术语表，**优先级最高**，会以 `status=prescribed` 写进草表 |
| `output_contract` | 键 → 默认文件名的映射，产物必须按它命名 |

## 2. 确定性地切分与标注

```bash
python scripts/polish_prep.py --case /input/case.json --out /app/work
```

产物（`/app/work/`）：

| 文件 | 用途 |
|---|---|
| `segments.json` | 全量结构：段、句、`cues`、`balance`、`protected` |
| `segments.md` | **给 Agent 读的工作台**：原文 + 必须原样保留清单 + 强度计数 + 候选问题 |
| `issues.jsonl` | 确定性检测到的候选问题（语法一致、名词化冗赘、逗号拼接、翻译腔、标点、英美拼写、绝对化、术语漂移、单位间距、缩写先于全称） |
| `glossary_draft.tsv` | 术语候选表：`term/preferred/variants/freq/status/kind/source/note` |
| `prep.json` | 阶段摘要：段落数、句数、问题分布、术语数、告警（`notes`） |
| `context.json`、`prep_check.json` | 上下文与自检账本 |

**验收点**：`prep.json` 的 `status` 为 `ok`；`segments` 数与 `paragraphs` 数合理；退出码为 `0`（`2` 代表材料不可用，见 `docs/ERROR_HANDLING.md`）。

## 3. Agent 改写（唯一需要模型判断的一步）

输入 `work/segments.md` + `work/glossary_draft.tsv` + `references/edit-taxonomy.md` + `references/strength-rules.md`，产出三份文件：

1. **`revised.md`** —— 完整润色后文本。段落数与顺序必须与原文一致（不得增删段落，`paragraph_added`/`paragraph_dropped` 会报）。
2. **`edits.jsonl`** —— 每行一处修改：
   ```json
   {"seg_id":"p0002b1","type":"grammar","before":"results shows","after":"results show","reason":"主谓一致：主语 results 为复数"}
   ```
   `type` 必须在受控表内（`references/edit-taxonomy.md` 的 10 类）；`before`/`after` 必须是原文/改文里**逐字存在**的片段；`reason` ≥6 字符。
3. **`glossary.tsv`** —— 把草表每行的 `preferred` 补齐、`status` 改成 `locked`。

规模参考（合成样例，15 段 / 37 句 / 3733 字符）：**14 条修改**、`similarity` 0.937。密度大约每千字符 3–5 条 —— 远超这个数字通常意味着在重写而非润色。

## 4. 确定性核验与导出

```bash
python scripts/polish_assemble.py --case /input/case.json --work /app/work \
  --revised /app/work/revised.md --edits /app/work/edits.jsonl \
  --glossary /app/work/glossary.tsv --out /app/output
```

不传 `--revised/--edits/--glossary` 时按候选文件名在 `--work` 下自动查找（`EDITS_CANDIDATES = ("edits.jsonl","edits.json","diff.jsonl","changes.jsonl")`）。

产物（`/app/output/`）：

| 文件 | 内容 | 评分关注点 |
|---|---|---|
| `revised.md` | 润色后完整文本 | 任务完成度 |
| `edits.jsonl` | 逐处修改清单 | 结果完整性 |
| `diff.md` | 原文/改文/类型/理由对照表 | **结果可核验性**（第三方据此判断"该不该改"） |
| `glossary.tsv` | 锁定术语表 | 结果完整性 |
| `consistency.json` | 逐段账本：不可变成分、强度线索、术语 | 可核验性 |
| `check.json` | 指标 + 问题清单（`level/kind/where/detail/span`） | 可核验性 |
| `review.md` | 人读报告 | 易用性 |
| `result.json` | 主结果：`status` + `case_id` + `evidence` + `uncertainty` + 哈希 | 契约字段 |

**验收点**：`check.json` 的 `status` 为 `ok`（或 `partial` 且原因已声明）；`issues` 里没有 high；`metrics.protected_preserved_rate == 1.0`；`metrics.unexplained_changes == 0`。任何一项不满足，回到第 3 步改 `edits`，不要改核验脚本。

## 5. 交付前自查

```bash
python tests/selftest.py --json tests/selftest-report.json   # 期望 19/19
```

再按 `checks/checklist.md` 逐项过一遍（6 组 30 项）。**逐条改完再交**：`check.json` 里 high 未清零就交付，等于把可自动发现的问题留给评审。

## 6. 时间预算

| 阶段 | 合成样例（15 段） | 一篇 20 页期刊稿（约 60 段） |
|---|---|---|
| prep | <1 s | 2–4 s |
| Agent 改写 | 1–2 轮模型调用 | 按段分批，建议每批 ≤15 段 |
| assemble | <1 s | 3–5 s |
| 自查 | 4 s | 4 s |

平台运行契约给的是 **64 次模型请求 / 900 s / 单响应 16384 tokens**：60 段稿按每批 15 段只需 4 次调用，改写预算充裕；**不要**为了"更稳"把同一段反复润色多轮 —— 同一段重复润色会让结论漂移（`similarity` 单调下降，`unexplained_change` 增多）。
