# AcademicDeckEvidenceMapper

把论文/研究材料组织成**可编辑、证据可追溯**的学术汇报，并且**每一步都能被反读核验**。

```
材料(PDF/文本) → 主线与页计划 → 按模板成稿(pptx+讲稿) → 六道核验 → result.json + 导出件
                     ↑                                              ↓
              每页主张 / role / 证据锚点                    数字、引文、血缘、导出物
```

一句话卖点：**页面上的每个数字都能指回原文的某一页；指不回去的，报告里会点名，页面不许留。**

## 60 秒上手

```bash
python tests/selftest.py        # rc=0：正向链路全绿 + 88 条成对断言（每条都会在坏产物上失败）
python tests/e2e.py --out tmp/demo   # 从一份合成论文 PDF 走到 result.json，打印全部实测数值
python examples/minimal/run_example.py --out tmp/minimal   # 最小示例：6 页计划→成稿→体检→占位符扫描
```

不需要真实论文、不需要联网、不需要 Office：模板/起始稿件/材料/图都在临时目录里**现造**。
有 WPS（`Kwpp.Application`）或 LibreOffice 时导出 PDF 并**重开核对**；都没有就如实记
`no_renderer` / `not_rendered`，不会假装渲染过。

## 包布局

| 路径 | 内容 |
|---|---|
| `SKILL.md` | 9 步 Workflow + 7 条 Validation（查什么/怎么查/不过怎么办）+ Failure modes |
| `scripts/` | 17 个脚本（含 `_deps.py`），每个都能单跑，都有 `--json` 与退出码约定 |
| `references/` | `plan-schema.md`（字段与阈值）、`evidence-rules.md`（证据/数字/图表口径）、`scoring-map.md`（评分点→证据）、`outline-patterns.md`（骨架→role） |
| `schema/` | `plan.schema.json` / `result.schema.json`（描述性，非运行时依赖） |
| `examples/` | 示例计划 / 材料抽取 / case（**示例数据，不是任何固定案例的答案**）；`examples/minimal/` 是可一键跑的**最小输出样例**（`plan.json` → `run_example.py` → `sample_output.json`，非正式结果） |
| `tests/` | `selftest.py`（成对断言）、`mutate.py`（负向注入）、`fixtures.py`（现造案例）、`e2e.py`（端到端演示） |

### 缺库时的行为（容器里必看）

`python-pptx` / `PyMuPDF` / `Pillow` / WPS COM 都可能不在容器里。脚本**不在模块顶层裸 import**
（那样缺库会崩在 import 行，连"我做不到"都说不出来），而是走 `scripts/_deps.py`：

| 缺什么 | 谁受影响 | 实际行为 |
|---|---|---|
| `python-pptx` | `build_deck` / `check_deck` / `template_autopsy` / `check_inheritance` | `status=not_available`、rc=3、`degraded` 点名 python-pptx |
| `PyMuPDF` | `extract_paper` / `check_render` | 同上；`render_preview` 仍出 PDF，只是不出逐页 PNG（`previews_unavailable`） |
| `Pillow` | `build_deck` 读图片尺寸 / 图注裁边 | 尺寸改读文件头（纯 stdlib）；裁边跳过并留痕 |
| WPS / LibreOffice | `render_preview` | `no_renderer` + rc=3，`result.json` 记 `not_rendered`（**不是通过**） |

所有 `degraded` 会被 `make_result.py` 汇总进 `result.json` 的 `degraded` / `uncertainty` / `exceptions`；
有 PDF 却读不了（缺 PyMuPDF）时，`render_pdf_reverified` 直接判 **hard 失败**。

### 脚本一览

| 脚本 | 干什么 | 关键产出 |
|---|---|---|
| `extract_paper.py` | 从 PDF 抽逐页文本、章节、图表（裁图 + 图注 + 页码） | `paper.json` + `figures/` |
| `plan_assist.py` | 出页序骨架（证据锚点回查过；读 `case.json` 的 `slide_count`/`audience`/`minutes`，自动归一化 `material.json` 形态；按真实章节派生 role/mainline/封面副标题；缺 case 事实不编造） | `plan_draft.json` |
| `template_autopsy.py` | 解剖模板：母版/版式/占位符 idx 与几何/主题字体与色/画布 | `template_map.json` |
| `workorder_run.py` | 读工单逐条判终态（`executable`/`refused_by_policy`/`needs_human`/…） | `workorder_report.json` |
| `discover.py` | 没显式给路径时自动发现模板 / 起始稿件 / paper / 工单：显式 > case·workorder 引用 > 目录扫描；同级多候选判 `ambiguous` 不猜，缺失给 `next_action` 如实降级 | `discovery.json` |
| `validate_plan.py` | 版式名与占位符 idx 是否真在模板里 + 图表诚实性 + `--case` 固定页数精确核对 | `plan_check.json` |
| `validate_narrative.py` | 主线四要素、role 覆盖与顺序、密度、主张、讲稿与时长、图注编号 | `narrative_check.json` |
| `audit_numbers.py` | 页面上每个数字回源材料核（三级归类 + 反向核验 + 声明式例外） | `numbers_check.json` |
| `build_deck.py` | 落内容：就地编辑优先，只动文本与备注，记 before/after；页级来源写入备注/空页脚占位符；真执行工单（含从 case 派生封面副标题） | `presentation.pptx` `content_map.json`（含 `change_log`） |
| `check_deck.py` | 版面体检：页数、版式、占位符、溢出、字号下限、图片等比、批量一致性 | `check.json` |
| `verify_evidence.py` | 引文是否真在那页、图表标签与图片文件是否真实 | `evidence_check.json` |
| `check_inheritance.py` | 母版血缘（主题语义哈希 + 模板 ⊆ 产物） | `inherit.json` |
| `render_preview.py` | WPS COM / LibreOffice 导出 PDF + 逐页 PNG | `render.json` + `preview/` |
| `check_render.py` | **重开 PDF**：页数/尺寸/字体内嵌/文字包围盒/图片裁切 | `render_check.json` |
| `scan_placeholders.py` | 残留占位符扫描（纯 stdlib 读 pptx zip/XML）：lorem/TODO/TBD/xxx/`[insert]`/`<placeholder>`/待填 等，扫 deck 页文本+讲稿、计划、`result.content_map[].claim` | `placeholder_scan.json`（0 干净 / 1 有残留 / 2 输入打不开） |
| `make_result.py` | 组装 `result.json`（按 `case.json` 的 `output_contract` 对齐根层合同字段 + `--content-map` 并入 change_log + 防呆 + 自动降级 + 工单未落地条目进 exceptions + 残留占位符硬检查 `placeholder_residue` + `version_record` 版本/输入指纹与 rollback；扫描无法运行时记 unknown/soft） | `result.json` `version_record.json` |

## 为什么这些检查值得存在

`tests/selftest.py` 对每条判据都做**成对断言**：好产物必须 pass，把产物改坏一份后必须 fail，
且 fail 的原因就是注入的那个。只跑正向时，"永远返回 pass 的检查"和"有用的检查"长得一模一样。

几个"更简单的判据被推翻过"的例子（都写在脚本注释里，别退回去）：

- 血缘判据：只比版式名 → 假阳性（内置模板也有 `Title Slide`）；只比主题**字节**哈希 →
  产物过一遍 WPS 另存就被判"没套模板"（误伤）。现在用**主题语义哈希 + 模板形状被产物覆盖**。
- 溢出判据：余量 1.12 恰好吞掉行高常数误差（真溢出的页面判 pass）；字号解析不出时按 12pt 硬估
  同样会让溢出 pass。现在余量 1.02、解析不出记 `unknown`（**不算核过**）。
- 数字判据：`m.start()` 是 **norm 后**文本的下标，拿它去切原文会错位，于是"图 1"被当成测量值报 high。
- 工单判据：分类为 `executable` 却没人执行也会是 `ok` —— 现在构建阶段真执行并回填 `before`/`after`。

## 复现与实测

`tests/e2e.py` 在一次运行里跑完 17 步（rc 全 0），打印：抽出的章节/图/页数、骨架页数、
各检查 `status`、数字分类计数、产物页数与 `pages_match_plan`、血缘状态、导出 PDF 的
页数/宽高比/字体表/越界文字数/被裁图片数、`result.json` 的 status 与合规项数、
占位符扫描状态与命中数、产物体积。
本机一份完整实测数值见 `SUBMISSION.md` 的「好效果」。

## 环境与边界

见 `REQUIREMENTS.md`（依赖与版本）与 `SKILL.md` 第八节（适用/不适用）。
最短的一句：**只处理有文字层的材料；拿不到的就说拿不到，没核的就写没核。**
