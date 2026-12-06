# paper-polish 方法说明

这份文档回答三件事：**为什么润色要拆成两段确定性脚本夹一段模型改写**、**它相对已有做法改进了什么**、**它做不到什么**。

## 1. 任务真正的难点不是"写得更好"

把一段学术句子写通顺，基础 Agent 已经做得很稳；润色任务的真实风险在另一侧 —— **在改好的同时把不该动的东西动了**：

- `23.5%` 被顺手写成 `24.5%`，或 `23.5 %` 与 `23.5%` 的间距被"规范化"；
- `Fig. 2` 改成 `Figure 2`，`[12]` 的编号被重排；
- `may` 改成 `will`、删掉 `approximately`、把 `suggests` 升格成 `proves` —— 句子更漂亮，结论被加强了；
- 术语全篇三写法并存（`perovskite solar cells` / `perovskite solar cell` / `PSC`），读起来像三个人写的。

这些错误**没有一条会被"读起来更通顺"发现**，而它们恰好是审稿人退稿、编辑要求重投的直接原因。所以本 Skill 的价值主张是：

> 把润色从"一次整段重写"变成**可核验的逐处修改**——每一处都带原文片段、改文片段、类型和理由，并用确定性核验证明不可变成分、限定强度、否定与条件、因果与相关、术语写法一个字都没被动过。

## 2. 三段式：确定性 → 模型 → 确定性

```
polish_prep.py  →  Agent 改写  →  polish_assemble.py
（不调用模型）      （唯一判断步骤）   （不调用模型）
```

**第 1 步：确定性切分与线索标注（`scripts/polish_prep.py`）**

- 稿件切成 `p<四位段号>b<句号>` 的句子单元，段号在整条流水线里稳定不变（`edits.jsonl` 的 `seg_id` 必须是这里的编号，否则 `edit_seg_unknown`）。
- 每个句子标出四类线索：**限定词**（may/might/suggests/approximately…）、**绝对化**（always/never/all/only…）、**否定与条件**（not/unless/when/under…conditions）、**因果与相关**（caused by / associated with / correlated with）。
- 每个句子摘出**不可变成分**：数字、单位、引用编号、交叉引用（`Fig./Table/Eq./Section`）、公式、URL、DOI。
- 输出 `segments.md` 作为"改写工作台"：原文 + 必须原样保留清单 + 当前强度计数 + 候选问题点。

把"哪些能改、哪些不能改"在模型动手之前**用脚本写死**，是这套流程与"直接叫模型润色一遍"的根本差别：

- 模型只需要在"允许改"的范围内判断，减少它顺手改掉数字的机会；
- 核验阶段有一份**独立于模型输出的期望值**（prep 阶段从原文直接算出），改后文本拿它对齐即可，不需要模型自证。

**第 2 步：Agent 改写（唯一需要模型的步骤）**

按 `segments.md` 逐段改写，产出 `revised.md`（完整文本，段落数与顺序必须一致）、`edits.jsonl`（逐处修改：`seg_id`/`type`/`before`/`after`/`reason`）、`glossary.tsv`（锁定术语表）。

改写协议按**最小编辑**排序：能改一个词就不改一句，能改一句就不重写一段。这一条不是为了省 token，而是为了让"改动"可枚举 —— 一段整段重写无法对应到具体修改条目，`unexplained_change` 会逐条点出来。

**第 3 步：确定性核验与导出（`scripts/polish_assemble.py`）**

不看模型怎么说，只看文本对不对得上，把结果写成 8 份产物（`revised/edits/diff/glossary/consistency/check/review/result`）。核验分五组：

| 组 | 判据 | 典型 issue kind |
|---|---|---|
| 不可变成分 | 原文的每个数字/单位/引用/图表指向/公式/DOI 在改后文本里逐字存在 | `protected_token_changed`、`number_invented`、`protected_missing` |
| 限定强度 | 消失的限定词必须在该段的 `hedging` 声明里出现过 | `hedging_strengthened`、`boost_added`、`quantifier_strengthened` |
| 否定与条件 | 否定/条件线索数量不得下降 | `negation_lost`、`conditional_lost` |
| 因果与相关 | `caused by` 不得降级成 `associated with`，相关不得升格成因果 | `causal_downgraded`、`correlation_upgraded` |
| 修改说明质量 | `before` 在原文对应段逐字可查、`after` 在改后段逐字可查、`type` 在受控表内、`reason` ≥6 字符 | `edit_before_not_found`、`edit_after_not_found`、`edit_type_unknown`、`edit_reason_too_short` |

## 3. 三个机制上的具体改进

**（a）强度判定以"消失的线索词"为单位，而不是比句子相似度。**
早期实现拿改前改后的线索计数相减，结果 `results shows → results show`（纯主谓一致修正）被误判成"限定强度削弱"，因为 `shows` 的词干被当成了新的量词形态。现在每个线索词按**词干集合**比对改后全文（`indicates` 同时接受 `indicat/indicate/indicated` 等候选），多词短语按去标点子串比对；只有"原文有、改后确实找不到"的线索才算消失，且必须由该段的 `hedging` 条目录入声明才算"已声明"。

**（b）术语扫描在稿件级做，不在句子级做。**
逐句查术语会制造大量假阳性：一个缩写只在全篇首次出现时有意义，句内看不到定义就报"缩写未定义"是错的。现在 prep 先在整篇里统计候选形态与频次生成 `glossary_draft.tsv`（`source=case` 的行来自任务给定术语表，`status=prescribed`，优先级最高），assemble 再拿锁定表**在整篇上回扫**，按形态差异报漂移。缩写（`PEAI`/`PSC`/`XRD`）、复数差异（`cells`/`cell`）、连字符差异（`spin coating`/`spin-coating`）按设计豁免 —— 它们属于"允许的独立形态"，不算漂移。

**（c）修改说明与改动本身互相钉死。**
`edits` 的 `before`/`after` 必须是原文与改文里逐字存在的片段（不是转述）。这一条同时约束了两端：模型不能只写理由不改文，也不能改了文却说不清改了什么。`paragraphs_declared` 与 `paragraphs_changed` 的差值会报 `unexplained_change`，所以"我全篇润了一遍"这种说法在账本上留不下痕迹，只有逐条修改能。

## 4. 与已有方案的边界

| 做法 | 它能解决 | 它在这里不够用的地方 |
|---|---|---|
| 通用大模型直接"润色一遍" | 句子通顺、语法明显错误 | 无法枚举改动，改了什么、为什么改说不清；限定强度与数值没有任何守恒保证 |
| 拼写/语法检查器（LanguageTool 类） | 局部语法、拼写 | 不懂学术语域与术语一致性；不做强度与引用守恒；不产出修改说明 |
| 期刊模板 + 投稿系统校验 | 格式合规 | 只管格式，不管语义；不进正文句子 |
| 人工润色 / 编辑服务 | 质量上限最高 | 慢、贵、不可复现；对照实验（`docs/BASELINE_PROTOCOL.md`）里作为上界参照 |
| **本 Skill** | 可核验的逐处修改 + 五组守恒账本 | **不判断"这句该不该改"的学术价值**：论证是否成立、数据是否支持结论、要不要补实验，全部不在范围内 |

## 5. 已知局限（写清楚，不藏）

1. **自动核验只覆盖可机械比对的部分**。语法是否真的改对、语域是否贴合目标期刊、改写后是否仍是作者本意，需要人工评审。Skill 不假装能判这些。
2. **中英混排的边界情况**：CJK 与拉丁词之间没有词边界，正则 `\b` 会失效，脚本改用前后视断言；但极端混排（公式里嵌中文、行内代码块夹术语）仍可能漏检。
3. **表格与 LaTeX 环境**只做保守处理：表格单元格内的句子不逐句改写（避免破坏列结构），`.tex` 稿件只处理正文段落与 `\section` 标题。
4. **术语表是权威输入，不是自动推断的结论**。`glossary_draft.tsv` 的 `status=suggested` 行是候选，Agent 锁定前应结合领域惯例判断；锁错了，核验会忠实地按错的锁去报错。
5. **不处理图片**：图中的文字、坐标轴标签不在核验范围内。

## 6. 复现与自查

```bash
# 现场自检（真跑，不是读文件）
python tests/selftest.py --json tests/selftest-report.json
# 期望：{"summary": {"checks": 19, "passed": 19, "failed": 0}}
```

自检覆盖：合成样例基线（`status=ok`、`protected_preserved_rate=1.0`、`unexplained_changes=0`、`term_unified_rate=1.0`）+ 六类故障变异仍被检出（改数字、删限定词、删否定、伪造 `before`、非法修改类型、术语漂移）+ 四条降级路径退出码。对照实验口径见 `docs/BASELINE_PROTOCOL.md`。
