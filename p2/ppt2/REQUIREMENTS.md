# REQUIREMENTS — 依赖、版本与运行条件

## Python

| 项 | 值 |
|---|---|
| 解释器 | Python ≥ 3.9（本包实测 **3.14.6**，`D:\Python\python.exe`） |
| 第三方库 | `python-pptx` **1.0.2**、`PyMuPDF`（`import pymupdf`）**2.1 / MuPDF 1.28.6**、`Pillow` **12.3.0** |
| 安装 | `pip install python-pptx pymupdf pillow` |
| 无网络 | 全部脚本离线可跑；不调用任何在线服务、不读任何凭据 |

**必须设** `PYTHONDONTWRITEBYTECODE=1`（或在只读挂载下运行）：
包目录里出现 `__pycache__` 会让平台预检整单失败（提交包只收文本文件）。

```bash
set PYTHONDONTWRITEBYTECODE=1        # Windows cmd
$env:PYTHONDONTWRITEBYTECODE='1'     # PowerShell
export PYTHONDONTWRITEBYTECODE=1     # bash
```

## 渲染器（可选，但"导出核验"需要）

| 优先级 | 渲染器 | 说明 |
|---|---|---|
| 1 | LibreOffice / `soffice`（PATH 或常见安装路径） | `--convert-to pdf` |
| 2 | Windows + WPS（COM `Kwpp.Application`，`SaveAs(path, 32)` = PDF） | 本包实测走这条（WPS 14.0） |
| 3 | PowerPoint（COM）| `render_preview.py` 未内置，需按第 2 条自行替换 ProgID |

**两个都拿不到时**：`render_preview.py` 返回 `no_renderer`（rc=3），`check_render.py` 返回
`not_rendered`（rc=3），`result.json` 的 `render_consistency` 记 soft fail 并在 `exceptions` 写明
"导出件一致性未在本机核对"。**不会伪造预览。**

`check_render.py` 需要 PyMuPDF 才能读 PDF（字体表/包围盒/图片框）；缺 PyMuPDF 时它无法工作，
必须如实报 `not_rendered` / `not_available`，不许跳过。

## 缺库时的降级口径（容器里必看）

平台把案例跑在容器里，**容器里有什么库我们不知道**。因此所有可选依赖都走 `scripts/_deps.py`
的软导入，**没有任何模块在顶层裸 import 可选库**：

| 缺什么 | 谁受影响 | 行为 |
|---|---|---|
| `python-pptx` | `build_deck` / `check_deck` / `template_autopsy` / `check_inheritance` | `status=not_available`、rc=3、`degraded` 点名；不产出空结果 |
| `PyMuPDF` | `extract_paper` / `check_render` | 同上；`render_preview` 仍出 PDF，但不出逐页 PNG（`previews_unavailable`） |
| `Pillow` | `build_deck`（图片尺寸 / 图注裁边） | 尺寸改读文件头（纯 stdlib）；裁边跳过并登记降级 |
| WPS / LibreOffice | `render_preview` | `no_renderer` + rc=3；`result.json` 记 `not_rendered`（**不是通过**） |

约定：缺库的脚本输出必带 `degraded:[{library, reason, impact}]`；
`make_result.py` 汇总进 `result.json.degraded` / `uncertainty` / `exceptions`；
**有 PDF 却读不了**时 `render_pdf_reverified` 判 hard 失败（导出件没被验证过）。

## 模板与起始稿件

- 模板：`.pptx` / `.potx`，需要能被 `python-pptx` 打开；`template_autopsy.py` 才能给出
  版式名与占位符 idx（没有模板就走内置版式，并在 `exceptions` 写明）。
- 起始稿件：可选。给了就**就地编辑**（不删页/不加页/不换 layout）；给了但没有
  `template_map.json` 时，`check_deck.py` 的 `every_slide_layout_exists_in_template` 只能是
  `unknown` —— **那是"未核"，不是"通过"**。

## 输入材料

- `case.json`：`case_id` / `output_contract`（合同字段清单，`make_result.py --case` 读取）/
  **固定页数 `slide_count`**（`validate_plan.py --case` 要求计划页数精确相等，`plan_assist.py`
  读作页数预算并写进 `deck.slide_count`）/ 受众 `audience` / 时长 `minutes`（兼容
  `duration_min` / `duration` / `time_limit` / 中文 `时长`；写进 `deck.audience` / `deck.minutes`，
  两个事实都在时才自动拼封面副标题，缺任一留空不编造）。
- `/input/material.json`：若已含 `page_text` / `sections` / `figures`（至少要有可引用的页文本或
  章节正文），可直接当 `paper.json` 用，跳过 PDF 抽取；`plan_assist.py` 会自动归一化
  `page_text` list/dict/`{page,text}`、`sections` list/dict（`heading/content` 等别名）、
  `figures/tables` list/dict（`image/path/file` 等别名，相对图片按文件目录解析）；
  缺 `sections` 时按页文本合成章节并记 `sections_from_pages=true`，缺的字段按实际缺什么记什么，不编。
- 工单（可选）：`/input/artifacts/slide-workorder.json`；`workorder_run.py --case /input/case.json
  --out work/workorder_report.json` 会按 case 所在目录自动发现工单与 `slide_count`（也可显式
  `--workorder` / `--slide-count`）。**该报告要传给 `build_deck.py --workorder-report` 与
  `make_result.py --workorder-report`**（make_result 不给也会就地自动查找），
  否则工单里未执行/被拒的条目不会出现在 `result.json` 里 —— 对外报告会看起来"工单全做了"。
  `封面副标题写明受众与时长` 会从 case 的 `audience/minutes` 派生为 `set_subtitle_from_case`
  （有显式值仍走普通 `set_subtitle`）。

- PDF 需要有**文字层**（`get_text` 能取到字）。扫描件请先 OCR；未 OCR 时数字与引文一律
  `numeric_not_found` / `quote_not_found`，报告里会写明这是 OCR 问题。
- 纯文本材料：用换页符 `\f` 分页，可直接给 `audit_numbers.py --source`。

## 路径约定与两个已知环境坑

1. **含中文的绝对路径直接作为命令行参数可能乱码**（PowerShell 传参编码问题）。
   稳妥做法：先 `cd` 到工作目录，再用**相对路径**调脚本。
2. **不要用 `--json` 之外的缩写参数**：所有脚本已设 `allow_abbrev=False`。
   （起因：`--workorder` 曾被 argparse 当成 `--workorder-report` 的前缀，静默吃进了一个错误的文件。）

## 平台运行时（题面 runtime contract）

| 路径 | 用途 |
|---|---|
| `/input/case.json` `/input/task.md` | 案例输入与任务说明（`case.json` 的 `output_contract` 与 `slide_count` 是合同/固定页数依据） |
| `/input/material.json` | 素材清单；含 `page_text`/`sections`/`figures` 时可直接当 `paper.json` |
| `/input/artifacts/slide-workorder.json` | 幻灯片工单（可选；`workorder_run.py --case` 自动发现） |
| `/input/target-template.pptx` | 目标模板（正式案例提供） |
| `/input/editing/starting-deck.pptx` | 起始稿件（正式案例需要编辑/适配时提供） |
| `/app/work` | 中间产物 |
| `/app/output` | 交付产物（含 `result.json`） |

预算参考：**64 次模型请求 / 900 秒 / 单次 16384 token**。
建议先落一版能打开的整册，再增量改进。

## 资源上限（提交包）

≤50 个 UTF-8 文本文件、单文件 ≤500KB、总计 ≤2MB、无软链接、**无二进制/图片**。
自检与演示所需的模板/稿件/材料/图全部**在临时目录现造**（`tests/fixtures.py`），
包里不含任何 `.pptx/.pdf/.png`。文件数与体积**以实测为准**（见 `SUBMISSION.md`）。

## 版本与来源

| 组件 | 版本/来源 |
|---|---|
| 本包 | v2.3（2026-12-20），自 `p2/ppt` 的模板适配链演化，新增数字审计 / 叙事链校验 / 导出物反读 / 内容反读 / 可选依赖降级；round-1 补齐：合同字段按 `case.json` 对齐、`content_map.change_log` 并入 `result.json`、固定页数精确核对、工单步骤进 Workflow；R2 补占位符扫描 / 输入自动发现 / 最小示例；R3 补 case 受众时长→计划/封面副标题、material.json 形态归一化、role/mainline 自动派生、工单派生副标题、页级来源写备注/空页脚、result.version_record + version_record.json |
| `python-pptx` | 官方 PyPI 1.0.2 |
| `PyMuPDF` | 官方 PyPI 2.1（`import pymupdf`；`fitz` 是已弃用别名） |
| 模板 | 运行时由组织方提供；自检用 `python-pptx` 内置模板改一个主题色现造 |
