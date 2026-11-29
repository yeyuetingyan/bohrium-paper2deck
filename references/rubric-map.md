# 评分点对照表（本题 rubric → 本 Skill 的落点）

按题面公开的五维评分表逐条对应到实现与可核验文件。目的是让复核者不必通读代码，直接按行找到证据。

## 实际效果（40 分）

| 评分点 | 分值 | 实现 | 在哪看 |
|---|---|---|---|
| 任务完成度 | 15 | 三段式流水线把"论文 → 可放映幻灯"变成固定动作：确定性抽取 → 骨架 → 模型改写 → 四个独立校验 | `SKILL.md` 流程、`docs/WORKFLOW.md` |
| 结果正确性 | 15 | 数字/单位/方法名/图号一律取自 `paper.json`；`verify_evidence.py` 重开 PDF 断言引文真在该页 | `scripts/verify_evidence.py`、`evidence_check.json` |
| 结果完整性 | 5 | 六类要素覆盖：主线（页序）/页结构（`plan.slides`）/图表引用（`evidence`）/讲稿（`notes`）/模板约束（`--template`）/导出渲染（`render.json`） | `plan.json`、`check.json`、`render.json` |
| 结果可核验性 | 5 | 页级证据映射 + 页脚来源行 + `evidence.json` 三处一致；源文件与导出件同时交付 | `templates/evidence-map-template.md`、`result.json.artifacts` |

## 使用增益（25 分）

| 评分点 | 分值 | 实现 | 在哪看 |
|---|---|---|---|
| 质量增益 | 15 | 同等输入与模板下，`slides_with_evidence` 与 `evidence_verified` 更高、overflow 更少 | `docs/BASELINE_PROTOCOL.md` 第 3–4 节 |
| 效率增益 | 5 | `plan_assist.py` 把"该讲什么"从零思考变成改写；实测三篇真实论文均 1 轮通过校验 | `METHOD.md` 3.1、`SKILL.md` 已验证论文表 |
| 增益可验证性 | 5 | 协议固定同输入/同模板同版本/同判据三约束 + 明确判定口径 + 判负也记录 | `docs/BASELINE_PROTOCOL.md` 全文 |

## 创新增益（15 分）

| 评分点 | 分值 | 实现 | 在哪看 |
|---|---|---|---|
| 新增能力 | 5 | 页级证据链：每条要点/图页都挂"页码 + 类型 + 标签 + 逐字引文"，且可被重开 PDF 的脚本验证 | `METHOD.md` 3.2 |
| 方法改进 | 5 | 骨架先行：候选要点先经页文本回查再产出，模型只做改写；把"整段重写"改成"局部改写" | `METHOD.md` 3.1、`scripts/plan_assist.py` |
| 创新证据 | 5 | 相对四类已有方案（通用 PPT 工具/段落粘贴/手工排版/精读结论产出）的边界表 + 三篇真实论文的实测记录 | `METHOD.md` 第 4 节、`SKILL.md` 已验证论文表 |

## 可靠体验（10 分）

| 评分点 | 分值 | 实现 | 在哪看 |
|---|---|---|---|
| 调用与易用性 | 3 | 一条命令链跑完；`SKILL.md` 给输入字段表、九步流程、最小示例 | `SKILL.md`、`docs/WORKFLOW.md` |
| 运行稳定性 | 4 | 抽取与校验全确定性；`scripts/selftest.py` 每次现场跑 validate→build→check→verify | `tests/selftest-report.json` |
| 异常处理 | 3 | 材料层 5 类、转换层 7 类、交付层 9 类，各有识别信号与处置 | `docs/ERROR_HANDLING.md` |

## 生态贡献（10 分）

| 评分点 | 分值 | 实现 | 在哪看 |
|---|---|---|---|
| 文档完整性 | 3 | 用法、方法、异常、对照协议四份文档分工明确；README 给总览 | `README.md`、`METHOD.md`、`docs/*` |
| 资源可复用性 | 4 | 简报/大纲/证据映射/讲稿四份模板可直接套用；两份 JSON Schema 可接静态校验；`references/` 给字段与规则 | `templates/*`、`schema/*`、`references/*` |
| 分享推广价值 | 3 | 三层异常表与对照协议可迁移到其他"文档 → 演示"任务；三篇真实论文的适用范围记录 | `docs/ERROR_HANDLING.md`、`SKILL.md` |

## GitHub（+5）

`GITHUB_URL.txt` 第一行是本题作品在仓库中的位置，评审无需登录即可打开。
