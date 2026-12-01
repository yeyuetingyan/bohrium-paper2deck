# cite-manager｜参考文献与引用管理

一个可被 Agent 直接调用的 Skill：给一份**真实稿件**和一份**真实文献库**，完成
「挂得对 / 编得顺 / 收得净 / 对得上」四件事里可机器复核的部分，并交付**可继续编辑的稿件**、
**同步的文献表**和**逐条可回溯的改动记录**。

- 只依赖 Python 标准库（≥3.9），运行时不联网。
- 一次调用完成：解析 → 去重 → 编号重排 → GB/T 7714—2015 格式化 → 合同字段交付 → 9 项核验。
- 不替作者做学术判断（哪句该引哪篇），但把它做成**列出来的候选**和**可复算的改动记录**。

## 1. 安装与依赖

```bash
python -V                       # 需要 3.9 或更高
python scripts/run_cite.py --help
```

无第三方依赖，无需安装步骤；`requirements.txt` 风格的信息见 `environment/resources.yaml`。
不需要联网，不需要 API key，不会写入稿件/文献库以外的目录。

## 2. 完整调用步骤

```bash
# 1) 从 case 文件跑（字段名容错：manuscript/manuscript_path/doc/paper_path…）
python scripts/run_cite.py --case /input/case.json --out /app/output

# 2) 需要插入引用时，先给计划（哪句引哪篇由调用方决定）
python scripts/run_cite.py --case /input/case.json --insert insert.json --out /app/output

# 3) 合同的判断类字段需要作答时
python scripts/run_cite.py --case /input/case.json --answers answers.json --out /app/output

# 4) 交付自检（可选，随时可跑；不污染输出目录）
python scripts/selfcheck.py --json execution/results/selfcheck.json
```

参数：`--format {gbt7714,plain}`（默认 `gbt7714`）、`--manuscript/--library`（绕过 case 直接指定）。

## 3. 输入与输出

| 输入 | 说明 |
|---|---|
| 稿件 | `.md` / `.txt` / `.tex` / `.docx`（docx 只读，转 Markdown 处理） |
| 文献库 | `.bib` / `.ris` / 编号制文本；可给多个（`--library` 可重复） |
| case 文件 | `/input/case.json`，含 `case_id`、稿件与文献库字段、`output_contract` |
| 插入计划（可选） | `{"items":[{"anchor":"句子片段","key":"bib key"}]}` |

| 输出（写到 `--out`） | 内容 |
|---|---|
| `manuscript_revised.<ext>` | 重排编号后的稿件；**只动标记，不动句子** |
| `references_gbt7714.txt` | 按新编号升序的文献表；未被引用的条目另起一段保留，不丢条目 |
| `references_deduped.bib` | 去重后的 BibTeX（含未被引用条目），可直接回填文献管理器 |
| `citation_map.json` | 旧号→新号、key→序号、合并记录（含依据）、未解析引用、插入记录 |
| `check.json` | 悬空引用、未被引用条目、重复 DOI、DOI 形态、字段缺失、待补引用候选 |
| `review.md` | 一页纸结论 + 需要人工确认的事项 |
| `verification.json` | 交付核验 9 项的 pass/fail 与实测值、缺答字段、无从映射字段 |
| `result.json` | 结构化结果：合同字段（**内容是正文/文献记录，不是文件名**）+ 证据 + 不确定性 + 产物哈希 |

两个状态是分开的：

- `run_status`：`ok` / `partial`（有悬空引用或 error 级 issue）/ `failed`（无可解析文献库）；
- `case_status`：`complete` / `incomplete` / `blocked`（合同的判断类字段缺答）/ `failed`。

状态由核验决定，不由乐观决定：`case_status=complete` 只在 9 项核验的硬项全过时出现。

## 4. 关键方法

1. **解析容错**：BibTeX / RIS / 编号制文本三类来源，字段名大小写不敏感；找不到就留空并点名，不编造。
2. **三档去重**（DOI 相同 → 题名相似度 ≥0.90 且同年 → 首作者+年+题名首词），**每条合并都记依据**，
   同名作者的不同文献不合并。
3. **编号重排**：按正文首次出现排序、连续编号压缩成区间、旧号→新号映射完整保留；
   悬空编号原样保留并报错，不猜补条目。
4. **一致性检查**：五类 issue（悬空、未引用、重复 DOI、DOI 形态、字段缺失）+ 插入锚点缺失，
   全部落进 `check.json`。
5. **交付即内容**：合同的每个字段交真实内容（正文文本、文献记录数组、样式对象），
   并在 `verification.json` 里核验"不是文件名、不是 null"——这正是最常见的不合格形态。
6. **证据可回溯**：`result.json.evidence` 逐条给出 old→new、合并保留/被并/依据、插入前后 60 字。

规则细节：`references/rules.md`（判据与算法）、`references/formats.md`（格式与字段）、
`references/errors.md`（异常与退出码）。

## 5. 适用与不适用

**适用**：整理投稿前参考文献；把顺序编码制改成"按首次出现"；检出悬空引用与未被引用条目；
按 GB/T 7714—2015 重排文献表；在给定插入计划下把引用落到正确句位并连锁更新编号。

**不适用**：判断某句该引哪篇（只给候选）；著者-出版年制的字母序重排；DOI 真实存在性检索
（需联网）；Word 文档的原地回写（给出映射，由人工执行）。

## 6. 失败处理与自查

| 情况 | 你会看到 |
|---|---|
| 稿件找不到 | 退出码 2，`result.json.status=failed`，`reason=no_manuscript`，列出搜索目录 |
| 文献库为空 | 不重排编号，`uncertainty` 写明"numbers left untouched" |
| 锚点找不到/不唯一 | `insert_anchor_not_found`（error），不猜位置，`status=fail` |
| 判断类字段缺答 | `case_status=blocked`、退出码 2、`missing_information[].reason=question_not_answered` |

自查：`python scripts/selfcheck.py --json execution/results/selfcheck.json` →
18 项断言（基线 10 + 反例 4 组 + 降级 3 条 + 运行环境 1 条），全过输出
`{"checks_total": 18, "checks_passed": 18, "failed": []}`。
本包附带的真实执行证据在 `execution/results/selfcheck.json`。

## 7. 目录

```
SKILL.md                    技能本体（用途/适用条件/调用方式/输入输出/异常处理）
README.md                   本文（使用与方法说明）
environment/resources.yaml  资源入口：文件清单、运行条件、限制
scripts/run_cite.py         入口
scripts/citekit.py          解析/去重/重排/格式化/一致性检查
scripts/paperkit.py         通用部件（case 读取、归一、哈希、result 组装）
scripts/selfcheck.py        交付自检（产出执行证据）
references/{rules,formats,errors}.md   规则、格式、异常
examples/{case.json,manuscript.md,library.bib,minimal-call.md}  最小调用示例
execution/results/selfcheck.json       真实执行证据
GITHUB_URL.txt                         仓库地址
```

## 8. 限制与维护

- 不联网：DOI 只做形态与条目间一致性检查；
- 复杂英文姓名可能切分不准（建议抽查文末表前 5 条）；
- 大文献库（>2000 条）时去重是 O(n²) 题名比较，建议分批；
- 维护：规则改动请同步更新 `references/rules.md` 与 `scripts/selfcheck.py` 的断言，并重跑自检。
