# paper-revision-reply

把「审稿意见 + 指定版本稿件」变成可直接交编辑部的返修材料。

一句话：**答得全、改得准、证得住、对得上** —— 而且每一条都能被脚本核对。

## 三步

```bash
python scripts/revision_prep.py --input /input --out /app/work      # 拆意见、切稿件
#   Agent 写 work/revised.md 与 work/response.json
python scripts/revision_assemble.py --work /app/work --out /app/output
```

## 产物

| 文件 | 内容 |
|---|---|
| `result.json` | 结果 + 合同字段（根上镜像）+ 核验明细 |
| `response-letter.md` | 逐条回复信（含决策/语气/改动定位/证据状态） |
| `revised.md` | 修订稿（完整文本） |
| `change_log.json` | 每处改动：章节/段号、改前、改后 |
| `evidence-gaps.json` | 未到位证据（含 `not_possible` 的原因与替代说明） |
| `report.md` / `verification.json` | 人读报告 + 机器核验明细 |

## 三条底线

1. **不许冒称**：不伪造审稿人原话、不说"已补做实验"、不说"已录用"。
2. **说了必须真改**：`quote_before` 在基线里、`quote_after` 在修订稿该节里，都要逐字存在。
3. **做不到要说清**：`not_possible` + 原因 + 替代说明，别糊过去。

## 十三项核验

硬伤（`blocked` + rc2）：`response_present`、`revised_present`、`comments_covered`、`subs_covered`、
`decisions_valid`、`actions_located`、`quote_before_in_baseline`、`no_fabricated_quotes`、
`no_forbidden_claims`、`evidence_valid`、`contract_fields_present`
软伤（`partial`）：`changes_real`、`tones_valid`

## 自检与演示

```bash
python tests/selftest.py --json tests/selftest-report.json   # 25 项断言
python demos/fail_demo.py                                    # 30 秒现场抓错
```

## 目录

```
SKILL.md                     入口（frontmatter + 流程 + 十三项核验 + 失败模式）
SUBMISSION.md                好任务 / 好作品 / 好效果
scripts/revkit.py            意见拆条、稿件分节、引文比对、冒称话术表
scripts/revision_prep.py     预处理
scripts/revision_assemble.py 核验 + 生成回复信/变更记录/证据清单
references/comment-taxonomy.md   意见分类法与决策·语气对照
references/response-template.md  回复信模板
examples/                    合成案例（基线稿 / 意见 / 改后稿 / 回复）
tests/selftest.py            25 项断言
demos/fail_demo.py           30 秒演示
```

## 边界

- 不做排版、不绘图、不联网核文献真实性
- 意见"子要求"靠分隔符切分，切少不切多
- 只核验本轮改动 ↔ 修订稿；跨轮追溯需带上上一轮的 `change_log.json`
