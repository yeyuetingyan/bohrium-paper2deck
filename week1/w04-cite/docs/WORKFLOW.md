# 工作流：一次完整的引用核验

## 前置

- Python ≥ 3.9（只用标准库；`.docx` 稿件需要 `python-docx`，见 `requirements.txt`）
- 不联网

## 第 1 步：准备输入

两种调用形态二选一：

```bash
# A. 平台形态：case.json 里给路径
python "$SKILL/scripts/run_cite.py" --case /input/case.json --out /app/output

# B. 显式形态：直接给两份文件
python "$SKILL/scripts/run_cite.py" \
  --manuscript paper.md --library refs.bib --out out
```

`case.json` 的字段名不固定，`run_cite.py` 按下面的顺序容错匹配（`SKILL.md`「输入」节同表）：

| 角色 | 依次尝试的字段 |
|---|---|
| 稿件 | `manuscript_path`、`manuscript`、`doc`、`document`、`paper_path`、`draft` |
| 文献库 | `library_path`、`library`、`bibliography`、`bib`、`refs`、`references`（可为列表） |

都没命中时：在 case 目录取第一个非 `.bib/.ris` 文档 + 第一个 `.bib/.ris`。

支持的格式：稿件 `.md/.txt/.tex/.docx`；文献库 `.bib/.ris`/编号制文本表。

## 第 2 步：跑一次

```bash
python scripts/run_cite.py --manuscript examples/manuscript.md \
  --library examples/library.bib --out /tmp/demo
```

stdout 是一行 JSON 摘要（`status` / `entries` / `after_dedupe` / `citations` / `renumbered` / `issues`），**不是**完整结果；完整结果都在 `--out` 目录里。

## 第 3 步：读产物

| 文件 | 内容 | 谁看 |
|---|---|---|
| `manuscript_revised.md`（或原扩展名） | 重排编号后的稿件；只改标记，不改句子 | 作者 |
| `references_gbt7714.txt` | 按新编号排序的 GB/T 7714—2015 文末表 | 作者 / 排版 |
| `references_deduped.bib` | 去重后的 BibTeX，可直接回填文献管理器 | 作者 |
| `citation_map.json` | `renumbered`（旧→新）、`merged`（含 `basis`）、`order`、`unresolved` | 复核者 |
| `check.json` | 五类一致性问题 + 待补引用候选句 | 复核者 |
| `result.json` | `case_id` / `status` / `primary_result` / `evidence` / `uncertainty` / `artifacts` / `change_log` | 平台 / 集成 |

`check.json` 的顶层键（实测）：
`schema, issues, uncited, dangling, n_entries, n_cited, n_citations, n_duplicates_merged, status, style, input_format, candidates_needing_citation`

每条 issue：`{level, kind, detail}`，`level ∈ {error, warn}`，`kind ∈ {dangling_citation, uncited_entry, missing_fields, duplicate_doi, doi_syntax}`。

## 第 4 步：三处必须人工确认的地方

1. **`merged` 里档 3（首作者+年）的合并**——最可能误合，逐条看 `basis`。
2. **`candidates_needing_citation`**——工具只标了"这句像断言且没有引用"，引不引、引哪篇由人决定。
3. **姓名切分**——`references_gbt7714.txt` 前 5 条的姓氏是否全大写且正确（复姓、`van`/`de` 粒子）。

## 第 5 步：回填

- Markdown/LaTeX：直接用 `manuscript_revised.md`（`.tex` 用 `\cite{}` 形态，正文不改）。
- Word：按 `citation_map.json` 的 `renumbered` 在 Word 里执行（docx 只读不写）。
- 文献管理器：导入 `references_deduped.bib`。

## 第 6 步：自检（可选但推荐）

```bash
python tests/selftest.py --json tests/selftest-report.json
# 期望 {"summary": {"checks": 30, "passed": 30, "failed": 0}, "failed": []}
```

它真跑 30 项断言：自带样例基线 + 六组构造输入（证明检查器会拦）+ 三条降级路径。

## 时间与资源预算

| 规模 | 文献条目 | 稿件字数 | 实测耗时 |
|---|---|---|---|
| 小（自带样例） | 11 | 1.1 k | < 1 s |
| 中 | 60 | 8 k | ~1 s |
| 大 | 250 | 40 k | ~3 s |

不调用模型、不联网。平台预算（64 请求 / 900 s）对此任务不是瓶颈。

## 一次跑不通时

见 `docs/ERROR_HANDLING.md`：先看 `result.json.status`，再看 `check.json.issues`，最后才看 stdout。
