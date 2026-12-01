# 异常处理与退出码

## 退出码

| 码 | 含义 | 现场 |
|---|---|---|
| `0` | 跑完；`run_status` 可能是 `ok` / `partial`（有悬空引用或 error 级 issue） | 正常 |
| `2` | 材料不可用（稿件找不到、没有可解析的文献库）或合同的判断类字段没有作答 | 见下表 |

**"跑完但结果有问题"不走退出码**：悬空引用、未被引用条目、字段缺失都写进 `check.json` 与
`result.json.uncertainty`，退出码仍是 0——状态由核验决定，不由嗓门决定。

## 分层异常表

### A. 材料层

| 情况 | 处置 | 退出码 |
|---|---|---|
| 稿件路径无效 / 找不到 | `result.json.status=failed`、`reason=no_manuscript`、列出搜索目录 | 2 |
| case.json 与材料不在同一目录（平台把材料放 `/app/work`、case 放 `/input`） | 相对路径依次在 **case 目录 → 当前目录 → `/app/work` → `/input` → `/app`** 下解析；都找不到才扫描各目录里的第一个候选文件 | 0（正常） |
| 文献库为空 / 全是空行 | 不重排（避免把编号改坏），`uncertainty` 说明"citation resolution impossible; numbers left untouched" | 0（`failed`） |
| 文献库只有编号制文本 | 启发式抽取，抽不到的字段留空并报 `missing_fields` | 0 |
| docx 稿件 | 转 Markdown 处理，原 docx 不动，`uncertainty` 提示在 Word 里按映射回填 | 0 |
| 稿件是扫描件 / 无文本 | 抽取到的段落为空 → 按"无引用标记"处理，文献表全部标 `cited: false` | 0 |

### B. 解析层

| 情况 | 处置 |
|---|---|
| BibTeX 字段用 `""` 或 `{}` 混用 | 两种都支持；字段名大小写不敏感 |
| 编号制文献表条目跨行 | 以 `[n]` 起条，续行并入上一条 |
| RIS 缺 `TY` | 按 `misc` 处理，只要求 `title` |
| 复杂姓名（复姓、粒子） | 尽力切分，`uncertainty` 提示抽查前 5 条 |

### C. 判定层

| 情况 | 处置 |
|---|---|
| 悬空引用 | 原样保留 + `dangling_citation`（error）+ 写入 `uncertainty` |
| 去重后仍重复 DOI | `duplicate_doi`（error），提示人工裁决 |
| 插入计划锚点找不到/不唯一 | `insert_anchor_not_found`（error），不猜位置 |
| 合同的判断类字段（如"哪条记录可疑"）没有作答 | `missing_information[].reason=question_not_answered`、`case_status=blocked` | 
| 合同字段无从映射到任何产物 | 记进 `unmapped_fields` 与 `uncertainty`，不静默填 null |

### D. 交付层

| 情况 | 处置 |
|---|---|
| `citation_style` 为 null 的合同 | 交付真实样式对象（`style`/`target_spec`/`numeric_sequential`），不交文件名 |
| `references` / `manuscript` 为 null 的合同 | 交付内容（文献表记录数组、正文文本），并在 `verification.json` 里核验不是文件名 |
| 交付核验有硬项不过 | `case_status=incomplete`，`verification.json` 逐项给出 pass/fail 与实测值 |

## 四条"不要做"

1. **不要**把 `result.json` 的合同字段填成文件名或 null —— 那等于没交付；
2. **不要**在锚点找不到时猜位置插入引用；
3. **不要**为了"看起来干净"删掉未被引用的条目 —— 覆盖全部条目才算完整；
4. **不要**在没有运行证据的情况下声称"提升了质量/效率" —— 结论必须来自可复核的对照记录。
