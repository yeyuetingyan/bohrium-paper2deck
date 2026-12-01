---
name: paper-latex
description: 把论文的 LaTeX 工程改到「编译得通、改得对、交得可用、复现得了」，并留下可逐条回查的证据：五环链路 = 扫描工程 → 采一份带来源行号的证据清单（采样）→ 用机器按材料生成章节骨架 → Agent 只填内容 → 真编译 + 合同交付二次核验。触发词：LaTeX 编译报错、tex 改稿、交叉引用与 bib 不一致、表格列数不对、模板必填项缺失、复现编译环境、投稿前格式整理。
---

# paper-latex：LaTeX 写作与编译

## 用途

把一份 LaTeX 工程改到「编译得通、改得对、交得可用、复现得了」，并且**每一步都有证据**：
静态核验给文件与行号，真编译给引擎与轮次，改动登记给 before/after 与理由。

**本机没有 TeX 引擎时如实标注 `compile.status = "not_attempted"`，绝不伪造编译成功或 PDF。**

## 适用条件

- 交来的 `.tex` 编不过，或编译日志里有一堆报错需要逐条定位到文件与行号。
- 公式、表格、交叉引用、文献条目对不上（编号乱、列数不符、`\cite` 找不到 bib 条目）。
- 要按某个期刊模板补齐必填项，或需要一份可复现的编译命令与轮次说明。
- 已经有 PDF 但拿不到源码，需要交回「可继续编辑的源码」。

不适用：从零写一篇新论文；把扫描件 OCR 成 LaTeX；在没有引擎且不允许安装时伪造 PDF。

## 输入

运行时读 `/input/case.json`：

| 字段 | 说明 |
|---|---|
| `case_id` | 案例标识，必须回填到 `result.json` |
| `material_files` | 材料文件列表（`.tex` / `.bib` / `.bbl` / `.cls` / `.sty` / 图片 / `factsheet.md`…）。**顺序即契约**，决定内部编号，不要重排 |
| `output_contract` | 期望产物字段（`revised` / `changes` / `diagnosis` / `checklist` / `source_map` / `check` / `review`…） |
| `style` / `engine` | 可选；`engine` 会覆盖自动推荐的引擎 |
| `format_constraints` | 可选；模板相关约束 |

材料顺序决定内部编号：`main.tex` 排在第 1 位时标签/公式编号从该文件起算。
**若把材料改成别的顺序，先前生成的 `source_map.json` 会全部对不上。**

## 调用方式

**材料相对路径以执行时的当前目录为基准**：先把 `case.json` 里 `material_files` 列出的材料放到工作
目录（`/app/work`），在该目录**执行**下面三条命令。若在别处执行，请先 `cd /app/work` 或让材料的
相对路径可解析，否则会得到 `{"status":"failed","reason":"no_material"}`。

```bash
# 1) 环 1–2：扫描工程 + 采样（写 work/ 下的 structure.md / issues.jsonl / sampling.json / sampling.md）
#    采样把材料里的正文、表格、图、公式、文献、数据文件、日志、代码、附录逐类抄成「带来源行号的事实」
python scripts/tex_prep.py --case /input/case.json --out /app/work
#    只要采样与静态核验、不继续往下走时用 --sample-only

# 2) 环 3：机器骨架（写 work/skeleton.tex + skeleton.json）
#    壳用主文件自己的导言区，章节只取材料里真实存在的 \section，
#    每节留 %% source: 文件 行号 与 %% TODO(fill) <该节该翻哪几类采样>
python scripts/make_skeleton.py --work /app/work

# 3) 环 4：Agent 读 work/sampling.md + work/structure.md + work/skeleton.tex，
#    在骨架上填内容，写出六份交付物到 /app/work：
#    revised.tex / changes.jsonl / diagnosis.json / checklist.json / source_map.json / compile_plan.json

# 4) 环 5a：核验 + 真编译（有引擎时）+ 导出到 /app/output
python scripts/tex_assemble.py --case /input/case.json --work /app/work --out /app/output

# 5) 环 5b：合同字段交付成内容 + 二次核验（16 项，写 verification.json）
python scripts/answer_contract.py --case /input/case.json --out /app/output
```

资源入口是 `environment/resources.yaml`（清单里的路径都相对该文件所在目录）：它声明本 Skill 的
脚本、参考、示例与预装运行时（Python 标准库 + TeX 引擎），**不含任何二进制、预置答案或正式测试产物**。

`tex_assemble.py` 参数：`--revised --changes --diagnosis --checklist --source-map --plan`（默认在 `--work`
里按同名文件找）、`--engine pdflatex|xelatex|lualatex`、`--max-passes`、`--timeout`、`--no-compile`
（只做静态核验，适合无引擎环境）。编译产物落在 `/app/output/_build/`。

## 两条硬规矩

1. **状态由核验决定，不由乐观决定。** `compile.json` 说 `ok` 才是真编过；诊断里写 `fixed` 就必须有
   对应的改动记录。宁可交一份诚实的 `incomplete`，也不要交一份"看起来全绿"的假报告。
2. **合同字段要交内容，不能交文件名。** 第一次动作是逐条读 `output_contract`；`"revised": "revised.tex"`
   这种填法是错的——字段里应该是源码本身、诊断条目、改动清单和来源映射。

## 输入与输出的形态

`result.json` 的合同字段（由第 4 步写入）：

| 字段 | 形态 |
|---|---|
| `revised` | `{path, text, lines, engine, passes, compile_status, pdf, pdf_bytes}` |
| `changes` / `checklist` / `source_map` | `{count, items[]}`（`checklist` 另带 `documentclass` 与 `missing[]`） |
| `diagnosis` | `{engine, count, by_kind, items[], unhandled_high}` |
| `check` | `{status, metrics, issues, unresolved}` |
| `review` | `{path, text}` |
| `compile` | `{status, engine, passes, artifacts, log_tail}` |

另有两个**贯穿全程的状态**，不要混为一谈：

| 状态 | 取值 | 由谁决定 |
|---|---|---|
| `compile_status` | `ok` / `failed` / `not_attempted` | 真编译结果（`compile.json`） |
| `case_status` | `complete` / `incomplete` / `blocked` / `failed` | 16 项核验（`verification.json`） |

`blocked` = 材料不可用或问答题没作答；`incomplete` = 有产物但没覆盖全部必填项。

## 异常处理

| 情况 | 症状 | 动作 |
|---|---|---|
| `case.json` 缺失/为空 | `tex_prep.py` 报 `{"status":"failed","reason":"no_case"}` | 停，退出码 2，说明材料不可用 |
| 材料里没有 `.tex` | `reason="no_tex"` | 停，退出码 2，不要臆造源码 |
| 宏包缺失 | 日志 `File \`xxx.sty' not found` | 记 `missing_package`，给出安装命令或替代宏包；不要假装编过 |
| 报错级联 | 第一条错后几十条连错 | 只修**第一条**根因，重编；`diagnosis.json` 里标 `cascaded_of` |
| 引擎不存在 | `which pdflatex` 为空 | `compile.status="not_attempted"`，仍交静态核验与改动 |
| 交付稿缺失 | 第 3 步找不到 `revised.tex` | 退出码 2，不产出半成品 `result.json` |
| 采样缺失 | `make_skeleton.py` 报 `{"status":"failed","reason":"no_sampling"}` | 先补跑环 2（`tex_prep.py`），不要手写骨架 |
| 找不到主文件 | `reason="no_main_file"` | 检查材料里是否有 `\documentclass`；不要拿 `factsheet.md` 充当主文件 |

## 依赖与版本

| 依赖 | 版本 | 说明 |
|---|---|---|
| Python | ≥3.9 | 只用标准库，无第三方包 |
| TeX 发行版 | TeX Live 2022+ / MiKTeX 22+ | 仅第 3 步真编译需要；`pdflatex`/`xelatex`/`lualatex` 任一即可 |
| 中文字体 | 仅 `xelatex` 编译中文时需要 | 缺字体按"缺字体"处置，不要静默换引擎 |

无引擎环境下前两步与第 4 步仍可完成（静态核验 + 合同交付 + 核验），第 3 步标 `not_attempted`。

## 最小调用示例

```bash
python scripts/tex_prep.py    --case examples/sample_project/case.json --out /tmp/work
python scripts/make_skeleton.py --work /tmp/work
cd examples/sample_project && python ../../scripts/tex_assemble.py --case case.json --work /tmp/work --out /tmp/out
python ../../scripts/answer_contract.py --case case.json --out /tmp/out
```

（以上为**示意调用**：材料相对路径以当前目录为基准，所以装配一步先 `cd` 进材料目录。
以下为**示意输出**，用 `examples/sample_project/` 里的小工程跑出来的形状，不是正式案例结果。）

```json
{"compile_status": "ok", "case_status": "complete", "checks_passed": 16, "checks_total": 16}
```

`/tmp/out/` 应出现：`result.json`、`verification.json`、`check.json`、`compile.json`、`diff.md`、
`revised.tex`、`source_map.json`，以及 `_build/` 下的 PDF 与编译日志。

## 为什么要"采样 + 机器骨架"

- **采样（环 2）解决"只看正文"的盲区**：材料里除了 `.tex` 正文，还有数据文件、编译日志、代码、附录。
  `sampling.json` 把 9 类来源**逐条**抄成 `{category, source, where, value, kind, line}`，并且**每一类都要写
  「用了没 + 理由」**（没用也要写明"材料里没有这类来源"）。交付时会核验采样是否被真的登记过
  （`sampling_recorded`），所以"跳过采样、直接写稿"这一手在路上就会被抓住。
- **机器骨架（环 3）把"结构"从生成内容里剥出来**：壳用主文件自己的导言区，章节标题只取材料里**真实存在**
  的 `\section`，每节后面留 `%% source: 文件 行号` 与 `%% TODO(fill) <该节该翻哪几类采样>`。
  这样 Agent 只做它该做的判断（填内容、定诊断、写改动），结构由机器给，避免"骨架是人预置的"这种
  看起来整齐、实则与材料无关的稿子；交付时会核验骨架里**没有材料之外的新数字**（`skeleton_from_material`）。

## 方法要点

- **静态核验先于编译**：括号/环境配平、宏包顺序、表格列数、公式编号、交叉引用与 bib 一致性，
  这些问题不必等引擎报错，先给文件与行号。
- **改动必须可回溯**：每条改动登记 `before` / `after` / `reason` / `source`，没有来源的改动不写。
- **日志解析到行号**：`File`/`Line` 与 `l.NNN` 两套格式都要认，缺一就退化成"只知道有错"。
- **不新增材料外事实**：数字、术语、引用一律回材料里找；找不到就写进 `uncertainty`，不猜。
- **交付稿自包含**：正文里的 `\input{...}` 要在第 4 步内联进 `revised.tex`（并作为一条改动登记，
  `after` 记下内联后的正文），否则核验会报"交付稿仍有未解析的包含"。

## 自检

`python scripts/selfcheck.py`（`--json execution/results/selfcheck.json` 可落盘报告）会在临时目录里
**真跑五环**并做故障注入，共 **26 项断言**：

| 组 | 项数 | 覆盖 |
|---|---|---|
| A 基线 | 14 | 采样登记齐全、每类有判断、骨架由机器生成且无材料外数字、交付物齐全、合同字段是内容、核验 ≥16 项、双状态诚实 |
| B 对照 | 3 | 完整 9 类采样拿到的**事实条数与类别数严格多于**"只读正文+文献"的对照臂；对照臂把数据/日志/代码/附录如实登记为"未采集" |
| C 反例 | 5 | 采样类别不写理由、骨架塞材料外数字、删交付稿、伪造来源映射引文、诊断里留未处理的高危项 —— 每一项都必须让对应核验变红 |
| D 降级 | 4 | 缺 `case.json` / 材料无 `.tex` / 缺采样 / 产物目录不存在 —— 退出码 2 且写明原因 |

## 限制

- 只处理文本型 LaTeX 工程；`.cls`/`.sty` 里的深层逻辑不重写，只报告冲突。
- 字体与宏包安装不在 Skill 内执行（可能触碰权限），只给命令与替代方案。
- 三线表、图注规范的"是否美观"属人工判断项，本 Skill 只给规范检查结果。
- 编译成功 ≠ 学术内容正确；内容层面的结论一律来自材料。
