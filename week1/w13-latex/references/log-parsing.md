# 编译日志：错误分类与定位规则

第 3 步（`tex_assemble.py`）与 `answer_contract.py` 的 `diagnosis` 字段都依赖这里的规则。
所有分类都保留**原始日志片段**与**文件 + 行号**，不做二次解释性改写。

## 一、定位优先级

| 优先 | 模式 | 取到的位置 | 说明 |
|---|---|---|---|
| 1 | `l.NNN <源码片段>` | 行号 = `NNN` | 当前输入文件的上下文行，最可靠 |
| 2 | `File: <path> Line: NNN` | 文件 + 行号 | `\input`/宏包报错常见 |
| 3 | `<path>:NNN:` | 文件 + 行号 | 现代引擎（xelatex/lualatex）格式 |
| 4 | `! LaTeX Error: ...` 之后的 `See the ... manual` | 只有类型 | 无位置，记为 `unknown_position` |

一条报错同时命中多档时取序号最小的一条，其余作为 `also_matched` 保留。
**行号只用于定位，不要据此改写不相关的内容。**

## 二、七类错误（`by_kind` 的取值）

| kind | 触发文本 | 常见根因 | 处置 |
|---|---|---|---|
| `missing_package` | `File \`x.sty' not found` | 模板依赖未装 | 报包名；给 `tlmgr install x` 或替代宏包 |
| `missing_file` | `File \`x.tex' not found` / `! I can't find file` | `\input` 路径错 | 核对 `material_files` 顺序与相对路径 |
| `undefined_control_sequence` | `Undefined control sequence` | 拼写 / 缺宏包 / 引擎不兼容 | 看 `l.NNN` 行，判断是拼写还是宏包 |
| `environment_mismatch` | `\begin{x} on input line N ended by \end{y}` | 环境未配平 | 用 prep 的配平结果交叉验证 |
| `table_column_mismatch` | `Extra alignment tab has been changed to \cr` | `&` 多于列定义 | 数 `tabular` 列定义与行内 `&` |
| `citation_undefined` | `Citation \`k' undefined` / `There were undefined references` | bib 缺条目或未跑 bibtex | 与 `references.bib` 对账；确认轮次 |
| `font_missing` | `Font ... not loadable` / `! Font \... not found` | 中文字体未装 | 只报缺哪个字体；不要静默换引擎 |

`by_kind` 之外的记 `other`，并保留原文，避免"分类吞掉信息"。

## 三、级联判定

一条报错之后紧邻的同类报错，若**同一文件同一行附近**且由第一条导致，标 `cascaded_of: <首条序号>`。
判定口径：首条修复后重编，若该条消失即确认级联。**不允许把级联条数计入"要修 N 处"。**

## 四、轮次与 bibtex

- 有 `\cite` 且 bib 未被 `.bbl` 覆盖时，编译轮次至少 `pdflatex → bibtex → pdflatex → pdflatex`。
- `arxiv` 类投稿包常自带 `.bbl`，此时**不要跑 bibtex**（会覆盖作者已生成的 `.bbl`）。
- 每轮都记进 `compile.json.passes`，`compile_plan.json` 里给出可复现命令。

## 五、无引擎环境

`toolchain_available = false` 时：`compile.status = "not_attempted"`，`diagnosis` 只含静态核验结果，
并在 `uncertainty` 里写明"未真编译，日志类错误不可得"。**不得据静态结果声称编译通过。**
