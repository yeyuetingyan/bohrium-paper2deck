---
name: paper-intro
description: 依据给定科研材料与文献库，写出可直接进入论文的「引言与相关工作」四节（研究背景 / 相关工作 / 研究空白 / 贡献），并让每句论断都能回到材料原文与参考文献。当需要"写引言""整理相关工作""补引用""核对贡献"时使用；输入是 case.json + 材料 + .bib，输出是结构化 result.json（含正文、论断证据、分组、空白、贡献锚点与核验报告）。材料不足或读不到时给出可复核的 blocked/incomplete，而不是编造。
---

# paper-intro：引言与相关工作写作

把「科研材料 + 文献库」变成四节正文，并让**每一句都能回查**：句子逐字来自材料、引用能落到文献表、分组有比较维度、空白由已引文献推出、贡献有锚点。

## 何时使用

- 要写论文的引言 / 相关工作 / 研究空白 / 贡献，且必须以给定材料与文献为依据（不能引入材料外事实）。
- 要核对一份已有引言：引用是否解析得到、引文是否被顺手改写、数字是否材料外、相关工作是否真做了分组比较、贡献是否有锚点。

**不适用**：没有材料只有题目（本 Skill 不凭空写作）；需要实验设计或结果解释的章节。

## 一条命令

```bash
export PYTHONDONTWRITEBYTECODE=1
python scripts/run_intro.py --case /input/case.json --work /app/work --out /app/output
```

它会依次跑完四步，并在 `/app/work` 里**没有 `introduction.md` 时自动起草一份可核验的基线稿**（句子逐字取自材料、引用与来源都可回溯）——先保证有一份结构完整、可核验的交付，再由 Agent 改写提升。用法：

| 场景 | 命令 |
|---|---|
| 首次运行（自动起基线稿 + 核验） | `run_intro.py --case /input/case.json` |
| 已按下面「改进」写好交付物，只重跑核验 | `run_intro.py --case /input/case.json --no-draft` |
| 想丢弃已有稿，重新起基线 | `run_intro.py --case /input/case.json --draft` |

打印一行 JSON 摘要：`{"writing_status","case_status","drafted","checks","steps","outputs"}`。退出码 `0` = `complete`/`incomplete`；`2` = `blocked`/`failed`。

## 产物（`/app/output`）

| 文件 | 内容 |
|---|---|
| `introduction.md` | 四节正文，标题按「研究背景 / 相关工作 / 研究空白 / 贡献」顺序 |
| `result.json` | 结构化交付：`case_id`/`status`/`primary_result`/`evidence`/`uncertainty`/`artifacts`/`change_log` + **合同字段（内容不是文件名）** |
| `verification.json` | 交付层核验（下表 13 项逐条 pass/fail） |
| `check.json` | 写作层核验：结构 / 引用 / 论断 / 贡献 / 分组 / 空白 / 不变量 |
| `claims.jsonl` `contributions.jsonl` `groups.jsonl` `gaps.jsonl` `citation_map.json` | 论断证据、贡献锚点、分组比较、空白推导、文献元数据 |
| `diff.md` `review.md` | 修改差异与人工复核清单 |

合同字段在 `result.json` 根上**按同名镜像**一份（`introduction` = 正文与分节、`claims`/`contributions`/`groups`/`gaps` = `{count, items[]}`、`citation_map` = `{count, by_key}`、`check`、`review`），下游不必二次拼装。

## 改进（Agent 的工作）

自动基线稿只保证「结构完整、可核验」，**不等于写得好**。Agent 应读 `/app/work/facts.md`（逐条可引材料句 + 必须原样保留的数字与引用）后，改写 `/app/work` 下这六份文件，再跑 `--no-draft`：

| 文件 | 关键字段 |
|---|---|
| `introduction.md` | 四节正文；相关工作要**按维度分组比较**，不要逐篇摘要拼接 |
| `claims.jsonl` | `claim_id`/`claim_kind`/`text`/`citations[]`/`source{para_id,quote}`，`quote` 必须逐字在材料里 |
| `contributions.jsonl` | `contrib_id`/`text`/`anchors[{kind,ref,quote}]`（`kind` 限 section/figure/table/result/equation/appendix） |
| `groups.jsonl` | `group_id`/`dimension`/`compare_on`/`members[]`/`summary`（summary 要有比较结论与局限） |
| `gaps.jsonl` | `gap_id`/`statement`/`from_refs[]`（必须是表内文献）/`how_filled` |
| `citation_map.json` | `key`/`bibtex_key`/`authors`/`year`/`venue`/`title`/`doi` |

## 两个状态（独立，不要混用）

| 状态 | 来源 | 含义 |
|---|---|---|
| `writing_status` | `check.json.status` | 正文质量结论：`ok` / `partial` |
| `case_status` | 交付层核验 | 这次交付能不能直接用：`complete` / `incomplete`（软项没过）/ `blocked`（缺必填或案例读不到）/ `failed`（无产物） |

**状态由核验决定，不由乐观决定。** 正文可以 `ok` 而交付 `blocked`。

## 交付层核验（13 项，`verification.json`）

| 核验项 | 硬 | 判据 |
|---|---|---|
| `case_readable` | ✓ | `case.json` 可读且合同或材料非空 |
| `introduction_sections_present` | ✓ | 四节都能定位（中英标题都认） |
| `claims_have_evidence` | ✓ | 每条论断都有 `source.quote` |
| `evidence_quote_verbatim` | ✓ | 每条引文都能在材料里逐字找到（去空白标点比对） |
| `citations_resolve` | ✓ | 正文与论断里的引用都能落到 `citation_map`（`[3]`/`n:3`/BibTeX key 归一） |
| `citation_map_complete` | ✓ | 每条文献都有作者/年份/来源 |
| `groups_comparative` | ✓ | 每组都有 `dimension`/`compare_on`/成员/比较结论 |
| `groups_have_comparison` | | 过半分组在同一维度比较了 ≥2 篇（软项） |
| `gaps_cited` | ✓ | 每条空白都有表内 `from_refs` |
| `contributions_anchored` | ✓ | 每条贡献都有可定位锚点 |
| `contract_coverage` | ✓ | 合同字段都有非空内容 |
| `required_fields_present` | ✓ | 必填项齐全 |
| `missing_declared` | | 未满足项都写进 `missing_information`（软项） |

自动核验只覆盖**可机械比对**的部分：论断是否真被引文支持、分组是否合理、空白是否成立、贡献是否有价值，必须人工判断（写进 `check.json.unresolved`）。

## 失败模式

| 症状 | 原因 | 动作 |
|---|---|---|
| 退出码 2，`prep.json.reason = no_case` | 没有 `/input/case.json` | 确认挂载路径，不要改脚本 |
| `no_material` / `empty_material` / `unreadable_material` | 材料缺失、空、扫描版 PDF | 如实报 `blocked`，在 `missing_information` 写清缺什么 |
| `introduction_missing` | 既没自动起草也没 Agent 稿 | 去掉 `--no-draft` 重跑 |
| `claims_source_verified_rate < 1` | 论断 `quote` 被改写或不是材料原句 | 回 `facts.md` 抄原句 |
| `citations_unresolved > 0` | 正文用了表外编号 | 只用 `references.json` 里的条目 |
| `numbers_not_in_material > 0` | 出现了材料外数字 | 删掉或改成材料里的数 |
| `boilerplate_hits > 0` | "近年来受到广泛关注"式空转 | 换成具体问题与约束 |
| 软项没过 | 分组比较或缺口声明不足 | 补 `compare_on`/`summary`；或保留 `incomplete` |

**退出码 2 = 输入没得写，不是脚本坏了**；修输入后重跑，别对同一份坏输入反复重试。

## 依赖与限制

- Python ≥ 3.9，纯标准库；读 `.pdf` 材料需 `pymupdf`，读 `.docx` 走标准库。
- 调用脚本时设 `PYTHONDONTWRITEBYTECODE=1`，避免 `__pycache__` 混进提交包。
- 文献表若不带编号，`census.numbering_basis` 记为 `positional`（按出现顺序的**可复核假设**，不是原文事实）。
- 只处理给定材料内的事实；材料没写的东西一律标为作者判断或缺失。

## 最小示例

```bash
export PYTHONDONTWRITEBYTECODE=1
python scripts/run_intro.py --case examples/example_case.json --work /tmp/w08work --out /tmp/w08out
# 期望：writing_status=ok、case_status=complete、verification 13 项全 ok、输出 11 个文件
```

`examples/` 里的材料与文献为**示意性合成内容**，仅用于演示接口与形状，不代表真实文献结论。
