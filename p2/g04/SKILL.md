---
name: figure-label-surgeon
description: 按给定文本修正科研图稿里的文字标签，并产出中/英/中英双语版本，且**除目标标签外一个像素都不动**。做法是确定性局部重绘 —— 先定位标签像素包围盒，再用周边像素把旧文字擦干净（常量填充 / 行列延续 / 小范围扩散，逐行修复穿过文字背后的网格线），然后用给定字体渲染新文字（字号自动向下搜索、自动换行、自动居中、双语两行间距）、最后在输出图 PNG 上实测核对并证明"改动只落在目标框内"。当任务要求「修正图上的错字/漏符号/单位写法」「把短标签换成长标签」「做中英双语版图稿」「按对照表替换图上术语」「删除某个注释文字」并且必须保持原有图形、坐标轴、图例、指示关系不变时使用。
---

# figure-label-surgeon

## 四条硬规矩（先读）

1. **不用生图模型改文字**。扩散模型对「只改这几个字、别的一律不动」不可控，而评分维度里
   明确有「不该改的图形和关系是否保持原样」。本包全部走**确定性局部重绘**：擦除只写进
   目标 bbox，渲染只写进允许框，擦除用的背景来自**紧邻的周边像素**，不来自任何模型想象。
2. **不许自己翻译**。中英对照、正确文字、语言版本都由 `/input` 给定，照抄。
   也不许为了塞得下就删科学限定语或省略单位指数。
3. **答案要能在输出图上量出来**。`labels_check.json` 的 bbox / 字号 / 行数 / 是否溢出
   全部由脚本在 `output/figure.png` 上**实测**，不是把输入抄一遍。
4. **不确定就说不知道**。读不到的输入、装不了的字体、匹配不上的标签框，一律记进
   `result.json.uncertainty` 并降级，不假装成功。

## 何时触发 / 不该用

**该用**：按给定文本修正图上标签；短标签换长标签；中/英/中英双语版面；按对照表替换术语；
删除某个注释；且要求保留原图形与指示关系。

**不该用**：要求重新绘制整张图；要求从数据重新作图；要求自己翻译术语；要求改颜色/改数据/
改坐标轴范围；输入是 PDF 或扫描件（本包只认位图，且不做 OCR）。

## 输入（运行时）

| 路径 | 作用 | 缺了怎么办 |
|---|---|---|
| `/input/case.json` | `case_id`、`output_contract`（必产字段） | 没有就按题面回落到 `figure.png` + `labels_check.json` |
| `/input/task.md` | 目标标签、改前改后文字、中英对照、语言版本、位置说明 | **核心输入**，读不到就必须在回执里说明 |
| `/input/original.png` | 原图 | 缺了只能停在「未改动」，并如实记账 |
| `/input/capability_scope.json` | 允许/禁止的操作、语言版本 | 逐字记进 `work/inputs.json`，按其约束行事 |
| `/input/font_rules.json` | 指定字体族、最小字号、行距 | 逐字记录；缺了就挑可用的文字字体并降级说明 |
| `/input/terms.json`（可选） | 术语中英对照表 | 有就必须用，没有不自己造 |

`font_rules.json` / `capability_scope.json` **是运行时才有的**，字段形状随案例变化：脚本用
通用扫描（键名含 `font` / `family` / `min_size` / `forbid` / `allow` / `language` …）抽取，
并把整份原文放进 `work/inputs.json` 备查。**不要把任何字体名或语言写死进代码。**

## Workflow（照做，一步一条命令）

工作目录约定：中间产物放 `/app/work`，结果放 `/app/output`，脚本在 `/skills/weekly-skill/scripts`。

```bash
SK=/skills/weekly-skill
python $SK/scripts/inspect_inputs.py --input /input --work /app/work     # 1
python $SK/scripts/locate_text.py   --input /input --work /app/work     # 2
python $SK/scripts/plan_auto.py     --input /input --work /app/work     # 3
#   ← 4. 看图核对候选框，需要时改 work/plan.json（见下）
python $SK/scripts/redraw.py        --input /input --work /app/work --out /app/output   # 5
python $SK/scripts/verify.py        --input /input --work /app/work --out /app/output   # 6
python $SK/scripts/assemble.py      --input /input --work /app/work --out /app/output   # 7
```

| 步 | 做什么 | 产出 |
|---|---|---|
| 1 | 读合同与题面：抽 `case_id`、`output_contract`、语言版本、字体要求、术语对照、`(改前 → 改后)` 对照（含表格行、`→`、`改成`、`删除` 等写法） | `work/inputs.json`、`work/task_hints.json`、`work/inputs_report.md` |
| 2 | 检测文本块：边缘→连通域→成行→成块，输出每个块的 **bbox / 行数 / 文字色 / 背景色 / 字号估计 / 是否竖排**，并画一张带编号的图 | `work/candidates.json`、`work/candidates.md`、`work/candidates_annotated.png`、`work/crops/` |
| 3 | 自动配对：把题面里每条 `(改前 → 改后)` 与候选块做**字形软重叠**匹配，再按位置词（顶部/右下角/子图…）过滤，给出置信度 | `work/plan.json`（含未解出的条目与候选排名） |
| 4 | **人/模型核对**：打开 `work/candidates_annotated.png`，确认每个 label 的 `candidate_id`（或写 `bbox` / `region`）确实指对了字；核对通过后把 `plan.json` 的 `"reviewed": true`。不改也能跑，但第 6 步的 `match_confirmed_before_shipping` 会把低置信度匹配拦下 | 更新后的 `work/plan.json` |
| 5 | 重绘：拆掉旧文字 → 按需把可用框**贴边扩张**（碰到既有笔画就停）→ 字体按 `font_rules.json` 解析 → 字号自动向下搜索 → 换行/居中/双语两行 → 只把不透明像素贴上去 | `output/figure.png`、`work/redraw.json` |
| 6 | 核验：在**输出图**上实测每个标签，并证明像素不变式 | `work/verification.json`、`output/labels_check.json` |
| 7 | 组装：把 `output_contract` 的每个字段镜像到 `result.json` **根层**，逐字段确认文件真的在、非空 | `output/result.json`、`work/assemble.json` |

### `work/plan.json` 最小写法

```json
{
  "case_id": "G04-R01",
  "language": "zh",
  "reviewed": true,
  "labels": [
    {"id": "L1", "action": "replace",
     "old_text": "磁通密集 (mT)", "new_text": "磁通密度 (mT)",
     "candidate_id": 6},
    {"id": "L2", "action": "replace",
     "old_text": "Critical current density Jc",
     "new_text_zh": "临界电流密度 Jc", "new_text_en": "Critical current density Jc",
     "region": [240, 80, 900, 130], "max_lines": 2},
    {"id": "L3", "action": "remove", "old_text": "T > 300 K (excluded)",
     "bbox": [615, 468, 825, 492]}
  ]
}
```

- 定位三选一：`candidate_id`（最准）→ `bbox`（像素框，脚本会收紧到实际墨迹）→ `region`（松框，
  脚本用「按字形尺寸过滤连通域」把框收紧，会自动排除穿过该区域的坐标轴/边框）。
- `action`：`replace`（默认）/ `remove`（只擦不写）/ `keep`。
- 可选：`draw_box`（自己指定允许落笔区域）、`font_family`、`font_size`、`min_font_size`、
  `max_lines`、`text_color`、`rotation`（`90` = 竖排）、`erase_pad`。
- `"reviewed": true` 表示**有人看过带编号的图并确认了每个框**，不要随手加。

## Validation（7 条，全部由脚本执行；`rc` 说话）

`verify.py` 共 21 项检查（20 硬 1 软），每条都带 `measured` 实测值。**判读规则**：
`rc=0` 且 `status=ok` 可交；`status=partial` 可交但要读 `uncertainty`；`rc=2`（`blocked`）
**不要交**，按 `work/verification.json` 的 `failed_hard` 逐条修。

1. **非目标像素不变**（这是本题最硬的自证）
   查什么：`output/figure.png` 与 `/input/original.png` 逐像素比。
   怎么查：`python $SK/scripts/verify.py ...` → 看 `non_target_pixels_unchanged` 的
   `changed_pixels_outside_allowed`（必须为 **0**）。
   不过怎么办：说明有脚本写到框外了 —— 重跑 `redraw.py` 并检查 `work/redraw.json` 里每个
   label 的 `erase_box` / `draw_box` / `tile`。

2. **没有吃掉原有图形**（坐标轴、网格线、图例、箭头、图框）
   查什么：原本有墨迹的像素，在擦除框之外有没有被改写。
   怎么查：`graphics_not_consumed` 的 `destroyed_pixels` 必须为 **0**（`destroyed_bbox` 会
   直接指出位置）。
   不过怎么办：新标签太长，可用空间不够 —— 让它多分一行（`max_lines`）、把 `draw_box`
   指到真正的空白区，或缩小字号；**不要**靠覆盖图框来解决。

3. **文字与给定文本逐字一致（含语言版本）**
   查什么：渲染出来的每个字 vs `task.md` / `terms.json` 给的字。
   怎么查：`text_matches_input`（比较时忽略换行与 `/` 分隔符，其余必须逐字相同）、
   `language_version_respected`（en 版不许出现汉字；zh 版不许只剩拉丁文；双语必须两行且
   中文在前、行距 ≥ 0.08×字号）。
   不过怎么办：把 `plan.json` 里的文本改回**照抄**输入；不许自己翻译、不许省限定语。

4. **标签真的排得下、读得清**
   查什么：每个标签的实测墨迹框、允许框、溢出标志、最小字号。
   怎么查：`no_label_overflow`（实测框必须完全落在允许框与画布内）、`font_size_readable`
   （字号 ≥ 7px 地板）；`labels_check.json` 里逐标签有
   `size_search.tried_px` / `accepted_px` / `reason`，能看出「从 native 尺寸一路试到几号才塞下」。
   不过怎么办：给标签更多空间（更好的 bbox / 允许两行）而不是继续缩字号。

5. **字体可用且字形齐全**
   查什么：`font_rules.json` 要求的字体族、以及新文字里每个字符是否真有字形。
   怎么查：`font_glyph_coverage`（缺字会列出具体字符）；`font_family_as_requested`（软）会
   在用了替代字体时提示。`labels_check.json` 每个标签都记 `font_file` / `font_family` /
   `font_requested` / `coverage_ok`。
   不过怎么办：换上覆盖该语言的字体；替代字体**必须**在 `labels_check.json` 里如实记录，
   不许写「用了 Noto」而实际用别的。

6. **`labels_check.json` 是实测的，不是抄的**
   查什么：记录的墨迹框 vs 在 `figure.png` 上量出来的墨迹框。
   怎么查：`labels_check_measured`（每个标签都必须能在输出图上按文字色+背景色量到）
   与 `recorded_bbox_matches_measurement`（漂移超限即报警）。
   为什么可信：量框用的谓词与渲染用的 alpha 阈值同源（alpha ≥ 32/255），所以两边一致是
   **构造出来的**，不是对齐出来的；把 `figure.png` 手改一下再跑 verify，数字会跟着变。
   不过怎么办：看 `measure_method`，通常是 `text_color` 与背景太接近 —— 显式给 `text_color`。

7. **合同与降级都要诚实**
   查什么：`result.json` 是否含 `case_id` 且镜像了 `output_contract` 所有字段；
   弱匹配、未解出条目、缺失输入是否都写进了 `uncertainty`。
   怎么查：`assemble.py` 的 rc（0 = 合同满足）与 `contract_problems`；
   `match_confirmed_before_shipping`（低置信度匹配未经 `"reviewed": true` 确认就拦截）；
   `removal_actually_cleared_the_old_ink`（要求删除的标签，必须在输出图上**测到旧墨迹已消失**）。
   不过怎么办：按 `contract_problems` 补齐字段；按 `uncertainty` 逐条修或如实保留。

### 全部检查项一览（`work/verification.json` 的 `checks[].id`）

| id | 硬度 | 查什么 |
|---|---|---|
| `output_figure_present` / `original_present` | 硬 | `figure.png` 非空、`original.png` 在（没有它就没法证明像素不变） |
| `language_resolved` | 硬 | 语言版本能从案例材料读到（`plan.language` 或输入） |
| `labels_present` / `labels_located` | 硬 | 计划里有标签，且每个标签都落到了具体像素框 |
| `no_degenerate_boxes` | 软 | 计划里给的框在画布内没有任何面积（零面积、整体越界、或角点顺序反了）。这种框只跳过**该标签**，图照常产出、其余标签照常改，结果记为 `partial` 并把原因写进 `uncertainty` —— 不判 `blocked`（宁可有瑕疵的产物，也不交白卷） |
| `match_confirmed_before_shipping` | 硬 | 低置信度/歧义的自动匹配必须被看过并确认（`plan.reviewed = true`） |
| `match_confidence_high` | 软 | 最低匹配置信度 ≥ 0.45 |
| `erase_box_looks_like_a_label` | 硬 | 擦除框的形状像一段文字，而不是一条框线/一个实心块 |
| `text_matches_input` | 硬 | 渲染文字与给定文字逐字一致（忽略换行与 `/`） |
| `font_glyph_coverage` / `font_size_readable` / `font_family_as_requested` | 硬/硬/软 | 字形齐全、字号 ≥ 7px、字体族是否如要求 |
| `canvas_size_preserved` | 硬 | 输出画布尺寸未变 |
| `non_target_pixels_unchanged` | 硬 | 逐像素差异只出现在目标框内（**框外必须是 0**） |
| `graphics_not_consumed` | 硬 | 擦除框之外没有任何原有墨迹被改写 |
| `labels_check_measured` | 硬 | 每个标签都能在 `figure.png` 上按颜色+背景量到 |
| `removal_actually_cleared_the_old_ink` | 硬 | `action=remove` 的标签，旧墨迹在输出图上确已消失 |
| `no_label_overflow` | 硬 | 实测墨迹框落在允许框与画布内 |
| `no_overlap_with_graphics` | 软 | 新标签是否压到图形（逐标签也在 `labels_check.warnings` 里） |
| `recorded_bbox_matches_measurement` | 软 | 记录的墨迹框与实测框一致（多量几个像素不算错，少量才算） |
| `language_version_respected` | 硬 | en 版无汉字、zh 版非纯拉丁、双语两行且中文在前、行距足够 |
| `rendered_text_equals_plan` | 硬 | `labels_check` 的逐行文字 == 渲染时写入的文字 |

`plan.json` 里的 `"reviewed": true` 是**人工确认标记**：只有看过
`work/candidates_annotated.png` 并认可每个框之后才设置它；`redraw.py` 读取
`reviewed` 之外的字段，`verify.py` 用它决定是否放行弱匹配。

## Failure modes

| 症状 | 动作 |
|---|---|
| `verify.py` 报 `non_target_pixels_unchanged` | 有写入越界。重跑 `redraw.py`，查 `work/redraw.json` 的 `erase_box`/`draw_box`/`tile` |
| 报 `graphics_not_consumed` | 新文字压到了图框/网格线。加行数、改 `draw_box`、或缩小字号；`destroyed_bbox` 给出确切位置 |
| 报 `match_confirmed_before_shipping` | 自动匹配置信度不足。打开 `work/candidates_annotated.png` 核对每个框，改 `candidate_id`/`bbox` 后把 `plan.json` 的 `"reviewed"` 设为 `true`，重跑 5–7 |
| 报 `removal_actually_cleared_the_old_ink` | `action=remove` 的框没指对（常见：指到了旁边的坐标标签）。改用 `region` 或 `bbox` 精确指到目标注释 |
| 报 `text_matches_input` | 渲染文字与题面给的文字不一致（漏字/自译/改单位）。照抄输入 |
| 报 `language_version_respected` | 语言版本弄错。检查 `plan.language` 与每条的 `new_text_zh`/`new_text_en`；**不要**因为题面是中文就把要求英文的图稿改成中文 |
| 报 `font_glyph_coverage` | 环境缺该字形的字体。换覆盖该语言的字体（替代会在 `labels_check.json` 里记名） |
| 报 `no_label_overflow` | 允许框太小。放宽 `draw_box`、允许换行、或缩小字号（不得低于 7px 地板） |
| `plan_auto.py` 打印 `unresolved` | 该条没配上候选框。看它给出的 `best` 排名 + 带编号的图，手写 `candidate_id`/`bbox` 进 `plan.json` |
| `locate_text.py` rc=3 | `/input/original.png` 缺失或读不出。停在这里并如实记账，不要伪造图 |
| `redraw.py` rc=4 | `work/plan.json` 不存在。先跑 1–3 步 |
| 图上出现豆腐块（方框字） | 字体缺字形但 `coverage_ok` 为真说明检查被绕过 —— 用 fontTools 复算一遍字形覆盖，换字体 |
| 双语两行挤在一起 | 行距由 `--gap-ratio`（默认 0.18×字号）控制；两行总高不够就让它缩字号或加 `draw_box` 高度 |
| 新文字明显比原标签**细/发虚**（像描边） | 选中了可变字体，而它的默认实例是最细的 master（`NotoSansSC-VF.ttf` 默认 `Weight=100`）。`textkit.load_font()` 已把权重钉到 Regular；若你绕开它直接 `ImageFont.truetype`，这一条会复现 |
| 大号标签（约 30px）**根本不出现在候选列表里** | 它合并成一个「宽、且只有两个字形高」的连通域，被 `oversized` 过滤器当成了横线。检测用列内竖向着墨段数（`_has_glyph_gaps`）区分文字与横线；`locate_text.py` 的 `info.filtered.oversized` 计数异常升高就是这个症状 |
| 擦除框把**穿过标签的数据曲线**一起吞了 | 标签墨迹与曲线墨迹被并进同一个框（`graphics_not_consumed` 不一定报，因为曲线在框内算"允许改动"）。合并阶段现在按墨色（`_same_ink`）拒绝异色吸收；若框仍然过大，改用 `bbox` 手写紧框 |
| 链路报 `ValueError: negative dimensions are not allowed` 且没有任何产物 | 某个框由两个框的角点拼成、顺序相反（目标在参照的左上）。`imagekit.union_box`/`norm_box`/`safe_box`/`_ring_pixels` 已做归一与空框拒绝；自己写脚本拼框时必须走这几个函数 |

## 边界（明确不做的事）

- **不做翻译**：中英对照由输入给定；`terms.json` 有的照抄，没有的不编。
- **不做 OCR**：只处理位图原图；不给 PDF/扫描件做文字识别。
- **不重画图形**：不解散数据点、不重画坐标轴、不换配色。只动目标标签的像素。
- **不改语言版本**：题面用什么语言提问与输出语言无关，输出语言以 `task.md` /
  `capability_scope.json` 为准。
- **不自己定科学内容**：数值、单位、符号一律来自输入；不"顺手"补一个输入里没有的量纲。

## 自检

```bash
python $SK/tests/selftest.py                       # 167 条断言，rc=0 即全过
python $SK/tests/selftest.py --json /tmp/g04.json  # 报告写包外（包内只放纯文本）
python $SK/tests/check_skill_md.py                 # SKILL.md 承诺的检查项/命令确实存在于代码里
python $SK/tests/mutation_check.py                 # 变异测试：把代码改回旧行为，新断言必须变红
```

覆盖：A 几何/换行/字号搜索/测量原语（19 条，含 union_box/norm_box/safe_box/反转框环带）·
B 六个自备案例端到端（36 条，含中文错字且网格线穿过文字、长中英双语、英文符号、小方框夹缝、
整条删除、大号标签压在注释条上且曲线穿过）· C 负向注入（21 条：框外一个杂点、拿坐标轴当目标框、
未复核的弱匹配、删掉单位指数、双语缺一半、英文案例塞中文、缺字形、手改输出图看 labels_check
会不会跟着变、四种退化框 C10–C13 各「出产物 + 记 degradation + 软失败」）· D 降级（12 条：
无原图/无 case.json/图读不出/无字体规则/未声明的可选输入不算 missing）· E 合同（11 条：含自定义
字段与 blocked 时拒绝声称成功）· F 包体卫生（13 条）；另有 55 条断言包住每一步命令的退出码
（rc=0/2/3/4 的语义）。
**负向注入的期望是"指名的那条检查失败"**，不是"随便报点错"。

`mutation_check.py` 是给这批断言做的**变异测试**：对 12 处改动各准备一个回退补丁，把代码改回
旧行为后同一条判定必须从 PASS 变 FAIL，且失败细节要对得上当初那个症状。其中 M8 系（负宽高
触发）刻意分开成三条 —— 修 bug 的两道防线（调用点走 `union_box`、被调用方自己 `norm_box`）
**互为冗余**，只回退一道不会崩，所以一条盯"负框数必须为 0"、一条做单元级反框注入、一条把两道
都回退以精确复现原始的 `ValueError: negative dimensions are not allowed`。

## 依赖与预算

- 依赖：Python 3 + numpy + Pillow（**不需要** scipy / opencv / OCR / 网络）。fontTools 可选，
  有则字形覆盖检查更精确，没有则退化为渲染比对。
- 七步里六步是纯脚本；模型只做「读题面 → 核对候选框 → 必要时改 plan」。64 次模型请求
  的预算里，正常一个案例用 2–4 次。
- 资源上限：纯文本包，≤50 个文件、单文件 ≤500 KB、总计 ≤2 MB、无软链接、无二进制；
  运行产物（figure.png 等）不算文本资源。
