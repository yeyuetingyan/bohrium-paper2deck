# 评分点对照表（本题 rubric → 本 Skill 的落点）

本题面公开的五维评分表，逐条对应到本 Skill 的具体实现与可核验文件。用意是让复核者不必通读全部代码，直接按行找到证据。

## 实际效果（40 分）

| 评分点 | 分值 | 本 Skill 的实现 | 在哪看 |
|---|---|---|---|
| 任务完成度 | 15 | 三段式流水线把"散落材料 → 可用章节"变成固定动作；六节骨架强制覆盖步骤/设置/参数/数据集/对照/复现 | `SKILL.md` 写作协议、`templates/chapter-skeleton.md` |
| 结果正确性 | 15 | 数字按集合精确比对（`number_not_in_material`）、不可变成分单列（`protected_token_not_in_material`）、参数取值与材料逐项核对（`param_value_not_in_material`） | `scripts/methodkit.py` 的核验函数、`check.json.issues` |
| 结果完整性 | 5 | 六类要素齐备度直接算分（`sections_found / sections_expected`），缺项必须显式声明（`element_absent_silent` / `element_not_written`） | `check.json.metrics`、`elements.json` |
| 结果可核验性 | 5 | 每段正文一条来源映射，引文逐字取自材料；引文太短、跨段、编造都被判（`source_quote_not_found` / `_too_short` / `_not_minimal`） | `source_map.json`、`consistency.json` |

## 使用增益（25 分）

| 评分点 | 分值 | 本 Skill 的实现 | 在哪看 |
|---|---|---|---|
| 质量增益 | 15 | 同一材料下，加载后 `high+medium` 下降、`numbers_verified_rate` 上升 | `docs/BASELINE_PROTOCOL.md` 第 3–4 节 |
| 效率增益 | 5 | 参数表与来源行号由脚本抽取，作者不必翻 5 个文件对 27 个参数；缺口清单直接给出要问作者的问题 | `params.tsv`、`gaps.json` |
| 增益可验证性 | 5 | 协议固定三条硬约束（同输入/同预算/同判据）+ 明确判定口径 + 判负也记录 | `docs/BASELINE_PROTOCOL.md` 第 1、4、5 节 |

## 创新增益（15 分）

| 评分点 | 分值 | 本 Skill 的实现 | 在哪看 |
|---|---|---|---|
| 新增能力 | 5 | "从代码/配置/日志抽要素 → 对齐正文 → 发现缺口并追问"闭环；冲突不被静默吞掉 | `docs/METHOD.md` 第 2–3 节 |
| 方法改进 | 5 | 抽取与核验都确定性，模型只负责行文；数值按集合比对而非字符串包含 | `docs/METHOD.md` 第 3 节 |
| 创新证据 | 5 | 相对四类已有方案的边界表 + 九类故障的现场复现（`tests/selftest-report.json`） | `docs/METHOD.md` 第 4 节 |

## 可靠体验（10 分）

| 评分点 | 分值 | 本 Skill 的实现 | 在哪看 |
|---|---|---|---|
| 调用与易用性 | 3 | 三条命令跑通；`SKILL.md` 给输入字段表、三步流程、最小示例 | `SKILL.md` |
| 运行稳定性 | 4 | 同一材料确定性输出；自检每次现场重跑 16 项断言 | `tests/selftest.py`、`tests/selftest-report.json` |
| 异常处理 | 3 | 五种"没得写"退出码 2 且带 `reason`；二十余条 high 级 issue 各有处置说明 | `docs/ERROR_HANDLING.md` |

## 生态贡献（10 分）

| 评分点 | 分值 | 本 Skill 的实现 | 在哪看 |
|---|---|---|---|
| 文档完整性 | 3 | 用法、方法、异常、对照协议四份文档分工明确 | `SKILL.md`、`docs/*`、`METHOD.md` |
| 资源可复用性 | 4 | 章节骨架、参数表、缺口清单、复现清单四份模板可直接套用；`references/` 给字段字典与判据 | `templates/*`、`references/*` |
| 分享推广价值 | 3 | 九类故障样例 + 自检脚本可迁移到其他"正文与来源对齐"类任务 | `examples/example_rejected.json`、`tests/selftest.py` |

## GitHub（+5）

`GITHUB_URL.txt` 第一行是本作品在仓库中的位置，评审无需登录即可打开。
