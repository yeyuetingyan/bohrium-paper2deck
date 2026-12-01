# 规则：去重判据、编号重排、一致性检查、引用插入

本文是 `script/citekit.py` 与 `scripts/run_cite.py` 里每条判据的文字版，便于人工复核与再实现。

## 1. 去重（三档判据，命中即合并）

按顺序判定，命中第一档即停：

| 档 | 判据 | 记录的依据文本 |
|---|---|---|
| 1 | **DOI 相同**（先归一：去 `https://doi.org/`、小写） | `same DOI 10.xxxx/...` |
| 2 | **题名相似度 ≥ 0.90 且同年**（相似度用 `difflib.SequenceMatcher`，题名先归一空白与标点） | `title similarity 0.93` |
| 3 | 首作者 + 年 + 题名首词一致 | `first author + year + title head` |

合并时的动作：**保留字段更全的那条**，把被并条目里缺失的字段补进保留条目；被并条目记入
`citation_map.json.merged[].merged` 与 `old_indices`，依据记在 `basis`。

三条硬规则（反例由此排除）：

1. **同名作者的不同文献不合并**——只有第 3 档且题名首词一致才允许；
2. **中英文题名不靠翻译合并**——必须靠 DOI、或题名相似度、或首作者+年+题名首词；
3. **预印本与正式版若是不同 DOI**，只有在题名相似度达标且同年时才合并，并在 `basis` 里写明
   是题名判据（不是 DOI 判据），供人工复核。

## 2. 编号重排（数字制）

1. 按正文**首次出现顺序**给（去重后的）文献编号：`[3,1]` → `[1,2]`；
2. 同一处连续编号压缩为区间：`[1,2,3]` → `[1-3]`；
3. **只改标记，不改句子**（自检 A5 项：去掉标记后正文与原文逐字一致）；
4. 表里没有的编号（悬空引用）**原样保留**并报 `dangling_citation`（`error`），不猜补条目；
5. 旧号 → 新号映射、`key` → 序号、合并记录写入 `citation_map.json`。

## 3. 一致性检查（`check.json.issues` 全表）

| kind | level | 触发条件 | 处置 |
|---|---|---|---|
| `dangling_citation` | error | 正文引了文献表里没有的编号 | 保留原标记，`check.json.dangling` 列出，`result.json.uncertainty` 说明 |
| `uncited_entry` | warn | 文献表里有条目从没被引用 | 不删；文献表另起一段保留并标 `cited: false` |
| `duplicate_doi` | error | 去重后仍有两个条目同 DOI | 说明合并判据可能未覆盖该形态，需人工裁决 |
| `doi_syntax` | warn | DOI 形态不合法 | 保留原值，提示人工核对 |
| `missing_fields` | warn | 必需字段缺失（文章/图书/会议录：author/title/year） | 字段留空，`detail` 给出条号与缺哪些 |
| `insert_anchor_not_found` | error | 插入计划的 `anchor` 在稿件里找不到或**不唯一** | 不猜位置，`status=fail`，`citation_map.insertions` 为空 |

`check.json.status`：出现任一 `error` → `fail`；只有 `warn` → `warn`；无 issue → `pass`。
`result.json` 的 `run_status` 取 `ok`（无 error、无悬空）/`partial`（有悬空或 error）/
`failed`（没有可解析的文献库）。

## 4. 引用插入（`--insert`，可选）

"哪句该引哪篇"是学术判断，工具只做机械动作。计划格式：

```json
{"items": [{"anchor": "长序列建模仍受限于二次复杂度", "key": "vaswani2017attention"}]}
```

落点规则：

1. 在 `anchor` 之后**第一个句末标点之前**插入（`……仍受限[9]。`）；
2. 该位置若已有标记，则**合并**为 `[6,9]`（升序、不重复）；LaTeX 合并为 `\cite{a,key}`；
3. `anchor` 找不到或出现多次 → 记 `insert_anchor_not_found`（error），**绝不猜位置**；
4. 插入发生在重排之前，因此新插入的引用同样参与编号重排；
5. 每次插入在 `citation_map.json.insertions` 里记 `before`/`after`（各 60 字），
   便于逐处回溯。

## 5. 交付核验（`verification.json` 的 9 项）

| 检查项 | 通过条件 |
|---|---|
| `required_fields_present` | 合同的判断类字段都拿到作答 |
| `contract_coverage` | 合同每个字段都有内容交付（不是文件名、不是 null） |
| `manuscript_delivered` | `manuscript` 字段带正文内容，且内容不等于文件名 |
| `references_match_entries` | 交付的文献表条数 == 去重后条目数（含未被引用条目） |
| `markers_traceable` | 正文每个 `[n]` 都能落到文献表，或是已披露的悬空编号 |
| `numbers_continuous` | 新编号为 1..N 连续、无缺口、无重复 |
| `dedupe_basis_recorded` | 每条合并都带 `basis` 与被并条目 |
| `dangling_disclosed` | 悬空引用同时出现在 `check.json` 与 `result.json.uncertainty` |
| `missing_declared` | 无从映射的合同字段被显式声明，而不是静默填 null |

`case_status`：硬项（前六项中的 `required_fields_present`/`contract_coverage`/
`manuscript_delivered`/`references_match_entries`/`markers_traceable`/`numbers_continuous`）
全过 → `complete`；有判断类字段缺答 → `blocked`（退出码 2）；其余不通过 → `incomplete`。
