# paper-to-deck-evidence

把一篇论文（PDF 或带页码栏的纯文本）重写成**页级可讲**的学术演示，并为每一页的每条要点
建立**可回溯的证据映射**。它的判断依据不是"排得好不好看"，而是**说的对不对、能不能指回原文**。

## 它检查什么

| 闸门 | 问的问题 | 不过会怎样 |
|---|---|---|
| `citation_exists` | 页面上写的"图 3"真的存在吗？ | **点名页码 + 编号**，并列出论文实际有的编号 |
| `quote_grounded` | 这条引用能在论文文字里逐字找到吗？ | 点名该条要点（兼容中文 PDF 折行） |
| `number_provenance` | 页面上每个数字在原文哪里？ | 点名 `slide` + 数字 + 单位 |
| `unit_integrity` | 单位被改写过吗？ | 引文侧比"紧邻单位令牌"；表格侧**按列**比表头单位 |
| `schematic_not_shown_as_data` | 这是实验数据还是示意图？ | 带数字的要点挂在示意图上即失败 |
| `notes_do_not_repeat_slide_text` | 备注是不是把页面念一遍？ | 实测重叠率 >0.45 点名 |
| `text_fits_its_box` | 长句塞进窄框了吗？ | 用真实字体度量算高度差；**禁用 auto-fit**（不许缩放藏掉） |
| `template_*` | 模板的主题/版式被覆盖了吗？ | 主题色槽 + 字体方案 + 版式名单实测 |
| `font_embedded` | 换机器打开字体还在吗？ | 在导出的 PDF 上逐个字体看有没有字体程序 |
| `contract_*` | 契约字段是不是空的？ | `missing` / `hollow` / `unmapped` 任一非空即降级 |
| `coverage_gate` | 每条要求（plan requirements / 工单 / spine / 必需角色）落到哪一页、挂哪条证据？ | 逐条给 `requirement → slide/page → evidence → pass/fail/unknown`；**硬缺口 rc=1**，soft/未核只 `warn` 不降档；缺 evidence_map 或工单报告不可读时逐条记 `unknown/not_verified`（绝不当作 pass） |

## 依赖

- Python 3.10+（本机实测 3.13）
- `python-pptx` 1.0.2（写 pptx）、`PyMuPDF` 2.1（读 PDF / 写降级 PDF）、
  `Pillow` 12.3（真实字体度量）、`lxml` 6.1（python-pptx 依赖）
- 渲染器（可选但推荐）：LibreOffice / WPS / PowerPoint 任一个。**都没有也能跑**，
  此时 PDF 由几何重放生成并标记为降级件。
- 字体：运行时自动探测（Windows 上 `simhei.ttf`、`msyh.ttc`、`simsun.ttc`；
  Linux 上 Noto CJK）。可用 `--font` 指定；指定了但不存在会**报未核**，不会静默换字体。

```bash
python -m pip install python-pptx pymupdf pillow lxml
```

## 快速开始

```bash
export PYTHONDONTWRITEBYTECODE=1        # 包目录里出现 __pycache__ 会让平台预检失败

python tests/selftest.py                # 先跑这条：102 条自检，现场造样例，全绿 rc=0
python tests/selftest.py --keep         # 保留临时目录，可逐文件核对

python scripts/paper_extract.py paper.pdf --out work/paper_model.json   # 1 读论文面
# 可选：scripts/plan_assist.py paper_model.json --case /input/case.json --out work/deck_plan.json
#                                         # 2 写 work/deck_plan.json，见 references/plan-schema.md
python scripts/run_all.py --plan work/deck_plan.json --paper paper.pdf \
    --case /input/case.json --work work --out out
```

`run_all.py` 一条命令跑完 9 步（抽取 → 计划闸门 → 证据闸门 → 覆盖闸门 → 构建 → 版面体检 →
导出 → 复跑记录 → `result.json`；有工单时多一步 `workorder_run`）。**模板可自动发现**
（`--template` → `plan.deck.template` → `case.json` → 案例目录 `template.pptx` →
`/input/target-template.pptx`）；给了起始稿件（`--starting-deck` 或 case/plan 里的
`starting_deck`）就在原稿上就地填占位符并保留页数/版式名；工单（`--workorder` 或
`artifacts/slide-workorder.json`）由 `workorder_run.py` 分类后执行可执行项。

**闸门失败不默认停**：`run_all.py` 照样构建并把违规逐条记账。只有 hard 失败或主产物缺失
（缺 PDF、降级渲染、图表没嵌上、起始稿件页数对不上、workorder 被拒）才降 `partial`；
soft 失败（超长要点、备注数字存疑、表格截行）只记进 `compliance_checks` / `exceptions`，
`status` 仍为 `ok`。要旧的“见红即停”语义加 `--stop-on-gate-failure`。

## 目录

```
SKILL.md             入口（Workflow / Validation / Failure modes）
SUBMISSION.md        好任务 / 好作品 / 好效果
references/          计划 schema、证据规则、主线判据、评分对照
scripts/             十四个脚本：9 个主链入口 + 模板/起始稿件发现（common）+
                     plan_assist / workorder_run + layout_metrics + coverage_gate
templates/           result-slides.template.json（结果模板：字段骨架 + 占位符约定）
examples/            自备中文论文样例 + 示意计划 + 示意 case.json（全部文本）
tests/selftest.py    102 条自检（正常路径 + 8 处负向注入 + 起始稿件/工单/软失败 + 覆盖闸门（含未核/缺 map） + 备注锚点/兜底 + 复跑 + 包体）
```

## 包体与文件类型

本包**只有文本文件**（`.md` / `.json` / `.py` / `.txt`），不含 `pdf/pptx/png` 等二进制——
题面写明二进制文档按提交包不合法处理，所以样例论文是 `.txt`，
模板与 PDF 由 `tests/selftest.py` **现场合成**。

## 限制（详细版见 SUBMISSION.md「仍会失败的情况」）

- 扫描件（无文本层）需先 OCR，本包不内置，且**不会凭领域标签补造正文**；
- 示意图判定依赖图注词表，判为 `unknown` 时守卫不生效（宁可不判也不误判）；
- 数值溯源是字符串级，中文数字（"二十三点四"）匹配不到；
- 无 Office 渲染器时的 PDF 是几何重放，像素版面须用真实渲染器那份核对；
- 起始稿件模式只填现有占位符/在正文下方补图表，原有装饰元素与非占位符文字不会被改写；
- workorder 只执行可判定的文字覆盖（标题/副标题/备注/页脚）与已匹配页数声明，其余归 `needs_human` 并列入 `exceptions`。

## 维护

判据改动请连同**推翻它的负向注入**一起改：每条新增检查都应在 `tests/selftest.py`
里有一条会变红的用例，并在 `references/` 里记录"被什么推翻、改成什么样"。
判据的固有边界要写进限制，而不是让闸门假装能判。
