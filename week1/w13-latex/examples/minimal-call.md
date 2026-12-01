# 最小调用示例

用包内自带的 `examples/sample_project/`（一份**故意留有 6 个高危问题**的 LaTeX 小工程）走完整五环。
命令里的路径都相对**本包根目录**。

```bash
WORK=/tmp/work
OUT=/tmp/out
CASE=examples/sample_project/case.json

# 环 1-2：扫描工程 + 九类采样
python scripts/tex_prep.py --case "$CASE" --out "$WORK"
#   → work/structure.md（结构总览）、work/issues.jsonl（文件+行号级问题）、
#     work/sampling.json、work/sampling.md（9 类来源的事实清单，每类带"用了没 + 理由"）

# 环 3：机器骨架（壳取主文件导言区，章节只取材料里真实存在的 \section）
python scripts/make_skeleton.py --work "$WORK"
#   → work/skeleton.tex（每节带 %% source: 文件 行号 与 %% TODO(fill) …）、work/skeleton.json

# 环 4：Agent 读 work/sampling.md + structure.md + issues.jsonl + skeleton.tex，
#        在骨架上填内容，写六份交付物到 $WORK：
#        revised.tex / changes.jsonl / diagnosis.json / checklist.json / source_map.json / compile_plan.json
#        （交付稿要自包含：把 \input{...} 内联进来，并作为一条改动登记，after 记内联后的正文）

# 环 5a：核验 + 真编译（有引擎时）+ 导出
python scripts/tex_assemble.py --case "$CASE" --work "$WORK" --out "$OUT"

# 环 5b：合同字段交付成内容 + 16 项核验
python scripts/answer_contract.py --case "$CASE" --out "$OUT"
```

示意输出（**示例，不是正式案例结果**）：

```json
{"compile_status": "ok", "case_status": "complete", "checks_passed": 16, "checks_total": 16}
```

本轮（示例工程）的实际数字：静态核验 `check.json` → `status ok`、`high/medium/low = 0/0/0`；
`compile.json` → `{"status": "ok", "engine": "pdflatex", "passes": 4}`（含 1 次 bibtex 与 2 次重编）；
交付 `result.json` 的 7 个合同字段都是**内容**（`revised.text` 是源码本身，不是文件名）。

`$OUT/` 应出现：`result.json`、`verification.json`、`check.json`、`compile.json`、`diff.md`、
`revised.tex`、`source_map.json`，以及 `_build/` 下的 PDF 与编译日志。

## 只看采样、不继续往下走

```bash
python scripts/tex_prep.py --case "$CASE" --out "$WORK" --sample-only
# → {"step": "sample", "files": 4, "files_read": 4, "facts": 14, "sources_used": 2,
#    "categories_used": 5, "categories_checked": 9, "categories_absent": 4}
```

补上 `data/measurements.csv`、`build.log`、`analyze.py`、`appendix.tex` 这类材料后，
同一命令会变成 `facts 20 / sources_used 6 / categories_used 8` —— 这就是"证据先行"与"只读正文"的差别，
也是自检 B 组对照断言的口径。

## 自检

```bash
python scripts/selfcheck.py --json execution/results/selfcheck.json
# → {"checks_total": 26, "checks_passed": 26, "failed": []}
```
