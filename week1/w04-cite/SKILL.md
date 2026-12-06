---
name: paper-cite
description: 把一份文稿的参考文献一次收干净——合并重复条目、重排引用序号、按 GB/T 7714 或 plain 样式重制文献表、找出悬空引用与从未被引的条目、按计划把该引而未引的句子补上标记；命令一次跑完，产物里每条改动与每个问题都留痕。
---

# 参考文献规范化与引用补全（一次跑完 + 可复核）

一个可被 Agent 调用的 Skill：读一份 Markdown/LaTeX 文稿与一份 `.bib`/纯文本文献库，产出**去重后的
文献表 + 重排后的序号 + GB/T 7714 引用表 + 引用拓扑检查**，并把每处改动（合并、重排、插入）写成
可回溯的记录。

## 何时使用 / 不适用

- 用：投稿前统一引用格式；同一文献在多处被编成不同编号；文献表里有重复条目；正文引用了不存在的编号。
- 用：要把"该引却没引"的句子补上引用标记（按计划，绝不自己猜位置）。
- 不用：判断"这句话该不该引"（本 Skill 只执行计划，不替作者做学术判断）。
- 不用：在线核实 DOI 是否真实存在（需要联网，明确不做，见 `uncertainty`）。

## 一条命令

```bash
python scripts/run_cite.py --case /input/case.json --out /app/output
```

| 参数 | 默认 | 说明 |
|---|---|---|
| `--case` | `/input/case.json` | 案例说明（文稿、文献库、样式口径） |
| `--manuscript` | 按案例 | 直接指定文稿 |
| `--library` | 按案例 | 文献库，可重复 |
| `--out` | `/app/output` | 产物目录 |
| `--format` | `gbt7714` | `gbt7714` / `plain` |
| `--insert` | 无 | 插入计划 JSON：`{"items":[{"anchor":"唯一片段","key":"bibkey"}]}` |

退出码 `0`（`status` 为 `ok`/`partial`）或 `2`（缺文稿/文献库等致命输入）。

## 产物

| 文件 | 内容 |
|---|---|
| `result.json` | **主交付**：`status`、`primary_result`、`references`、`manuscript`、`citation_style`、`check_summary`、`evidence`、`change_log`、`uncertainty` |
| `citation_map.json` | 引用映射：`style`/`renumbered`（旧号→新号）/`merged`（重复条目与依据）/`order`/`unresolved`（+`insertions`/`insert_missed`） |
| `references_deduped.bib` | 去重后的文献库 |
| `references_gbt7714.txt` | 按样式重排的文献表 |
| `manuscript_revised.md` | 重排（与插入）后的文稿 |
| `check.json` | 引用拓扑检查：悬空引用、未被引条目、缺字段、重复合并数、待补引用候选 |

## 引用拓扑检查（`check.json`，每条都带可操作明细）

| 字段 | 含义 |
|---|---|
| `dangling` | 正文引用了但文献表里没有的编号（`error`） |
| `uncited` | 文献表里有但正文从没引过的条目（`warn`） |
| `missing_fields` | 条目缺 `year` 等必填字段，附条目序号与字段名 |
| `n_duplicates_merged` | 合并掉的重复条目数（按 DOI / 标题+年份 / 作者+年份 + 标题相似） |
| `candidates_needing_citation` | 陈述句里没有引用标记、且带断言性表述的句子（候选，不自动插入） |
| `status` | `ok` / `partial`（有 error 级问题）/ `failed` |

## 补引用（Agent 的工作）

1. 读 `check.json.candidates_needing_citation`；
2. 写计划：`{"items":[{"anchor":"句子里唯一的片段","key":"bibkey"}]}`；
3. `--insert plan.json` 重跑。插入落在该 anchor 所在句的句末标点**之前**；该位置已有标记则合并
   `[6,9]`；LaTeX 用 `\cite{a,key}`。anchor 找不到或不唯一 → 记 `insert_anchor_not_found` 并把
   `status` 置 `fail`，**绝不猜位置**。

## 失败模式

| 症状 | 原因 | 动作 |
|---|---|---|
| `{"status":"failed","reason":"..."}`、退出码 2 | 缺文稿 / 缺文献库 / 文献库为空 | 检查 `--case` 与材料路径 |
| `dangling` 非空 | 正文引用了不存在的编号 | 补条目，或按计划改写该处引用 |
| `uncited` 非空 | 有些文献从没被引 | 补引用，或从文献表删掉 |
| `insert_anchor_not_found` | anchor 不在原文或不唯一 | 换一段更独特的片段作为 anchor |
| `missing_fields` | 条目缺 `year` 等 | 补字段后重跑（不猜年份） |

## 依赖与限制

- Python 3.10+ 标准库即可；文件名优先用 `.md`/`.json`/`.txt`（平台 Skill 资源不接受 `.jsonl`/`.tsv`）。
- 去重与重排是确定性的、可复算；同一输入必得同一输出。
- 已知限制：不做 DOI 在线核验；不判断"这句话该不该引"；不生成新的文献条目。

## 最小示例

```bash
python scripts/run_cite.py --case examples/example_case.json --out /app/output
# → {"status":"partial","entries":11,"after_dedupe":10,"citations":13,"renumbered":8,"issues":3}
```
