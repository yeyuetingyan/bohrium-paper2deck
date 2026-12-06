# 异常处理与失败处置

原则：**能降级就降级，不能降级就明确报错并给出退出码**。不静默吞错，不用空文件冒充结果。

## 1. 材料层（`polish_prep.py`，退出码 `2`）

`prep.json` 会写 `status=failed` + `reason` + `hint`，并把原因一路带进最终 `result.json` 的 `uncertainty`。

| `reason` | 触发条件 | 处置 |
|---|---|---|
| `no_material` | `manuscript_path` 指向的文件不存在，且候选名全部落空 | 检查 `case.json` 的 `manuscript_path` 与输入目录挂载；确认稿件确实随案例下发 |
| `empty_material` | 文件存在但去空白后为空 | 稿件可能只有空白/换行；确认不是"扫描版 PDF 未 OCR" |
| `unreadable_material` | 读不出文本：损坏、加密、无文字层的扫描件、编码坏 | PDF 走 PyMuPDF；加密 PDF 需先解密；扫描件需先 OCR |
| `no_segments` | 读到了文本但切不出句子（例如整篇是一行代码块） | 检查是否误把 `.tex` 源码或脚本当稿件提交 |

退出码约定：`0` 正常（`ok`/`partial`）／`1` 参数或环境错误／`2` 材料不可用或缺少改后全文。

## 2. 写作层（`polish_assemble.py` 的 high 级问题）

这些必须清零再交付（`checks/checklist.md` B 组）。

| issue kind | 含义 | 怎么修 |
|---|---|---|
| `revised_missing` | 没交改后全文 | 交 `revised.md`；只交清单不算完成（退出码 2、`status=failed`） |
| `revised_empty` | 改后全文为空 | 同上 |
| `protected_token_changed` | 某个数字/单位/引用/图表指向/公式/DOI 被改了 | 回原文逐字对照；`23.5 %`→`23.5%` 属等价，其余一律不接受 |
| `number_invented` | 改后出现原文没有的数字 | 通常是"顺手补了个数字"或把 `8,400` 拆成 `8400` 又被算成新数字 |
| `paragraph_dropped` | 段落被删 | 段落数与顺序必须守恒 |
| `hedging_strengthened` | 限定词消失且未声明 | 恢复原词；确需调整则单列一条 `hedging` 类型的修改并写明理由 |
| `boost_added` | 新增了强化词（`clearly`/`demonstrates`/`significantly`…） | 去掉；或改为 `hedging` 声明并说明依据 |
| `quantifier_strengthened` / `universal_quantifier_removed` | 全称量词被删（`always`/`all`/`never`） | 恢复；这类词承载结论外延 |
| `negation_lost` | 否定线索数下降 | 恢复 `not`/`only`/`never`，或确认没有把否定移位到改变适用范围的位置 |
| `conditional_lost` | 条件线索数下降（`unless`/`when`/`under … conditions`） | 恢复条件；移位到别的从句会改变适用条件 |
| `edit_before_not_found` | `edits` 的 `before` 在原文对应段里找不到 | 必须是逐字片段，不能是转述；注意空白差异只到 `low`（`edit_before_whitespace_variant`） |
| `edit_after_not_found` | `after` 在改后对应段里找不到 | 同上 |
| `edit_protected_changed` | 某条修改自身把数值改了 | 该条修改的 `before`/`after` 都含数字且不相等 |
| `edits_missing` | 没交修改清单 | 交清单；此时 `status=partial`、退出码 `0`（其余产物仍可用） |
| `segments_missing` | 找不到 prep 产物 `segments.json` | 先跑 `polish_prep.py` |

## 3. 写作层（medium / low：允许存在，但必须知道）

| issue kind | 级别 | 含义 | 建议 |
|---|---|---|---|
| `causal_downgraded` | medium | `caused by` 被降级成 `associated with` 一类 | 除非原文本就过度断言，否则恢复 |
| `correlation_upgraded` | medium | 相关表述被升格成因果 | 一律恢复：这是学术表述的硬边界 |
| `unexplained_change` | medium | 某段改了但没有任何 `edits` 声明 | 补声明，或撤回该段改动 |
| `paragraph_added` / `paragraph_count_changed` | medium | 段落数变了 | 合并回原段落结构 |
| `term_not_unified` | medium | 锁定术语之外仍出现登记变体 | 全篇统一成 `preferred`（缩写、复数、连字符差异按设计豁免） |
| `edit_type_unknown` | medium | 修改类型不在 10 类受控表 | 换成 `references/edit-taxonomy.md` 里的类型 |
| `edit_seg_unknown` | medium | `seg_id` 不在 `segments.json` 里 | 用 prep 输出的段号 |
| `hedging_softened_undeclared` | medium | 限定被削弱且未声明 | 声明或恢复 |
| `glossary_locked_missing` | medium | 术语表没有锁定行 | 把草表 `status` 改成 `locked` |
| `no_change_claim` | medium | 声称"无需修改"但文本有差异 | 二选一：真不改，或如实列修改 |
| `universal_quantifier_removed` | low | 全称量词被删但已在修改说明中声明 | 记录即可 |
| `edit_reason_too_short` | low | 理由 <6 字符 | 补具体理由 |
| `edit_before_whitespace_variant` / `edit_after_whitespace_variant` | low | 片段只能按忽略空白匹配 | 尽量逐字 |

## 4. 环境问题

| 现象 | 原因 | 处置 |
|---|---|---|
| `ModuleNotFoundError: fitz` | 输入是 PDF 但没装 PyMuPDF | `pip install pymupdf`；`polishkit.read_text_any()` 会返回告警而不是崩溃 |
| 输出乱码 / 读到 `\ufeff` | 输入带 BOM | 读取时按 `utf-8-sig` 处理；写文件时不要加 BOM |
| `__pycache__` 出现在提交目录 | 解释器写了字节码 | 运行前设 `PYTHONDONTWRITEBYTECODE=1`；平台预检会因 `.pyc` 判整单失败 |
| 同一稿多次运行结论漂移 | Agent 每轮改写不同 | 固定 `edits`，只重跑 assemble；`similarity` 可作漂移指标 |
| 术语表内部冲突（同一 `preferred` 两个写法） | 输入术语表本身矛盾 | `source=case` 的行优先；冲突行记进 `uncertainty`，不要私自改锁 |

## 5. 四条明确不要做的事

1. **不要为了让核验通过而改核验脚本**。脚本是账本；账本对不上说明交付有问题。
2. **不要把 high 留着交付**。评审能看到 `check.json`，留着等于自证。
3. **不要用整段重写代替逐处修改**。`unexplained_change` 与 `similarity` 会暴露，且无法回答"为什么改"。
4. **不要在无稿件时编造 `revised.md`**。材料不可用时正确行为是退出码 2 + `reason`，不是产出一份假稿件。
