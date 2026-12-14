# README

## 这是什么

一个把**论文里的多张插图**做成风格统一系列图的 Skill 包。

核心做法一句话：

> 把"风格"变成一份**机器可读的配置**（`style_spec.json`），
> 让所有图稿由**同一个确定性渲染函数**读同一份配置画出来。
> 于是"第 2 张和第 1 张保持一致"不是靠模型保持的，而是构造出来的恒等式。

配套的检查脚本从**落盘的 SVG 与 PNG** 反抽实测值做跨图比对 —— 不一致时
报的不是"不一致"三个字，而是"对象类型 device 在 `series_a` 里是 `#2a9d8f`，
在 `series_b` 里是 `#1b6ca8`"。

## 怎么跑

```bash
python scripts/series_prep.py     --input /input --out /app/work
python scripts/series_render.py   --work /app/work --out /app/output
python scripts/series_check.py    --work /app/work --out /app/output
python scripts/series_assemble.py --work /app/work --out /app/output --input /input
```

需要覆盖样式时，在 prep 之后编辑 `/app/work/style.json` 再跑后三步。
字段说明见 `references/style-spec.md`。

依赖：**Python 标准库 + Pillow**（PNG 预览用；没有则降级并如实说明）。
不需要 numpy / matplotlib / cairosvg。

## 目录结构

```
g01/
  SKILL.md                  入口：Workflow / Validation / Failure modes
  SUBMISSION.md             提交说明（好任务 / 好作品 / 好效果）
  README.md                 本文件
  GITHUB_URL.txt            GitHub 公开链接（第一行）
  scripts/                  实现
    series_kit.py           共享层：IO / 颜色 / CIELAB / 色觉障碍模拟 / 问题账本
    svg_reader.py           纯标准库 SVG 语义读取器（几何/文字/样式/transform）
    svg_writer.py           样式单 -> 确定性 SVG 渲染 + 图标库 + PNG 预览入口
    png_fallback.py         自带的最小栅格化器（PNG 预览的降级路径）
    series_ingest.py        读 /input：图稿与素材分类、样式单、素材映射、保留项
    series_style.py         样式抽取/合并/落盘/指纹
    series_plan.py          每张图要画什么（对象/素材/角色/保留要求）
    series_prep.py          第 1 步
    series_render.py        第 2 步
    series_check.py         第 3 步（跨图一致性 + 保留项 + 像素反抽）
    series_assemble.py      第 4 步（result.json + 可复用配置 + 报告）
    palette_select.py       现算一组色觉障碍安全的类别色
  references/
    style-spec.md           样式单规范（本包最重要的配置契约）
    checks.md               检查清单与阈值依据
    asset-reuse.md          素材复用与映射规范
    preserve-rules.md       保留项规范
  examples/
    make_fixture.py         现场合成测试案例（只写 .svg/.json/.csv 文本）
    demo/                   一个可直接跑的完整输入样例（01-03 形状，纯文本）
    case-01-01.md           案例形状说明
    case-01-02-03-04.md     案例形状说明
  tests/
    selftest.py             199 条断言的端到端自检
    check_skill_md.py       核对 SKILL.md 的断言与代码是否一致
```

## 四个公开案例的形状（本题）

| 案例 | 图稿 | 附带 | 本包用途 |
|---|---|---|---|
| 01-01 | 2 张 | `style.json` | 最小可用输入 |
| 01-02 | 3 张 | `style.json` | 三图系列的跨图一致性 |
| 01-03 | 2 张 | `style.json` + `assets_map.json` + 3 份素材 SVG | **素材数量核对**的主场景 |
| 01-04 | 2 张 | `style.json` + `terms.csv` | 术语表存在时不影响图形路线 |

自检里这四个形状都由 `examples/make_fixture.py` **现场合成**（题面规定
提交包不许出现图片文件，测试图必须现场生成）。

## 怎么复用到新案例

1. **换输入**：把新案例的图稿、素材、样式单、`case.json` 放进 `/input`。
2. **复用已有样式**：把上一轮产出的 `style_spec.json` 放到新案例的
   `inputs/series/style.json`（或 `case.json` 的 `style` / `style_spec` /
   `style_file` 指向的位置）。渲染器会自动读它。
3. **只加一张图**：在 `work/plan.json` 的 `figures` 里追加一项
   （字段照抄已有项：`figure_id` / `objects[{node_id,object_type,label,asset}]` /
   `panel` / `title` / `caption`），再跑 `series_render.py`。
   **不要**去改其他图的 SVG —— 那会让跨图比对变红。

新图的配色、字号、线宽、图标会与本系列完全一致，因为读的是同一份配置。

## 三条使用上的硬提醒

1. **不要手改单张图的 SVG 来"对齐风格"**。正确做法是改 `style.json` 再重画。
   手改会被 `type_colour_consistent` / `font_sizes_consistent` /
   `canvas_consistent` 等跨图比对直接抓出来。
2. **不要把测试图片放进提交包**。本题题面写明：包内出现 pdf/docx/pptx/png
   等非文本文件，整份提交按不合法处理、**本题得 0 分**。测试图由
   `examples/make_fixture.py` 现场合成。
3. **truthful reporting**：`status` 来自 `series_check.py` 的硬/软伤结论，
   不是人工声明；写不出的字段在 `result.json` 里置 `null` 并说明，不塞无关数据。

## 自检

```bash
python tests/selftest.py          # 199 条断言，rc=0 即全过
python tests/selftest.py --only C # 只跑跨图一致性负向注入（试金石）
python tests/check_skill_md.py    # SKILL.md 与代码对齐
```

包体：34 个文件、430 KB、单文件最大 52.5 KB，全部纯文本。

自检报告默认写在系统临时目录；即使用 `--json` 指到包内路径也会被改写出去。
