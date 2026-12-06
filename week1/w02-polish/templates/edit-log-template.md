# 修改日志模板（edits 的书写规范）

复制下面的骨架写 `edits.jsonl`。一行一处修改，字段固定为五个键，顺序无关但键名不能改。

## 单行格式

```json
{"seg_id":"p0002b1","type":"grammar","before":"results shows","after":"results show","reason":"主谓一致：主语 results 为复数"}
```

| 字段 | 必填 | 规则 |
|---|---|---|
| `seg_id` | 是 | 必须是 `work/segments.json` 里的句子编号（`p<四位段号>b<句号>`），否则 `edit_seg_unknown` |
| `type` | 是 | 10 类受控表之一（见 `references/edit-taxonomy.md`），否则 `edit_type_unknown` |
| `before` | 是 | 原文里**逐字**存在的片段，不是转述；纯删除时留该片段、`after` 写空串 |
| `after` | 是 | 改后文本里**逐字**存在的片段；纯删除写 `""` |
| `reason` | 是 | ≥6 字符，写"为什么改"，不写"改了什么"（改了什么已经在 before/after 里） |

## 十类修改的典型写法

| type | before → after 示例 | 理由怎么写 |
|---|---|---|
| `grammar` | `results shows` → `results show` | 主谓一致：主语为复数 |
| `syntax` | `Having collected the data, the analysis was performed.` → `Having collected the data, we performed the analysis.` | 悬垂修饰：分词的主语与主句主语不一致 |
| `punctuation` | `the film, which was annealed` → 保持 | 逗号拼接/连字符/单位间距；`23.5 %`→`23.5%` 属等价 |
| `word-choice` | `make a investigation of` → `investigate` | 名词化冗赘，动词更直接 |
| `terminology` | `perovskite solar cells` → `perovskite solar cell` | 按锁定表统一为首选写法 |
| `register` | `a whole lot better` → `markedly better` | 口语化表达改为学术语域 |
| `hedging` | `may improve` → `improves` | **仅当有证据支持时**；必须在 reason 里给出依据，否则按未声明处理 |
| `clarity` | `This suggests it is unstable.` → `This suggests the film is unstable.` | 指代消解：`it` 指代不明 |
| `consistency` | `analyze` → `analyse` | 全篇英美拼写统一为英式 |
| `no-change` | `（原文）` → `（原文）` | 明确声明"该段审阅后无需修改" |

## 三种常见写错方式

1. **拿转述当 before**：`{"before":"句子主谓不一致"}` —— 这不是原文片段，必然 `edit_before_not_found`。
2. **一条修改覆盖整段**：`before` 是整段、`after` 是整段重写 → `similarity` 骤降且无法逐处核对；拆成若干条最小修改。
3. **改文片段带上下文**：`after` 写 `"…therefore results show that…"` 里的省略号不是文本的一部分，必须写文本里真实存在的连续片段。

## 声明式修改

确有必要调整限定强度时（例如原文 `may` 在数据支持下确实应为 `does`），**必须单列一条** `type=hedging` 的修改，并在 `reason` 里写清依据（哪张图/哪组数据）。

```json
{"seg_id":"p0009b2","type":"hedging","before":"may reduce","after":"reduces","reason":"Fig. 3 显示三个重复批次均下降，删去 may 有数据支持（改动已在此声明）"}
```

只有"消失的线索词"落在这条修改的 `before` 里，脚本才把它算作**已声明**；写成 `clarity` 或 `word-choice` 一律按未声明报 `hedging_strengthened`（high）。
