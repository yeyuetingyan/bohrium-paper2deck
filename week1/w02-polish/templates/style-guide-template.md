# 风格指南模板（style 五档的落地址）

`case.json` 的 `style` 决定语域判据。下面五档是可直接套用的检查项；`audience` 与 `target_language` 作为修饰词叠加。

## journal-article（期刊论文正文）

- 语态：方法用过去时被动或"we + 过去时"，结论用现在时；同一段不得时态混跳。
- 人称：除"we"外不用第一/第二人称；禁用"you"。
- 强度：结论必须带限定（`suggests`/`consistent with`/`to our knowledge`），禁止 `proves`/`clearly demonstrates` 一类强断言（除非原文已有且不改）。
- 句长：单句 ≤45 词；超过时优先切分而非删信息。
- 数字：单位与数值间统一风格（`23.5%` 或 `23.5 %`，全篇一致即可，但不得来回改）。
- 缩写：首次出现给全称 + 括号缩写，其后只用缩写。

## thesis（学位论文章节）

- 允许比期刊更多的方法细节与过渡句；允许"本章/This chapter"指代。
- 与期刊稿相同的强度约束；但对"未来工作"段允许 `may`/`could` 保留。
- 标题层级词（`2.1`/`Chapter 3`）不得改写，属交叉引用。

## grant-proposal（基金申请书）

- 强调可行性与风险控制，允许"preliminary data suggest"这类措辞。
- 禁用宣传化词汇（`revolutionary`/`world-leading`）与绝对化承诺（`will guarantee`）。
- 段落首句应是主张句，不是背景句。

## reviewer-response（审稿回复）

- 必须逐条对应审稿意见（`Comment 1` / `Response 1`），编号不许重排。
- 语气：承认——澄清——证据三段式；禁止"the reviewer is wrong"式表述。
- 引用审稿人原话时逐字保留（属引用，不进改写范围）。

## abstract（摘要）

- 单段、无引用编号、无图表指向（有就说明原文不该是摘要体）。
- 时态：背景现在时、方法过去时、结论现在时。
- 词数守恒：改写后不得超出原文 ±10%（摘要字数受限）。

## 与核验的接口

- 语域判断**不做机械核验**（`consistency.json` 只逐段记录 `kind`/`section`/`similarity`），因为"语域是否贴合"需要人判：这部分留给 `docs/BASELINE_PROTOCOL.md` 的人工条目表（4 问盲评）。
- 能被机械发现的部分已经实现：绝对化词（`register` 类 issue）、缩写首次出现（prep 的 `notes`）、术语漂移、单位间距。

## 用法

1. 从上面五档里选 `case.json.style` 对应的一档，把 bullet 当逐段检查表。
2. 需要新档位时**不要改脚本**，在 `consistency.json` 的段落 `section` 字段里标注实际文体，并在 `review.md` 里写明"该文体按最接近的档位处理"。
3. 档位判据与题面冲突时，**以 `case.json` 的 `style` 为准**，冲突记进 `uncertainty`。
