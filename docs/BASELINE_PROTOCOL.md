# 对照协议：怎么证明"加载本 Skill 比不加载更好"

"质量增益 / 效率增益 / 增益可验证性"这一组合计 25 分，考的不是自述，而是**能不能给出一份别人照着做就能复现的对照**。本文就是那份协议。

## 1. 三条硬约束（缺一条，对照就不成立）

| 约束 | 具体要求 | 为什么必须 |
|---|---|---|
| **同输入** | 同一份论文 PDF（同一文件哈希）、同一份 `task.md`、同一 `case.json` | 换论文等于换了题目 |
| **同模板与同版本** | 同一模板文件、同一渲染器与字体环境、同一页数上限 | 版式差异会被误当成质量差异 |
| **同判据** | 两侧都用 `check.json` 与 `evidence_check.json` 出指标，不用人工印象打分 | 判据一变，结论可以随便造 |

预算也要对齐：两侧同样的模型请求上限与时间上限。**预算不对等时，只报"同等预算下的结果"，不要报"我们更好"。**

## 2. 两次运行

```bash
# 条件 A：不加载 Skill（基础 Agent，同一台机器、同一预算）
# 条件 B：加载本 Skill（SKILL.md 生效）
```

每个条件**重复 3 次**（模型有随机性），取中位数，同时记录极差。

## 3. 指标从哪来（全部机器产出，不接受手填）

| 指标 | 取自 | 方向 |
|---|---|---|
| `slides_with_evidence / slide_count` | `result.json` | 越高越好 |
| `evidence_verified / evidence_checked` | `evidence_check.json`（重开 PDF 断言） | 越高越好 |
| `check.json` 的 overflow 页数 | `check.json` | 越低越好 |
| `check.json` 的缺讲稿页数 | `check.json` | 越低越好 |
| `figure_pages / content_pages` | `plan.json`（`type=figure` 占比） | 反映是否真用到图表 |
| 端到端耗时 | 运行日志 | 越低越好 |
| 人工修改页数 | 交付后修订 diff 的页数 | 越低越好 |

**注意**：`evidence_verified` 只有通过"重开 PDF"才算数；`evidence.json` 自报的条数不算。

## 4. 判定口径（先写死，再看结果）

条件 B 优于条件 A，需满足其一：

- **质量**：`slides_with_evidence` 比例 ≥ A 且 `evidence_verified` 比例严格更高，同时 overflow 与缺讲稿页数不增加；
- **质量（另一路径）**：`evidence_verified` 比例不下降，且 overflow + 缺讲稿页数合计至少少 2 页；
- **效率**：质量三项均不劣于 A，且端到端耗时或人工修改页数下降 ≥ 30%。

**三条都不满足 → 记为"未观察到增益"，照实写。** 判负也要记录，隐瞒一次判负的代价远高于它带来的面子。

## 5. 记录格式（照抄到交付说明里）

```
条件 A（基础 Agent）第 1/2/3 次：slides=10 evidence=2/10 verified=1/2 overflow=3 notes_missing=4 time=214s edits=7
条件 B（本 Skill）  第 1/2/3 次：slides=10 evidence=10/10 verified=13/13 overflow=0 notes_missing=0 time=158s edits=1
判定：满足口径二（verified 不降，overflow+notes 由 7 降至 0）→ 观察到质量增益
```

## 6. 常见的不成立对照（会被一眼看穿）

| 做法 | 为什么不成立 |
|---|---|
| A 用一份"故意摆烂"的 prompt | 对照对象错，得到的是自己的上限差 |
| A 跑 1 次、B 跑 3 次取最好 | 预算与次数不对等 |
| 指标由人打分 | 可被任意解释 |
| 只报 B 的绝对分，不报 A | 没有对照 |
| 换模板、换字体后再比 | 变量不止一个 |
| 把"能打开"当质量增益 | 打开是底线，不是增益 |

## 7. 与自检的区别

`scripts/selftest.py` 验的是**本 Skill 自身不退化**（validate → build → check → verify 全绿），它回答"这套代码还能跑吗"。
本协议验的是**本 Skill 相对不加载时是否更好**，它回答"这套方法值得用吗"。

两件事都要做：自检防止回归，对照证明价值。
