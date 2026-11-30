# 工作流：从案例到可核验的引言

本文是 `SKILL.md` 的配套展开，描述每一步的**输入、命令、产物与判据**，以及出问题时先看哪里。
读者是执行这个 Skill 的 Agent，也是接手复核的人。

## 0. 先读合同

第一次动作永远是逐条读 `case.json` 的 `output_contract`，把字段名抄下来。这一步不做，后面全白干：

- 字段名按字面匹配（归一化小写、下划线/短横线互通、去 `_md`/`_json` 后缀）；
- 每个字段最终要装**内容**，不是文件名。`"introduction": "introduction.md"` 是错误交付；
- 合同里出现的字段一个都不能少，映射不到就在 `missing_information` 里说明原因。

## 1. 材料侧准备（`intro_prep.py`）

```bash
python scripts/intro_prep.py --case /input/case.json --out /app/work
```

做的事：读材料（Markdown/LaTeX/BibTeX/纯文本，`--material` 可覆盖），切段并给段号，
解析文献表，抽取论断候选、成组维度候选与未覆盖面，产出：

| 产物 | 内容 | 谁看 |
|---|---|---|
| `work/material_index.json` | 段号、页码/行号、字符数 | 写手（定位证据） |
| `work/claims_candidates.jsonl` | 候选论断（含来源段与逐字片段） | 写手（认领或否决） |
| `work/groups_candidates.json` | 成组维度（含 `compare_on`） | 写手（决定分几组比什么） |
| `work/missing_surfaces.json` | 材料没覆盖的方向 | 写手（写 gap，不许编） |
| `work/references.json` | 文献条目（key/authors/year/venue/doi） | 写手（引用表） |
| `work/structure.md` | 人读摘要 | 写手 |

退出码：`0` 正常；`2` 材料读不到、为空、或没有可解析的段落（此时不要硬写）。

## 2. 写作（Agent）

写手要产出六件：`introduction.md`、`claims.jsonl`、`contributions.jsonl`、
`groups.jsonl`、`citation_map.json`、`gaps.json`。三条硬约束：

1. **论断必须带逐字证据**。`evidence[].quote` 要能在材料里原样找到（去空白与标点后比对），
   材料里没有的判断写成 `gaps`，不要写成 `claims`。
2. **分组要真的可比**。每组给 `dimension` 与 `compare_on`，成员来自不同文献；只有一篇成组是允许的，
   但必须写明为什么它单独成组。
3. **引用要闭环**。正文里出现的每个引用标记要么在 `citation_map.by_key` 里，要么删掉；
   文献表里没有的 key 不许凭空补。

## 3. 装配与导出（`intro_assemble.py`）

```bash
python scripts/intro_assemble.py --case /input/case.json --work /app/work \
  --introduction /app/work/introduction.md --claims /app/work/claims.jsonl \
  --contributions /app/work/contributions.jsonl --groups /app/work/groups.jsonl \
  --citation-map /app/work/citation_map.json --gaps /app/work/gaps.json \
  --out /app/output
```

装配会把写作件转成结构化产物，跑静态核验，并写出 `check.json`、`review.md`、
`result.json`（此时合同字段还是**文件名**——第 4 步才替换成内容）。

## 4. 交付与核验（`answer_contract.py`）

```bash
python scripts/answer_contract.py --case /input/case.json --out /app/output
```

13 项核验中，**十项是硬项**：`case_readable`、`introduction_sections_present`、
`claims_have_evidence`、`evidence_quote_verbatim`、`citations_resolve`、`citation_map_complete`、
`groups_comparative`、`gaps_cited`、`contributions_anchored`、`contract_coverage`、
`required_fields_present`；软项为 `groups_have_comparison`、`missing_declared`。

结论写入两个独立状态：

| 状态 | 来源 | 含义 |
|---|---|---|
| `writing_status` | `check.json.status` | 静态核验结论（ok / partial / failed） |
| `case_status` | 第 4 步核验 | 本次交付能否直接用（complete / incomplete / blocked / failed） |

## 5. 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
```

期望 `{"checks": 25, "passed": 25, "failed": 0}`。自检真跑上面四步，并注入七类故障
（伪造引文、删文献、缺维度、gap 无来源、贡献无锚点、删章节、清空证据）与三种降级边界。
