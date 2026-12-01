# 最小调用示例

> 下面这组输入、命令和输出都是**随包示例数据**（`examples/`），用于说明接口与完整流程。
> **它是示例，不是正式案例结果**；平台用固定的 3 个案例运行同一套代码。

## 1. 输入

`examples/case.json`

```json
{
  "case_id": "cite-demo",
  "manuscript": "manuscript.md",
  "library": ["library.bib"],
  "output_contract": {
    "manuscript": {"required": true, "default": null},
    "references": {"required": true, "default": null},
    "citation_style": {"required": true, "default": null}
  }
}
```

`examples/manuscript.md` 是一段带数字论断的稿件（含一处悬空引用 `[12]`）；
`examples/library.bib` 是刻意做乱的文献库（11 条：1 条重复、1 条从未引用、1 条缺年份）。

## 2. 调用

```bash
# 从 case 文件读入（推荐，字段名容错）
python scripts/run_cite.py --case examples/case.json --out /tmp/demo

# 或显式指定两者
python scripts/run_cite.py --manuscript examples/manuscript.md \
                           --library examples/library.bib --out /tmp/demo

# 需要插入引用时（计划由调用方给出）
python scripts/run_cite.py --case examples/case.json \
        --insert my_insert_plan.json --out /tmp/demo

# 合同的判断类字段需要作答时
python scripts/run_cite.py --case examples/case.json \
        --answers my_answers.json --out /tmp/demo
```

`my_answers.json` 形如 `{"answers": {"which_entry_is_suspect": "第 10 条缺年份，建议核对原文"}}`。

## 3. 示意输出（示例数据）

stdout 一行摘要：

```json
{"run_status": "partial", "case_status": "complete", "style": "numeric",
 "entries": 11, "after_dedupe": 10, "citations": 13, "renumbered": 8,
 "checks": "9/9", "issues": 3}
```

`result.json` 的**合同字段是内容**（不是文件名）：

```json
{
  "manuscript": {"path": "manuscript_revised.md", "format": "md",
                 "chars": 430, "markers_renumbered": 8, "text": "……（正文全文）"},
  "references": [{"index": 1, "key": "bahdanau2015neural", "cited": true,
                  "doi": "10.48550/arXiv.1409.0473",
                  "text": "BAHDANAU D, CHO K, BENGIO Y. Neural Machine Translation …[J]. arXiv …"},
                 {"index": null, "key": "liu202001", "cited": false,
                  "text": "LIU Y. A Paper That Is Never Cited in the Manuscript[J]. …"}],
  "citation_style": {"style": "numeric", "target_spec": "GB/T 7714-2015",
                     "numeric_sequential": true, "compressed_ranges": false},
  "case_status": "complete", "run_status": "partial",
  "verification": {"checks_passed": 9, "checks_total": 9}
}
```

`check.json`（本次真实结果）：

```json
{"status": "fail", "n_entries": 10, "n_cited": 8, "dangling": [12], "uncited": [9, 10],
 "issues": [
   {"level": "error", "kind": "dangling_citation", "detail": "cited numbers with no entry: [12]"},
   {"level": "warn", "kind": "uncited_entry", "detail": "entries never cited: [9, 10]"},
   {"level": "warn", "kind": "missing_fields", "detail": [{"index": 10, "missing": ["year"]}]}]}
```

`references_gbt7714.txt`（前 4 行 + 末尾两行）：

```
[1] BAHDANAU D, CHO K, BENGIO Y. Neural Machine Translation by Jointly Learning to Align and Translate[J]. arXiv …
[2] VASWANI A, SHAZEER N, PARMAR N, et al. Attention Is All You Need[C]. //Advances in Neural Information …
[3] SUTSKEVER I, VINYALS O, LE Q V. Sequence to Sequence Learning with Neural Networks[J]. Advances …
[4] GEHRING J, AULI M, GRANGIER D, et al. Convolutional Sequence to Sequence Learning[J]. Proceedings …

# 以下条目在正文中没有引用标记，保留在表内以便人工处置（不参与编号）
— LIU Y. A Paper That Is Never Cited in the Manuscript[J]. Journal of Unused References, 2020.
— ANONYMOUS A. An Entry Without a Year Field[J]. Journal of Missing Metadata.
```

`manuscript_revised.md` 摘录（只动标记，不动句子）：

```
Transformer 架构以自注意力替代循环结构，在机器翻译上取得显著提升 [1]。…… 长序列场景仍受限。
…… 需要指出的是，某份未列入文献表的报告也报告了类似结论 [12]。
```

产物清单：`manuscript_revised.md`、`references_gbt7714.txt`、`references_deduped.bib`、
`citation_map.json`、`check.json`、`review.md`、`verification.json`、`result.json`。

## 4. 自查

```bash
python scripts/selfcheck.py --json execution/results/selfcheck.json
# {"checks_total": 18, "checks_passed": 18, "failed": [], "wall_time_s": 1.94}
```

它真跑基线 + 4 组反例（悬空引用、同 DOI 重复、锚点不存在、全篇无引用）+ 3 条降级
（缺稿件、空文献库、判断类字段缺答）+ 1 条运行环境（材料在 `/app/work`、`case.json` 在
`/input` 时仍能定位材料），并把实测结果写成 `execution/results/selfcheck.json`。
