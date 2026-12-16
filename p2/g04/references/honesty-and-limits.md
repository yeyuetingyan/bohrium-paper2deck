# 能力边界与诚实性

题面对能力边界写得很硬，这里把它落成"脚本里怎么保证"。

## 题面明写的四条边界

| 边界 | 脚本怎么保证 |
|---|---|
| 只在中英双语 + **给定准确文本**范围内处理 | `redraw.py` 只渲染 `plan.json` 里给的文字；`verify.py` 的 `text_matches_input` 把它与 `task.md` 挖出来的原文逐字比对（忽略换行与 `/` 分隔符），不一致即硬失败 |
| **不自行决定科学术语翻译**，对照表是输入给的 | 双语两侧只接受 `new_text_zh` / `new_text_en` 或 `new_text` 里用 `/` 分隔的并列写法；`plan_auto.py` 只能在 `terms.json` 里查到现成对照时才补另一侧，否则留空并标 `needs_review`。代码里**没有任何内置词典** |
| **不得为缩短文字删掉科学限定语** | `text_matches_input` 是逐字比较，不是相似度：删掉 `excluded`、把 `10^18` 写成 `10`、把 `cm^-3` 丢掉，都会被抓（自检 `C4_dropped_qualifier_detected`） |
| **不得因提示词是中文就把要求英文的图稿改成中文** | 语言版本只从 `task.md` / `capability_scope.json` 读；渲染后再验：`en` 版出现汉字、`zh` 版只剩拉丁、双语缺一侧 / 只有一行 / 中文不在前 / 行距不足，全部硬失败（`language_version_respected`） |

## 降级：读不到就说读不到

| 情况 | 行为 | 记账位置 |
|---|---|---|
| `/input/original.png` 缺失 | `locate_text.py` rc=3、`redraw.py` rc=4，**不出假图** | `inputs.json.problem`、`result.json.uncertainty` |
| 图片文件损坏 / 不是图 | 同上，记录异常文本 | 同上 |
| `/input/case.json` 缺失 | 按题面约定回落到 `figure.png` + `labels_check.json`，并注明来源 | `inputs.json.contract_source` |
| `/input/font_rules.json` / `capability_scope.json` 缺失 | 继续跑，字体走兜底、语言尝试从 `task.md` 读 | `inputs.missing` → `result.json.uncertainty` |
| 语言版本读不出来 | `language_resolved` 硬失败（不许瞎猜一个语言就出图） | `verification.json` |
| 某个标签配不上框 | 该标签记 `unresolved`，并在 `result.json.uncertainty` 里带原因与候选排名 | `plan.json.unresolved` |
| 匹配置信度低 / 有歧义 | `match_confirmed_before_shipping` 硬失败，直到人看过带编号的图并置 `reviewed: true` | `verification.json` |
| 字体缺字形 | `font_glyph_coverage` 硬失败 + 逐标签 `coverage_missing` | `labels_check.json` |
| 擦除区域背景不干净 | 照常处理，但记 `erase_region_not_clean_background` | `redraw.json.labels[].fill.warning` |
| 字号搜到地板仍塞不下 | 出图，但 `size_search.reason` 写明溢出方向，`overflowed: true` | `labels_check.json` |
| 核验未通过 | `result.json.status = blocked`，且 `assemble.py` rc=2 | `result.json.contract_problems` |

**一句话：宁可交一份写着"这里我没做成"的结果，也不交一份假装做成的结果。**

## 真实性要求怎么落实

- 所有"验证过"的说法都能在自检里找到对应断言（`tests/selftest.py` 的 167 条）；
  每条负向断言还有对应的**变异测试**（`tests/mutation_check.py` 的 12 处回退），
  证明它真的会红，而不是永远为真。
- `labels_check.json` 的数字是**在 `figure.png` 上量出来的**；自检里把输出图手改一下，
  数字会跟着变（`C8_labels_check_is_measured_live`）。
- 负向注入的期望是"**指名的那条检查失败**"（`rc=2` 且该 id 出现在 `failed_hard` 里），
  不是"随便报点错"。
- `SUBMISSION.md` 的"好效果"一节只写自备案例的实测数字，并明确写了
  **没有**在真实隐藏案例上验证过。
