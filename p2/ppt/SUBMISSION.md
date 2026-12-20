# 模板适配：让"按模板出稿"变成可核对的血缘与修改记录

## 好任务

### 解决什么真实问题

学术 PPT 的"模板适配"不是把文字贴进幻灯片：给一份**指定模板**、一份**起始稿件**和一份**工单**，
要交出的是可编辑的 PPTX——母版/版式的继承关系来自起始稿件或模板本身，页数与版式必须守住，
占位符不能填错槽，页内内容要能指回原稿，导出预览与修改记录要能被别人重跑核对。

这条链路最容易失败的地方不是"生成不出 pptx"，而是**声称做了、实际没做**：

- 版式名对得上，但母版/主题/形状早就被换成内置默认模板，血缘是假的；
- 计划里写了一个模板里不存在的版式或占位符 `idx`，构建到一半静默跳过；
- 正文占位符自带项目符号，脚本又手工加一个 `•`，渲染成 `• •`；
- 起始稿件比计划长，尾部残留未改内容却只报计划页数；
- 环境里没有渲染器，却假装导出了 PDF 预览；
- 工单里写着"可执行"，但一条都没真正落地，报告却标 `ok`。

本作品把上述每条变成**机器可判、可失败、可如实降级**的检查，并让最终 `result.json` 的每个合同字段
与真实产物一一对应。

### 适用对象与场景

- 课题组/会议的学术汇报：有单位或会议模板，需要在给定起始稿件上按模板出稿；
- 平台/企业批量处理同结构"模板 + 起始稿件 + 工单"的幻灯片适配任务；
- 任何需要事后复核"模板是否真被套用、每页改了什么"的交付场景。

### 典型输入与期望产出

| 输入 | 产出 |
|---|---|
| `/input/case.json`（`case_id`、`output_contract`、`slide_count` 固定页数、模板/起始稿件/工单路径、受众与时长）、模板 PPTX、起始稿件、可选 `slide-workorder.json`、论文 PDF / 素材 | 可编辑 `presentation.pptx`；`content_map.json`（页级版式/占位符映射 + 逐页 before/after `change_log`）；`check.json` / `inherit.json` / `render.json` / `render_check.json` / `numbers_check.json` / `evidence_check.json`；`result.json`（根层按 `output_contract` 对齐合同字段 + `claims`/`evidence_map`/`artifacts`/`uncertainty`/`change_log`/`workorder`）；有渲染器时 `preview/` |

### 明确不处理的情况

- 不交付预制答案或固定案例输出；示例文件明标合成/示意；
- 不伪造缺失的软件状态：无渲染器就报 `no_renderer`，模板无法区分就报 `insufficient_evidence`；
- 不判断论文结论的科学正确性，只保证转写忠实、可回溯；
- 扫描件需先 OCR，本 Skill 不内置 OCR（无文本层时报告并停止，不凭领域标签补造正文）；
- 不提交任何对照分数或未实测的评测分。

## 好作品

### 入口与分工

```
SKILL.md                    入口：六步流程（①解剖模板→②读工单→③计划校验→④就地编辑/新建→⑤整册体检→⑥导出/继承/引文/组装）
scripts/
  template_autopsy.py       模板解剖 → template_map.json（母版/版式/占位符/主题）
  workorder_run.py          --case 自动发现工单并从 case 读 slide_count；逐条判定终态
  validate_plan.py          页计划硬门：版式名与占位符 idx 真在模板里 + --case 精确 slide_count
  build_deck.py             就地编辑优先；真执行 executable 工单并回填 before/after；产出 content_map.change_log
  check_deck.py             溢出/字号下限/占位符填充/等比/按版式分组的一致性
  scan_placeholders.py      残留占位符正则扫描（lorem/TODO/TBD/xxx/[insert]/<placeholder>/待替换…）
  layout_budget.py          构建前 layout budget（逐页逐块 fill_ratio → layout_budget.json）
  pptx_minimal.py           缺 python-pptx/Pillow 时的 stdlib-only 最小降级（独立 16:9 PPTX）
  check_render.py           重开导出 PDF：页宽高比/字体内嵌/文字包围盒/图片裁切（PyMuPDF 软降级）
  check_inheritance.py      模板血缘：主题语义哈希 + 母版形状几何/填充/线色（模板 ⊆ 产物）
  render_preview.py         LibreOffice 优先、WPS 回退；缺渲染器如实 no_renderer
  make_result.py            case 合同字段对齐；工单未落地条目进 exceptions/workorder；数字与导出复核进 compliance_checks
  audit_numbers.py          页面数字对源材料逐条溯源（无源材料记 not_checked）
  _deps.py                  可选依赖软导入与降级登记
  extract_paper.py / plan_assist.py / verify_evidence.py   论文抽取、计划骨架、引文逐字核验（从 PDF 起手时）
  selftest.py               离线一键自检：现场造模板/起始稿件/工单/case，跑完整 9 个阶段
schema/                     artifact.schema.json（result.json 契约）/ plan.schema.json（slot_plan.json 契约）
references/                 plan-schema / outline-patterns / evidence-rules / scoring-map
examples/                   示意 plan 与 paper（示例数据，非正式案例结果）
```

### 关键设计

1. **模板先解剖，选择只认地图**：`template_map.json` 记录真实版式名、占位符 `idx`/类型/位置；
   `validate_plan.py` 在构建前拦住"模板里不存在的版式或占位符"，不靠模型猜。
2. **就地编辑优先**：有起始稿件就在它上面改，保留原有母版/版式继承链；推倒重建只作退路并写进 `exceptions`。
   自检 `in_place_invariants` 硬断言"页数与版式名编辑前后逐一相等"。
3. **血缘判据经历四轮负向注入**：只比版式名/几何/形状名/主题字节哈希都被实测推翻；
   现判据为主题语义哈希（`clrScheme` 12 色 + `fontScheme`）+ 母版形状几何/填充/线色（不含形状名，模板 ⊆ 产物），
   无法区分时只报 `insufficient_evidence`，不声称套用。
4. **工单真执行 + 落账**：`workorder_run.py --case` 自动发现工单并按 case `slide_count` 判越界；
   `build_deck.py` 在保存前执行并把状态回填 `done` + before/after；`make_result.py` **只在显式
   `--workorder-report` 时**读取报告，把每条 `state != done` 写进 `result.json.exceptions`
   （`workorder:<id>`）与 `result.json.workorder`；`refused_by_policy` / `unreadable` 只记
   `unknown` + info，不 hard、不改 status。
5. **修改记录落盘**：`build_deck.py --map-out` 写出的 `content_map.json` 带逐页 `change_log`（占位符 before/after、
   要点/备注/插图、`bullets_stripped`）；`make_result.py --content-map` 将其并入 `result.json.change_log`。
6. **合同字段按实际 case 对齐**：`make_result.py --case` 读取 `case.json.output_contract` 的字段清单，
   缺字段显式 null 并记 `missing/hollow`，`status` 自动降为 `partial`；不拿同一坨数据冒充多个字段；
   `exceptions: []` 是合法的"没有问题"值，不再用 `{"item":"none"}` 撑非空。
7. **固定页数核对（少页自动补，多页硬错）**：`validate_plan.py --case` 对 case 的
   `slide_count` 做多页硬错、少页 warning；`build_deck.py --case` 在构建时自动补 section
   页并写回 plan（`auto_padded_slides`）；`plan_assist.py --case` 读 `slide_count` 作目标页数；
   `max_slides` 只作上限。
8. **导出与数字各有证人**：`check_render.py` 重开导出 PDF 核页宽高比/字体内嵌/文字出界/图片裁切；
   `audit_numbers.py` 逐条核页面数字能否在源材料中找到同一个数；两者结果进 `result.json.compliance_checks`
   与 `exceptions`；缺库/缺源材料时记 `unknown` / soft 的“未核”，不产生 compliance check failed、
   不降 status；实际核出问题仍是 hard fail。
9. **诚实降级**：起始稿件/模板打不开、无渲染器、PyMuPDF 缺失、工单读不懂都走明确退路并写入 `warnings`/`exceptions`，
   与 `status` 联动，不静默成功。
10. **残留占位符单独一刀**：`placeholder_filled` 只查内容占位符有没有字（空 `FOOTER`/`DATE`/`SLIDE_NUMBER` 豁免并记入 `per_slide[].placeholders_exempt`，空 TITLE/BODY 仍 fail），查不出 "TODO: 待补充"；
    `check_deck.py` 增 `no_residual_placeholders`（hard fail，rc=1），独立 `scan_placeholders.py`
    扫最终 deck + result（JSON 只扫交付内容字段，不扫引文/旧值/说明）；自检同时证脏样本红、干净绿。
11. **构建前 layout budget**：`build_deck.py --budget-out` / `layout_budget.py` 在构建前按真实字体度量
    估每页每块 `needed_in / available_in`，落 `layout_budget.json`；压力页 `status=warn` + `slides_at_risk`，
    只告警不阻断（`--strict` 可选 rc=1）。
12. **契约可机读 + 缺库可降级**：`schema/artifact.schema.json` 与 `schema/plan.schema.json`（JSON Schema 2020-12），
    `result.json.artifact_schema.path` 指回前者；缺 `python-pptx`/`Pillow` 时 `build_deck.py` 不崩在 import 行上，
    转 `pptx_minimal.py` 生成独立 16:9 可编辑 PPTX，如实记 `mode=pptx_minimal` / `inheritance_verified=false` /
    `notes_embedded=false` / `degraded`（不声称套了模板）。
13. **整册页脚工单真落地（R4）**：`set_footer` 先写页面 FOOTER 位；页面没有时从 layout/master 克隆 FOOTER 占位符到该页并写 10pt，同时写实际使用的 layout/master 已有 FOOTER 文本；连 layout/master 也没有时按页新建可编辑页脚文本框；仅无页面/无法创建时 `not_applicable`。`after.targets`/`strategies` 记录每条落点，不再让无页面 FOOTER 位的起始稿件卡在 `not_applicable`。

## 好效果

### 实际跑通的验证（本机隔离副本，未联网）

| 验证 | 结果 |
|---|---|
| `python scripts/selftest.py --json ...` | **rc=0，status=pass，9/9 阶段通过**（template_autopsy / build_starting_deck / workorder_run / validate_plan / build_deck(in_place_edit) / check_deck / check_inheritance / in_place_invariants / r2_contract_checks）；第 9 阶段 **15 项子检查全过**：预算预检 pass / 压力页 warn / 占位符扫描干净绿、脏样本红（deck 与 result 均红）/ check_deck 脏 deck 红 / schema 有效且 result 指向 / **make_result 无显式工单不读 plan 目录残留** / **工单 refused 与未运行 numbers/render 记 unknown+soft、不 hard** / **check.json 缺 no_residual_placeholders 键记 unknown+soft、不 hard（P5）** / **少页 validate warning + build 自动补页** / 缺库时 pptx_minimal 降级产物 4 页可打开且扫描干净 / **R4 `noncontent_placeholders_exempt_not_content`（空 FOOTER/DATE/SLIDE_NUMBER 豁免、空 BODY 仍 fail）** / **R4 `set_footer_done_on_starting_deck_without_slide_footer`（W03 `not_applicable`→`done`，页面/layout/master 均写页脚）**；起始稿件、工单与 `case.json` 现场现造 |
| 本轮审核整改探针（2026-12-19，T1 同一夹具） | 补正后的复现命令（含 `--render`/`--evidence-check`）：`ppt-base` status=ok、`ppt-r1` partial（唯一 hard 为 workorder_items_resolved，另有 numbers/render 未核）；当前 R2 用 R2 `check.json`：不给 `--workorder-report` → status=ok、exceptions=[]；显式给报告（含 W04 refused）→ status=ok、hard=[]、exceptions=[workorder:W03/W04/W05]、`workorder_items_resolved` 为 unknown+info；短 1 页 plan：`validate_plan --case` rc=0 warning `auto_pad_slides=1`，`build_deck --case --plan-out` 补到 4 页、check_deck pass；**P5 复核：旧 R1 `check.json`（缺 `no_residual_placeholders` 键）→ status=ok、hard=[]、`no_residual_placeholders` 为 unknown/soft** |
| 最小示例三条命令（`examples/example_plan.json` + `examples/example_paper.json`） | `validate_plan` rc=0 pass；`build_deck` rc=0（4 页）；`verify_evidence --paper` rc=0（3/3） |
| 第十一轮独立盲审（`_verify-ppt` 工作区） | verdict=`pass_with_issues`，**无未决 P0/P1**；随后按 3 条轻微意见修了 `build_deck.py`，本轮复跑自检仍 8/8 |
| 包体预检 | 30 个文件 / 546,408 B（约 534 KiB）/ 单文件最大 78,694 B 全部 UTF-8 文本（无二进制、无 `__pycache__`、无软链接、无本机绝对路径），文件数/单文件/总大小均低于平台上限 |
| GitHub 镜像 | `GITHUB_URL.txt` 指向公开仓库 `p2/ppt` 深链；提交前把本包同步到仓库副本（本轮只改本地包，未触碰 repo-sync） |

### 仍会失败 / 已知限制（诚实栏）

- **真实组织方固定输入**（真实模板、真实起始稿件、真实工单）不在本机，自检用现场合成的模板/起始稿件/工单代替；
- **渲染分支**：LibreOffice 路径未在容器环境实测；Windows + WPS COM 的 11 页 0 溢出为历史记录，本轮未复跑；
- **扫描件 PDF**：需先 OCR，本 Skill 不内置；无文本层会报告并停止；
- **多栏排版/公式图片化**：章节切分可能偏粗，需人工核对 `paper.json`；
- **非标准模板**：占位符语义不标准时回退内置版式并记 warning；
- 不判断论文结论的科学正确性；三篇 arXiv 论文上的整链记录是历史验证（论文不随包提供），本轮未重新实跑。
