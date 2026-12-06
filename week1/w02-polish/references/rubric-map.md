# 评分口径 → 本 Skill 的实现 → 可核验文件

题面把分数拆成五个维度（实际效果 40 / 使用增益 25 / 创新增益 15 / 可靠体验 10 / 生态贡献 10）**外加 GitHub 链接 5 分**。这份表把每一分对应到"哪段实现"和"评审能打开哪个文件看到证据"。

## 实际效果 40

| 评分点 | 分 | 实现 | 证据文件 |
|---|---|---|---|
| 任务完成度 | 15 | 三段式流水线末尾强制产出 8 份产物，`result.json` 回填 `output_contract` 全部键 | `result.json`、`out/` 目录清单 |
| 结果正确性 | 15 | 五组确定性核验：不可变成分、限定强度、否定与条件、因果与相关、修改说明质量 | `check.json`（`issues` 逐条带 `where`）、`consistency.json`（逐段账本） |
| 结果完整性 | 5 | `revised` + `edits` + `diff` + `glossary` + `consistency` + `check` + `review` + `result` 八件套 | `SKILL.md` 输出表、`docs/WORKFLOW.md` 第 4 节 |
| 结果可核验性 | 5 | 每处修改带 `before`/`after`/`type`/`reason`，`before`/`after` 必须逐字可查；`diff.md` 供第三方判断"该不该改" | `diff.md`、`edits.jsonl`、`check.json` 的 `edit_*` 系列 kind |

## 使用增益 25

| 评分点 | 分 | 实现 | 证据文件 |
|---|---|---|---|
| 质量增益 | 15 | 术语表驱动全篇回扫 + 强度线索词干比对 + 最小编辑原则（`similarity`/`minimal_edit_rate` 量化） | `docs/BASELINE_PROTOCOL.md` 第 3 节的机器指标；`tests/baseline-report.json` |
| 效率增益 | 5 | 减少人工返修条目与往返轮次：`check.json` 把可自动发现的问题全部前置，`review.md` 直接给"还剩哪些要人看" | `review.md`、`checklist.md` B/C 组 |
| 增益可验证性 | 5 | 预先登记的三硬约束（同原文/同术语表/同判据）+ 盲评 + 3 次取中位数 + `scripts/compare_baseline.py` 自动判定 | `docs/BASELINE_PROTOCOL.md`、`scripts/compare_baseline.py`、`templates/baseline-record-template.md` |

## 创新增益 15

| 评分点 | 分 | 实现 | 证据文件 |
|---|---|---|---|
| 新增能力 | 5 | 基础 Agent 不具备的：限定强度守恒检查（消失的线索词必须被声明）、因果/相关方向守恒、术语表驱动全篇一致性回扫、缩写首次出现规则 | `scripts/polishkit.py`（`hedge_balance`/`cues`/`_stems`）、`scripts/polish_assemble.py`（`check_strength`/`check_terms`） |
| 方法改进 | 5 | 确定性 prep → Agent 改写 → 确定性核验的三段式；"不可改清单先行"；编辑密度与相似度作为改写质量闸门 | `METHOD.md` 第 2 节 |
| 创新证据 | 5 | 与四类已有方案（直接润色 / 语法检查器 / 期刊模板 / 人工润色）的边界对照表；`docs/BASELINE_PROTOCOL.md` 的对照口径与判负也记 | `METHOD.md` 第 4 节、`docs/BASELINE_PROTOCOL.md` |

## 可靠体验 10

| 评分点 | 分 | 实现 | 证据文件 |
|---|---|---|---|
| 调用与易用性 | 3 | `SKILL.md` 写清何时触发/不触发、输入输出表、三步命令可直接复制；`--revised/--edits/--glossary` 均可省略自动查找 | `SKILL.md`、`docs/WORKFLOW.md` |
| 运行稳定性 | 4 | 纯标准库、无网络、无随机性；同一 `edits` 重跑结果确定；`tests/selftest.py` 现场真跑 19 项 | `tests/selftest.py`、`tests/selftest-report.json` |
| 异常处理 | 3 | 8 类材料/写作异常逐条给 `reason`+`hint`+退出码；4 条"明确不要做" | `docs/ERROR_HANDLING.md`、`SKILL.md` 降级表 |

## 生态贡献 10

| 评分点 | 分 | 实现 | 证据文件 |
|---|---|---|---|
| 文档完整性 | 3 | `SKILL.md` + `README.md` + `METHOD.md` + 4 份 docs + 4 份 references + 自查清单 | 根目录与 `docs/`、`references/` |
| 资源可复用性 | 4 | 4 份可直接改用的模板（修改日志/术语表/风格指南/对照记录）、2 份 JSON Schema、合成样例生成器、独立可跑的对照脚本 | `templates/`、`schema/`、`examples/`、`scripts/compare_baseline.py` |
| 分享推广价值 | 3 | 术语治理经验（缩写/复数/连字符三条豁免规则）、编辑密度经验值、真故障反例表（`checklist.md` C 组 + 自检的六类变异） | `METHOD.md` 第 5 节、`references/verification-rules.md` |

## GitHub 链接 5

- 提交目录根路径的 `GITHUB_URL.txt` 第一行写仓库链接（本包已带）。
- 仓库内保持与提交版本一致的文件树：`week1/w02-polish/submission/`。

## 一句话自评

> 跑通只是及格线：这套实现的可交付价值集中在 **B3/B5/C1–C6/ D2/D5 这几条能让第三方独立复算的守恒账本**，以及 `docs/BASELINE_PROTOCOL.md` 那套"判负也记"的对照口径。分数要落在这两处，而不是"又写了一个润色提示词"。
