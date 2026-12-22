---
name: citation-fact-check
description: 对稿件中的每条论断与引用逐条核验：引用是否真的支持论断、页码与逐字引用是否对得上、关键数字是否出现在被引来源中；输出 claim/source/page/quote/verdict/evidence 清单，查不到或全文缺失一律写 not_verified，绝不编造来源或页码。
---

# citation-fact-check

## 这个包解决什么

科研写作里最常见的引用问题是：**引用确实存在，但并不支持这句话**；或者页码错位、逐字引文被改写、正文数字在来源里找不到。本包把“引用与事实核验”做成可复算的四步流水线：

1. `cite_prep.py`：读取 `/input` 的 `case.json`、`task.md`、稿件与来源资料，切出每条 claim 及其引用标记，按页/段落保存来源全文与哈希；没有全文的来源如实标 `full_text_available=false`。
2. `cite_verify.py`：逐条寻找引用键对应的来源，核验逐字引文/页码/关键数字/语义支持度，输出四态 verdict 与具体 issue_type。
3. `cite_check.py`：独立复核清单的内部一致性（引用是否真在资料库里、quote 是否真出现在所写页码、supported 是否有真实证据、claim 级判定是否与 finding 一致），把伪造支持、空引文、错误页码指名抓出来。
4. `cite_assemble.py`：汇总 `result.json`（镜像 `case.json.output_contract` 字段）、`claims_checklist.json` 与人类可读 `report.md`。

## Workflow

1. **只读输入**：先读 `/input/case.json` 与 `/input/task.md`，列出输入文件；不要根据文件名或领域标签假设内容。素材不一定是英文论文，支持 Markdown/TXT/JSON/PDF（PDF 需要环境有 PyMuPDF；无文本层时明确记为不可读）。
2. **准备清单**：
   ```bash
   python scripts/cite_prep.py --input /input --work /app/work
   ```
   产出 `work/materials.json`：输入文件 SHA-256、稿件 claims/引用标记、来源页文本、`full_text_available`、警告。
3. **逐条核验**：
   ```bash
   python scripts/cite_verify.py --work /app/work
   ```
   产出 `work/checklist.json`：每条 finding 含 `claim`、`source`、`page`、`quote`、`verdict`、`issue_type`、`evidence`；每页来源都必须能在输入材料中找到落点。`SUPPORT_THRESHOLD=0.55`，`PARTIAL_THRESHOLD=0.30`；支持度只作保守筛查，最终 verdict 需按 `references/verdict-rules.md` 解释。
4. **独立复核**：
   ```bash
   python scripts/cite_check.py --work /app/work
   ```
   任何 hard failure 都会以非零退出并点名 claim/finding；零失败后进入组装。
5. **组装交付**：
   ```bash
   python scripts/cite_assemble.py --input /input --work /app/work --out /app/output
   ```
   写出 `/app/output/result.json`、`claims_checklist.json`、`report.md`。若输入缺稿件、缺来源或来源仅元数据，`status` 会如实为 `partial`/`blocked`，未验证项写入 `uncertainty`。
6. **人工复核**：按 `report.md` 与 `result.json.findings` 逐条检查高严重度项（编造引用、页码错位、逐字不符、数字缺失）；对 `not_verified` 不补造结论。

## Validation

1. 运行 `python tests/selftest.py`，必须打印 `28/28 checks passed` 且 `rc=0`；自检会生成含“编造引用”“页码错位”“不支持论断”的夹具与 sources.json 仅题录/@key 句末标点回归夹具，并在 JSON 输出中断言点名命名的 claim；仅题录来源必须 `full_text_available=false` + `source_text_missing`，不能被读成容器 JSON 全文。
2. `cite_check.py` 必须 `rc=0`，且 `checks.json` 无 `hard_failures`；负向注入（把编造引用改成 supported、清空 supported finding 的 quote、把 supported quote 移到错误页码、删除编造 finding）会让 `cite_check.py` 非零并点名 C2/C1；`claim_findings_complete`、`reported_page_not_where_quote_occurs` 必须触发。
3. 自检会检查 `result.json` 含 `case_id`、`status`、`findings`、`claims`、`sources`、`summary`、`uncertainty`、`checks`、`report`；`case.json` 额外声明的字段已镜像到根层，未映射字段列入 `contract.unresolved`。
4. 自检变异测试把 `SUPPORT_THRESHOLD` 临时降为 0 后，原本 `not_supported` 的 C4 必须翻成 `supported`，证明阈值不是装饰。
5. 自检检查包体：≤50 文件、单文件 ≤500 KB、总量 ≤2 MB、纯文本、无 `__pycache__`/`.pyc`。
6. 运行任意真实输入时检查 `work/checks.json` 与 `report.md`：每条 finding 的 `evidence.page`/`matched_quote`/`source_sha256` 必须有值或明确写出缺失原因。

## Failure modes

| 症状 | 动作 |
|---|---|
| `cite_prep: missing materials` / 无 claims / 输入缺稿件 | 检查 `/input` 是否有稿件或 `case.json.claims`；不要凭标签写空壳；`cite_prep.py` 返回 2 时状态必须为 `blocked`，在 `uncertainty` 说明。 |
| `fabricated_citation` | 引用键在资料库与稿件参考文献表都不存在；高严重度，删去或换成可检索来源，不能写进证据。 |
| `page_mismatch` | 引文或最佳支撑句在另一页；把 `page` 改为 `evidence.matched_page` 并在报告中说明原页码。 |
| `quote_mismatch` | 逐字引文在来源里找不到；逐字核对原文，不要用“改写意思一样”当作逐字引用。 |
| `numeric_missing` | claim 中的数字/单位未出现在来源；重新核对数字、样本量、百分比与单位，不能保留未支撑数字。 |
| `source_text_missing` / `not_verified` | 来源只有题录/摘要、PDF 无文本层或资料缺失；保持 `not_verified`，在 `limitations` 写明缺什么，不猜页码、不补原文。 |
| `weak_support` / `unsupported_claim` | 引用存在但只弱支持或不支持；收窄论断、补充直接证据或删除过度推断。 |
| `pdf_error:*` / `pymupdf_unavailable` | 记录读取失败；环境无 PyMuPDF 时先转换文本或人工提供文本，不要把空页当“没有证据”。 |
| `cite_check` 非零 | 按 `FAIL <check>` 点名定位；不得改小校验脚本绕过，修数据或判定后重跑。 |
