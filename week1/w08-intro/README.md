# paper-intro — 引言与相关工作写作 Skill

依据给定科研材料与文献库，产出可直接进入论文的四节正文（研究背景 / 相关工作 / 研究空白 / 贡献），并让每句论断都能回到材料原文与参考文献。

- **一条命令**：`python scripts/run_intro.py --case /input/case.json`
- **先有可核验的交付，再谈文笔**：没有现成稿时自动起一份结构完整、逐条可回溯的基线稿，再由 Agent 改写提升。
- **状态由核验决定**：`writing_status`（正文质量）与 `case_status`（交付可用性）是两个独立状态；缺什么就写 `blocked`，不编造。

## 快速开始

```bash
export PYTHONDONTWRITEBYTECODE=1
python scripts/run_intro.py --case examples/example_case.json --work /tmp/w08work --out /tmp/w08out
```

期望输出一行 JSON：`writing_status=ok`、`case_status=complete`、`verification` 13 项全 `ok`、`/tmp/w08out` 下 11 个文件。

## 目录

| 路径 | 作用 |
|---|---|
| `SKILL.md` | Skill 本体：何时用、一条命令、产物、两个状态、13 项核验、失败模式 |
| `scripts/run_intro.py` | **总入口**：prep → （自动起草）→ assemble → answer_contract |
| `scripts/intro_prep.py` | 确定性预处理：可引材料句、文献表、分组候选、空白/贡献候选、术语 |
| `scripts/intro_assemble.py` | 硬核验 + 导出：`check.json`/`result.json`/`diff.md`/`review.md` |
| `scripts/answer_contract.py` | 合同字段交付成**内容** + 二次核验 + `verification.json` |
| `scripts/verify_intro.py` | 写作侧预检：装配前就能拦住四节/引用/证据/分组问题 |
| `scripts/introkit.py` | 共用库：材料解析、证据核验、引用归一、指标 |
| `references/field-dictionary.md` | 字段语义、兜底文件名、文档格式差异 |
| `examples/` | 同一案例的完整输入与示意产出（合成为示意内容，非真实文献） |

## 输入 / 输出

输入：`/input/case.json`（`material_path`/`material_text`、`bibliography_path`、`audience`/`genre`/`language`、`format_constraints`、`output_contract`）。
输出：`/app/output` 下 `introduction.md`、`result.json`、`verification.json`、`check.json`、`claims.jsonl`、`contributions.jsonl`、`groups.jsonl`、`gaps.jsonl`、`citation_map.json`、`diff.md`、`review.md`。

`result.json` 顶层含 `schema`/`case_id`/`status`/`primary_result`/`evidence`/`uncertainty`/`artifacts`/`change_log`，并把合同字段按同名镜像到根上。

## 限制

- 只使用给定材料内的事实；材料未覆盖的内容标为作者判断或 `missing_information`。
- 自动核验只能发现可机械比对的硬伤，**不能判断论断是否真被引文支持**——那部分必须人工复核（见 `check.json.unresolved`）。
- 文献表无编号时按出现顺序给 `positional` 映射，这是可复核假设，不是原文事实。

## 维护

- 依赖：Python ≥ 3.9（纯标准库）；`.pdf` 材料需 `pymupdf`。
- 版本：`introkit/1.0`（2026-12-02，新增一条命令入口与自动基线稿）。
- 变更请同时更新 `SKILL.md` 的核验表与本文件。
