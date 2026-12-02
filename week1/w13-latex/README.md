# paper-latex — LaTeX 科研工程：诊断、修订、真编译、核验

把一份 LaTeX 科研工程修成**真的编译得出 PDF**的修订稿，并留下可复核的过程：每处改动
（before/after/kind/reason）、每条诊断（根因 + `fixed`/`accepted`/`needs_confirm`）、每个数字的来源句子。

Skill 本体是 `SKILL.md`；本文件是给人看的使用与维护说明。

## 快速开始

```bash
pip install -r requirements.txt
python scripts/run_tex.py --case /input/case.json --work /app/work --out /app/output
```

一条命令 = `tex_prep.py`（读工程结构）→ 起草/机械修复（没有 `revised.tex` 时）→ `tex_assemble.py`
（真编译 + 日志解析 + 结构核验）→ `answer_contract.py`（合同字段交内容 + 14 项核验 + 双状态）。

只跑某一步：

```bash
python scripts/tex_prep.py      --case /input/case.json --out /app/work
python scripts/tex_assemble.py  --case /input/case.json --work /app/work --out /app/output --revised /app/work/revised.tex
python scripts/answer_contract.py --case /input/case.json --out /app/output --work /app/work
```

## 目录

| 路径 | 作用 |
|---|---|
| `SKILL.md` | Skill 定义：一条命令、Agent 交付物、产物、核验项、失败模式 |
| `scripts/run_tex.py` | 一条命令的驱动：起草 + 机械修复 + 真编译 + 核验 |
| `scripts/tex_prep.py` | 工程结构：章节、表格、公式、引用、label、占位符、编号值 |
| `scripts/tex_assemble.py` | 真编译（最多 4 轮）、14 类日志错误解析、结构与改动核验 |
| `scripts/answer_contract.py` | 合同字段交成内容、双状态、`verification.json`（14 项） |
| `scripts/texkit.py` | 公共内核：括号/环境/表格/日志/数值核验 |
| `examples/sample_project/` | 故意带 5 处缺陷的样例工程（花括号、未闭合 itemize、表格多列、引用键、label 拼写） |
| `examples/example_case.json` | 最小案例 |
| `references/` | 字段字典、log 解析规则、核验规则、不变量 |
| `GITHUB_URL.txt` | 公开仓库链接 |

## 输入 / 输出

**输入**：`case.json` + LaTeX 工程（`main.tex` 与其 `\input` 子文件、`.bib`、材料）。

**输出**：`result.json`（主交付）、`verification.json`（14 项）、`revised.tex`、`diff.md`、
`compile.json`、`compile.log`、`check.json`、`review.md`。

## 起草（没有 Agent 时的底线）

`run_tex.py` 会在缺少 `revised.tex` 时自动起草，并把这些修复逐条写进 `changes.jsonl`：

1. 内联 `\input`/`\include`（平台只编译交付的那一份主文件）；
2. 修剪表格多余单元格（声明 3 列却给 4 个单元格）；
3. 补表格行结束符 `\\`（缺了会让下一行并进本行，报 `Extra alignment tab`）；
4. 补未闭合环境 `\end{...}`（按章节边界或文末）；
5. 按净深度补右花括号；
6. 修正写错的 `\label`/`\cite` 键（最近匹配）；
7. 删掉文献库里不存在的引用键（**不编造条目**，该处论断的支撑需要作者重补）；
8. 确保 `\end{document}` 存在。

样例工程从 5 条 high 问题 → `compile_status=ok`、14/14 核验通过。

## 两个状态

- `compile_status`：`ok` / `failed`（真跑出来的，带引擎、命令与轮次）；
- `case_status`：`complete` / `incomplete` / `blocked` / `failed`（14 项核验的结论）。

## 限制

- 只修结构与可编译性，不改数值、不改论断强度、不生成科学内容；
- 真编译依赖本机 TeX 发行版（样例在 MiKTeX 25.12 上验证）；
- 缺失的 `\input` 目标不会凭空出现，只在日志与诊断里如实报告。

## 维护

- 版本：`texkit/answer/1.0`（2026-12-02）
- 本次改动：新增 `run_tex.py` 一条命令（起草 + 7 类机械修复 + 真编译 + 核验）；`answer_contract.py` 输出 14 项核验与双状态。
- 自测：`python scripts/run_tex.py --case examples/example_case.json --work /tmp/w --out /tmp/o`
  → `{"compile_status":"ok","case_status":"complete","drafted":true,"checks_passed":14,"checks_total":14}`
