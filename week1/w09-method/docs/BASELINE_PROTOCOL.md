# 对照协议：如何证明这份 Skill 真的更好

「使用增益」25 分里的 5 分问的是**增益可验证性**：能不能用同一输入、同一预算、同一判据，把加载前后的差别量出来。这份文件就是那份协议 —— 它规定了怎么跑、比什么、什么算赢。协议本身不提供分数，分数由每次对照实际跑出来后写进 `baseline/`。

## 1. 对照的三条硬约束

| 约束 | 具体要求 | 违反会怎样 |
|---|---|---|
| 同输入 | 两个条件读**同一份** `case.json` 与同一批材料文件（字节相同） | 材料不同则增益不可归因 |
| 同预算 | 同样的模型、同样的请求数上限、同样的时间上限、同样的响应 token 上限（评测环境为 64 请求 / 900 s / 16384 tokens） | 预算不同比的是算力不是方法 |
| 同判据 | 两个条件的结果都用**同一份** `method_assemble.py` 判据核验 | 自评自己的结果不算对照 |

对照的两种条件：

- **A（基线）**：Agent 直接读材料写章节，不加载本 Skill。
- **B（实验）**：Agent 加载本 Skill，走 `method_prep.py → 写作 → method_assemble.py`。

## 2. 怎么跑

```bash
# A：基线条件 —— 只给 materials 与 task.md，不给 scripts/
#    产物另存到 /app/output-baseline（结构照 SKILL.md 的六份交付物）

# B：实验条件
python scripts/method_prep.py --case /input/case.json --out /app/work
#   … Agent 按写作协议产出六份交付物 …
python scripts/method_assemble.py --case /input/case.json --work /app/work --out /app/output

# 两个条件都用同一套判据复核（这是"同判据"的具体动作）
python scripts/method_assemble.py --case /input/case.json --work /app/work-baseline \
  --methods /app/output-baseline/methods.md --params /app/output-baseline/params.tsv \
  --elements /app/output-baseline/elements.json --gaps /app/output-baseline/gaps.json \
  --repro /app/output-baseline/repro.json --source-map /app/output-baseline/source_map.json \
  --out /app/output-baseline-check
```

基线条件的产物如果连六份交付物都不齐（很常见），仍然可以判：缺哪个文件就记哪项为 0，不做补造。

## 3. 比什么（指标定义，全部由 `check.json` 给出）

| 指标 | 取值来源 | 为什么用它 |
|---|---|---|
| `numbers_verified_rate` | `check.json.metrics` | 正文数字能在材料里找到的比例 —— 直接对应"结果正确性" |
| `high` / `medium` 计数 | `check.json.issues` | 硬错误的绝对数量，比比例更能反映返工量 |
| `sections_found / sections_expected` | `check.json.metrics` | 六类要素齐备度 —— 对应"结果完整性" |
| `param_candidates_uncovered` | `check.json.issues` | 参数表漏项数 |
| `source_quote_not_found` 计数 | `check.json.issues` | 引文是否真的取自材料（编造的直接暴露） |
| 墙钟时间 | 外部 `time` 记录 | 对应"效率增益" |
| 人工修改页数 | 人工填 `baseline/edits.tsv` | 最能说明省了多少返工 |

## 4. 判定口径

一次对照算**赢**，需要同时满足：

1. `high + medium` 不高于基线，且 `numbers_verified_rate` **严格高于**基线；
2. 或：`numbers_verified_rate` 不低于基线，而 `high + medium` **至少少 2 条**。

两种都不满足即判**平**；任一指标更差且无另一项明显补偿，判**负**。判负也要写进 `baseline/`，不允许只留赢的那次。

重复性：同一对照建议跑 3 次（评测环境本身就重复 3 次），报中位数与极差。**单次结果不作结论**。

## 5. 结果怎么记

`baseline/compare.md` 一表一结论，字段固定：

| case | 条件 | high+medium | numbers_verified_rate | sections | 墙钟(s) | 判定 |
|---|---|---|---|---|---|---|
| … | A / B | … | … | …/6 | … | 赢/平/负 |

再加一段"这次差在哪"：具体哪一类 issue 少了、哪一类反而多了。**不许只写"整体更好"**。

## 6. 边界（必须写进结论里）

- 本协议衡量的是"正文与材料的一致性"，**不衡量实验设计是否合理**。
- 基线的强弱直接影响增益幅度：拿一个不读材料的基线去比，赢是必然的，因此**基线必须真的读了同一批材料**。
- 材料本身有错时，两个条件都会忠实写下错误——协议对"材料错了"无能为力，只能靠 `gaps.json` 报出来。
