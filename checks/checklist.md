# 交付前自查清单

按顺序勾。任何一条打不上勾就不要交 —— `check.json` 与 `verify_evidence.json` 会替你说出来，那时改的代价更高。

## A. 输入（4 项）

- [ ] `/input/case.json` 读到了，`case_id` 已记下（`result.json` 必须回填）
- [ ] `/input/task.md` 读过，与 `case.json` 冲突处以题面为准
- [ ] 论文是**实际文件**读出来的，没有依赖领域标签猜内容
- [ ] 模板、页数上限、受众、时长四项约束都拿到（缺失项已按 SKILL.md 的默认值处理并记录）

## B. 抽取（5 项）

- [ ] `paper.json` 的 `pages` 与 PDF 实际页数一致
- [ ] `sections` 覆盖摘要、方法、结果、结论（缺哪节已知其因）
- [ ] 正文里的"图 N / 表 N"都能在 `paper.json.figures/tables` 里找到
- [ ] 抽出的图片非空、裁切框没有带进大段正文
- [ ] 表格解析不可靠时改用渲染图，**没有**手工"修正"单元格

## C. 页计划（8 项）

- [ ] 页数 ≤ 页数上限
- [ ] 主线成立：问题 → 方法 → 证据 → 局限，四段都有
- [ ] 每页一句 `claim`，且标题不复述 `claim`
- [ ] 内容页 3–5 条要点，每条 ≤ 76 字，层级 ≤ 2
- [ ] 每个内容页都有 `evidence`，`page` 是整数且在范围内
- [ ] 图页 `title` 用"图号｜图注首句"，没有把同一句塞进 `subtitle`
- [ ] `notes` 不复述页面文字（写过渡/强调/补充证据）
- [ ] 数字、单位、方法名、图号全部来自 `paper.json`，没有"看起来对"的凑数

## D. 证据（5 项）

- [ ] `validate_plan.py` = pass
- [ ] `verify_evidence.py` = `evidence pass`（重开 PDF 断言，不是自报）
- [ ] 图注、表注保留原编号与单位，数值未被改写
- [ ] 示意图没有当实验数据陈述；他人结果没有写成"本文结果"
- [ ] 自己的推断（如"外推能力有限"）已标注"本页为分析，非原文结论"

## E. 版式与交付（6 项）

- [ ] `build_deck.py` 走的是模板模式（有模板时），母版配色/页脚/页号未被改动
- [ ] `check_deck.py` 的 overflow 为 0（或已按"减要点→改文案→降字号"处理且 ≥ 9pt）
- [ ] `deck.pptx` 能打开、可逐页编辑（文本框是文本框，不是整页图片）
- [ ] `deck.pdf` / `preview/*.png` 已生成；没有渲染器时 `status` 已降为 `partial`
- [ ] `result.json` 回填了 `output_contract` 全部字段并带 `case_id`
- [ ] `uncertainty` 写清了"缺什么、影响哪一页"

## F. 一致性（3 项）

- [ ] `evidence.json`、页脚来源行、`plan.slides[*].evidence` 三处完全一致
- [ ] `result.json.slide_count` 与 `deck.pptx` 实际页数一致
- [ ] 说明书（`README.md` / `SKILL.md`）里的命令与本次实际执行的命令一致

## 最后三问

1. 把 `evidence.json` 删掉，读者还能判断每页依据在哪吗？——不能是正常的，正因如此它必须与页脚一致。
2. 任意挑一页，能在 10 秒内说出"这一页的主张来自论文哪一页哪一图"吗？
3. 换台机器打开 `deck.pptx`，版面会崩吗？——会就说明字体没定死。
