---
name: paper-latex
description: 面对一份 LaTeX 科研工程，诊断它的真实编译错误与结构缺陷，交付一份能真编译出 PDF 的修订稿，并把每处改动、每条诊断、每个数字的来源都记下来；命令一次跑完 prep → 起草/机械修复 → 真编译 → 交付核验。
---

# LaTeX 科研写作与编译（诊断 → 修订 → 真编译 → 核验）

一个可被 Agent 调用的 Skill：把一份 LaTeX 工程修成**真的能编译出 PDF**的修订稿，并且让每一处改动
（before / after / kind / reason）、每一条诊断（根因 + 处置状态）都留在产物里。

## 何时使用 / 不适用

- 用：稿件编译不过（花括号、环境未闭合、表格列数对不上）、要按模板补齐要素、要逐条说明改了什么。
- 用：要把 `\input` 的子文件合并成一份可独立编译的交付稿，并给出数值来源映射。
- 不用：要求改变科学结论或重写论证（本 Skill 只修结构与可编译性，不改数值与表述的强弱）。
- 不用：文献库里没有的引用键——本 Skill **不会编造条目**，只会按规则删除无效引用并留痕。

## 一条命令

```bash
python scripts/run_tex.py --case /input/case.json --work /app/work --out /app/output
```

| 参数 | 默认 | 说明 |
|---|---|---|
| `--case` | `/input/case.json` | 案例说明（工程路径、模板要素、`output_contract`） |
| `--work` | `/app/work` | 中间产物与 Agent 交付物的目录 |
| `--out` | `/app/output` | 最终产物（`result.json` 等） |
| `--revised` | `/app/work/revised.tex` | 直接指定修订稿 |
| `--no-draft` | 关 | 不自动起草，只处理 Agent 给的 `revised.tex` |
| `--max-passes` | `4` | 编译最多跑几轮（自动处理交叉引用/参考文献的多次往返） |
| `--engine` | 按案例/魔数 | `pdflatex` / `xelatex` / `lualatex` |

样例工程约 20 秒跑完（含 1–4 轮真编译）。

## Agent 要交付什么（放在 `--work` 里）

| 文件 | 内容 |
|---|---|
| `revised.tex` | 修订后的**单文件**主稿（`\input` 已内联，可独立编译） |
| `changes.jsonl` | 每处改动一行：`{file, location, kind, before, after, reason}` |
| `diagnosis.json` | 每条诊断：`{kind, line, detail, state: fixed/accepted/needs_confirm, fix}` |
| `checklist.json` | 模板必填项逐项 `present` 与缺口说明 |
| `source_map.json` | 数值 → 材料原文句子（让数字可回溯） |

没给 `revised.tex` 时，Skill 会**自动起草一份可编译的基线稿**：内联 `\input`、修剪表格多余单元格、
补表格行结束符、补未闭合环境与花括号、修正写错的 `\label/\cite` 键（最近匹配）、删掉文献库里
不存在的引用键，并把这些修复写进 `changes.jsonl`。这是"不加载 Agent"也能跑通的底线。

## 产物

| 文件 | 内容 |
|---|---|
| `result.json` | **主交付**：`compile_status`、`case_status`、`revision`（修订稿全文与行数）、`changes`、`diagnosis`、`checklist`、`source_map`、`verification`、`uncertainty`；合同字段在根上镜像 |
| `verification.json` | 14 项核验逐条 `ok/detail` |
| `revised.tex` | 交付的修订稿（`--out` 里也放一份） |
| `diff.md` | 改动的可读对照 |
| `compile.json` | 引擎、命令、轮次、产物、日志路径 |
| `compile.log` / `check.json` / `review.md` | 编译日志、结构核验、人工复核清单 |

## 两个状态

| 字段 | 取值 | 含义 |
|---|---|---|
| `compile_status` | `ok` / `failed` | 真编译是否产出 PDF（记录引擎、命令、轮次） |
| `case_status` | `complete` / `incomplete` / `blocked` / `failed` | 14 项核验是否全过（有硬项不过 → 降级） |

两个状态都由核验决定：`compile_status` 来自真跑，`case_status` 来自逐项检查，不由自述决定。

## 核验（14 项，写进 `verification.json`）

`case_readable`、`revised_delivered`、`compile_reproducible`（真编译 ok）、`errors_diagnosed`
（日志错误都进诊断）、`errors_addressed`（诊断都有处置）、`changes_traceable`（每条改动带位置与理由）、
`changes_cover_fixes`、`source_map_verbatim`（映射引文能在材料里逐字找到）、`numbers_in_material`、
`checklist_complete`、`check_clean`（没有 high 级问题）、`contract_coverage`、
`required_fields_present`、`missing_declared`。

## 失败模式

| 症状 | 原因 | 动作 |
|---|---|---|
| `compile_status=failed`、日志 `Extra alignment tab` | 表格行列数与声明不符 / 行缺 `\\` | 看 `changes.jsonl` 是否已修剪列数；补行结束符后重跑 |
| `Runaway argument` / `File ended while scanning` | 花括号或环境未闭合 | 重跑（自动补齐）或手工补 `\end{...}` |
| `File not found: sections/x.tex` | 交付稿里还有 `\input` | 内联子文件后重跑 |
| `undefined_citation` | 引用键不在文献库 | 补真实条目，或按"不留无效引用"删键并在 `diagnosis.json` 记为 `needs_confirm` |
| `check_clean` 失败 | 仍有 high 级问题 | 看 `check.json.issues`，逐条处置 |
| `errors_addressed` 失败 | 有 high 诊断没有 `state` | 每条诊断补 `fixed`/`accepted`/`needs_confirm` |

## 依赖与限制

- Python 3.10+（`requirements.txt`）；真编译需要 TeX 发行版，引擎按 `magic_engine` 或 `--engine` 选择。
- 结构与表格修复是确定性的、可复算；不改变数值、不改变论断强度。
- 已知限制：不生成新的科学内容；不解决 `\input` 找不到的缺失文件（只内联存在的）；不替作者补文献。

## 最小示例

```bash
python scripts/run_tex.py --case examples/example_case.json \
    --work /app/work --out /app/output
# → {"compile_status":"ok","case_status":"complete","drafted":true,"checks_passed":14,"checks_total":14}
```
