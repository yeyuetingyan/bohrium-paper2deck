# figure-label-surgeon — 科研图稿「只改文字」的确定性修复

按 `/input` 给定的正确文本修正图上标签，产出中文 / 英文 / 中英双语版本，
**并且能证明除目标标签外一个像素都没动**。

- 入口：`SKILL.md`（含 `name`、`description` 的 YAML frontmatter）
- 提交说明：`SUBMISSION.md`（好任务 / 好作品 / 好效果）
- 作品链接：`GITHUB_URL.txt`

## 它解决什么

科研图里的标签可能拼错、漏了科学符号（`10^18 cm^-3` 写成 `10 cm`）、单位写法不规范；
把短标签换成长标签或做双语版时又会挤、会压图形。这类活儿的难点不在"会写字"，
而在**改完之后要能证明没动别的东西** —— 评分维度里明确有一条「不该改的图形和关系是否保持原样」。
所以本包不走生成式改写，全部走确定性局部重绘，并把这个不变式做成硬检查：

> 输出图与 `/input/original.png` 逐像素比较，落在「目标标签框 ∪ 贴图框」之外的改动必须是 **0**；
> 并且擦除框之外**原本有墨迹的像素**被改写的数量也必须是 **0**。

## 快速开始

```bash
SK=/skills/weekly-skill          # 平台把本包挂在这里
python $SK/scripts/inspect_inputs.py --input /input --work /app/work
python $SK/scripts/locate_text.py   --input /input --work /app/work
python $SK/scripts/plan_auto.py     --input /input --work /app/work
#   打开 /app/work/candidates_annotated.png 核对每个框，必要时改 work/plan.json
python $SK/scripts/redraw.py        --input /input --work /app/work --out /app/output
python $SK/scripts/verify.py        --input /input --work /app/work --out /app/output
python $SK/scripts/assemble.py      --input /input --work /app/work --out /app/output
```

结果：`/app/output/figure.png`、`/app/output/labels_check.json`、`/app/output/result.json`。

## 产物一览

| 文件 | 内容 |
|---|---|
| `figure.png` | 改好文字的图（画布尺寸、DPI 与坐标轴/图例/数据全保持原样） |
| `labels_check.json` | 逐标签：`old_text` / `new_text` / `bbox` / `font_family` / `font_file` / `font_size_px` / `line_count` / `lines` / `line_gap_px` / `language` / `measure_method` / `measured_ink_bbox` / `overflowed` / `size_search`(含搜索历史) / `old_ink_removed`。**全部在 `figure.png` 上实测** |
| `result.json` | `case_id` + `output_contract` 全部字段（镜像到根层）+ `pixel_invariance` 实测 + `uncertainty` 降级记录 |
| `work/*` | 中间产物：输入摘要、候选框、计划、重绘记录、核验明细（不进提交包） |

## 目录结构

```
SKILL.md                     入口（workflow / validation / failure modes）
SUBMISSION.md                提交说明
README.md                    本文件
GITHUB_URL.txt               作品链接
scripts/
  imagekit.py                连通域、文本块分组、背景估计、擦除填充、像素差异与测量
  textkit.py                 字体解析与字形覆盖、换行、字号搜索、块渲染
  inspect_inputs.py          读 /input、解析合同与语言/字体规则、挖掘 task.md
  locate_text.py             检测文本块 → candidates.json / 带编号预览图
  plan_auto.py               字形软重叠匹配 → plan.json（含置信度与未解出项）
  redraw.py                  擦除 → 扩张允许框 → 排版 → 贴字
  verify.py                  22 项检查 + labels_check.json（全部实测）
  assemble.py                result.json（按 output_contract 组装）
references/
  plan-schema.md             work/plan.json 字段与定位优先级
  layout-rules.md            换行、字号搜索、双语行距、居中的规则
  font-resolution.md         font_rules.json 的解析、字形覆盖、替代字体策略
  honesty-and-limits.md      能力边界、降级策略、什么情况下必须停下来说"做不到"
  scoring-map.md             四个评分维度 → 本包的具体检查
examples/
  make_examples.py           现场生成 6 个自备案例（包里不放二进制）
  README.md                  六个案例各考察什么、怎么跑
  case-bilingual/            一份静态样例输入（case.json / task.md / 字体与能力规则 / 期望）
tests/
  selftest.py                167 条断言（A 原语 / B 端到端 / C 负向注入 / D 降级 / E 合同 / F 包体）
  check_skill_md.py          SKILL.md 里承诺的检查项与命令确实存在于代码中
  mutation_check.py          变异测试：把代码改回旧行为，新断言必须变红（12 处，全中才算过）
```

## 自检

```bash
python tests/selftest.py                          # 167 条断言，rc=0 即全过
python tests/selftest.py --json /tmp/g04.json     # 报告写到包外（提交包只放纯文本）
python tests/check_skill_md.py                    # SKILL.md 与代码一致性
python tests/mutation_check.py                    # 变异测试，rc=0 即每条断言都真的会红
```

自检会在系统临时目录里现造案例并跑完整七步，**不会**在包里留下任何产物或 `__pycache__`。

## 依赖与限制

- 依赖：Python 3 + numpy + Pillow（不需要 scipy / opencv / OCR / 网络）；
  `fontTools` 可选，有则字形覆盖检查更精确。
- 每个脚本开头都设 `sys.dont_write_bytecode = True`：**包里永远不会出现 `__pycache__`**
  （平台的预检会因为多出的字节码目录整单失败）。
- 不做：OCR、整图重绘、从数据重新作图、自行翻译术语、改颜色/数据/坐标轴范围。
- 已知短板（详见 `SUBMISSION.md` 的"好效果"一节）：不做 OCR 所以匹配靠形状相似度，
  形状相近的相邻标签可能选错（有两道闸拦，但需要第 4 步的人眼核对兜底）；
  照片/渐变背景上的文字擦除会留痕（会如实标记）；旋转标签只覆盖了检测与渲染，
  没有端到端像素不变断言。
