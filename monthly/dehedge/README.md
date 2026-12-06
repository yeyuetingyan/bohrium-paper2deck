# dehedge-discussion

清理学术讨论稿里的**冗余防御性表达**，同时保证没有把论文改坏。

一句话：**删的是"没有材料支撑的疑虑"，不是"所有谨慎"。**

## 它区分哪两件事

| | 例子 | 处理 |
|---|---|---|
| 无据疑虑 | 「结果可能受到其他未测量因素的影响，尚不清楚其作用大小」 | 删 |
| 空泛退让 | 「需要谨慎解读」「未来需要更多研究加以证实」 | 删 / 改写 |
| 先立后否 | 「该结论在所有情况下都成立，但也可能并不普适」 | 整句重写 |
| **必要限定** | 「本研究为非随机对照设计，样品来自同一批次」 | **留** |
| **阴性结果** | 「在 200 小时的连续光照测试中未观察到显著衰减」 | **留** |
| **已报告限制** | 「本研究未测量长期稳定性」 | **留** |
| **数据与比较** | 「效率由 21.4% 提升至 23.5%（n = 24）」 | **留** |

判据细节见 `references/hedging-taxonomy.md`。

## 三步

```bash
# 1) 确定性预处理：切句 + 标出可疑防御与必须保留项
python scripts/dehedge_prep.py --case /input/case.json --out /app/work

# 2) Agent 改写：写出 work/revised.md 与 work/edits.json

# 3) 确定性核验 + 交付
python scripts/dehedge_assemble.py --case /input/case.json --work /app/work --out /app/output
```

`dehedge_prep.py` 输出 `plan.json`：

```json
{
  "case_id": "…",
  "sentences": [{"id": "S01", "text": "…", "cues": ["可能存在"], "kinds": ["ungrounded_hedge"]}],
  "candidates": [{"id": "S06", "type": "ungrounded_hedge", "cues": ["尚不清楚"], "text": "…"}],
  "protected": [{"id": "S04", "kind": "design_boundary",
                 "text": "本研究为非随机对照设计…",
                 "anchors": ["对照", "非随机"]}]
}
```

`dehedge_assemble.py` 输出 `result.json`（`case_id` / `result.text` / `evidence` / `status` /
`uncertainties` / `checks`）与 `verification.json`。

## 八项核验（脚本实际执行、逐条落盘）

硬伤（→ `status=blocked`，退出码 2）：`revised_present`、`text_complete`、`no_invented_numbers`、
`protected_preserved`、`numbers_preserved`
软伤（→ `status=partial`）：`defensive_reduced`、`overclaim_addressed`、`edits_declared`

## 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
```

23 项断言，包含 6 组"故意改坏"的反例（删设计边界 / 删阴性结果 / 伪造数字 / 抹掉数值 /
一字未改 / 无改动说明）与 3 条降级路径。

## 目录

```
SKILL.md                   入口（frontmatter + 流程 + 核验表 + 失败模式）
SUBMISSION.md              题面要求的提交说明（好任务 / 好作品 / 好效果）
README.md                  本文件
scripts/dehedge_kit.py     原语：切句、线索词表、数字签名、锚点存活判定
scripts/dehedge_prep.py    预处理
scripts/dehedge_assemble.py 核验与交付
references/hedging-taxonomy.md  线索词分类与判据（扩表从这里改）
examples/case.json         合成案例（稿件 + 研究记录 + 编辑要求）
examples/example_revised.md     改写样例
examples/example_edits.json     改动说明样例
tests/selftest.py          23 项断言
tests/selftest-report.json 最近一次自检结果
```

## 边界

- 不做文献检索、不改数据、不判断论断的领域正确性
- 线索词表有限（中文 60+、英文 20+），换学科需扩表
- 数字守恒只看"值是否还在"，不判断单位换算是否合理
