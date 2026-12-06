# 术语表模板（glossary.tsv 的列定义与填写规范）

制表符分隔，首行是表头。`polish_prep.py` 产出草表（`work/glossary_draft.tsv`），Agent 在第 2 步把它锁定。

## 列定义

| 列 | 必填 | 说明 |
|---|---|---|
| `term` | 是 | 概念名（用于人读与排序，可不与 `preferred` 相同） |
| `preferred` | 是 | **全篇唯一允许的写法**；锁定后不得再出现其他形态（缩写/复数/连字符差异按豁免规则除外） |
| `variants` | 是 | 已登记的非首选写法，`|` 分隔；出现即报 `term_not_unified`（medium） |
| `freq` | 否 | prep 统计的原文出现次数，人工可忽略 |
| `status` | 是 | `suggested`（候选）/ `prescribed`（任务给定，最高优先级）/ `locked`（交付时必须全部为此） |
| `kind` | 否 | `acronym` / `hyphenation` / `capitalization` / `term` |
| `source` | 否 | `case`（来自 case.json 的 glossary）/ `harvested`（脚本从稿件里统计） |
| `note` | 否 | 规则说明，例如"缩写仅在全称首次出现后使用" |

## 三条豁免规则（不算漂移）

1. **全大写缩写**：`PEAI` / `PSC` / `XRD` / `PCE` 作为独立形态允许存在，由 prep 的"缩写先于全称定义"规则单独管。
2. **复数差异**：`perovskite solar cells` 与 `perovskite solar cell` 视为同一形态。
3. **连字符/空格差异**：`spin coating` 与 `spin-coating` 视为同一形态。

除以上三种，任何登记在 `variants` 里的写法出现在改后文本中都报 `term_not_unified`。

## 示例（合成样例的真实输出）

```
term	preferred	variants	freq	status	kind	source	note
phenethylammonium iodide	phenethylammonium iodide	PEAI	8	locked	acronym	harvested	首次出现位置 264
Perovskite solar cells	perovskite solar cell	PSC|perovskite solar cells	4	locked	acronym	case	首次出现给出全称与缩写，其后统一用缩写
X-ray diffraction	X-ray diffraction	XRD|x-ray diffraction	2	locked	acronym	case	大写 X，缩写统一
power conversion efficiency	power conversion efficiency	PCE	2	locked	acronym	case	缩写仅在全称首次出现后使用
spin-coating	spin-coating	spin coating	1	locked	hyphenation	case	连字符写法需全篇统一
```

## 填表四条纪律

1. **`source=case` 的行不许改 `preferred`** —— 那是任务给定的口径，改了就是判分口径不符。
2. **`status` 必须全部改成 `locked`**，否则 `glossary_locked_missing`（medium）。
3. **术语表内部冲突**（同一 `preferred` 有两种写法）→ 保留 `source=case` 的那条，冲突写进 `result.json` 的 `uncertainty`，不要私自二选一。
4. **不要为了"看起来整齐"新增术语** —— 只登记原文里真实出现的概念；凭空加条目会让 `term_unified_rate` 失去意义。
