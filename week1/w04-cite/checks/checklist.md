# 交稿前核对清单

跑完 `run_cite.py` 后逐项过。打勾项都必须在产物里**看得到**，不能凭印象。

## A. 输入是否真的对上了（4 项）

- [ ] A1 `case.json` 里的稿件与文献库确实被读到了：`result.json.primary_result.entries_in > 0` 且 `manuscript_revised.*` 非空。
- [ ] A2 稿件是**原稿**而非某种中间产物：对比行数与字数，`manuscript_revised` 与原文句子集合一致（只应有标记变化）。
- [ ] A3 文献库是**全量导出**：`entries_in` 与文献管理器里的条目数一致（少很多说明只读到第一个文件）。
- [ ] A4 若来源是多个 `.bib`（预印本 + 正式版分开导），全部传给了 `--library`（可重复传参）。

## B. 编号是否编得顺（8 项）

- [ ] B1 `manuscript_revised` 里正文编号按**首次出现**严格 1..k 递增。
- [ ] B2 连续编号已压成区间（`[1-3]`），不是 `[1,2,3]`。
- [ ] B3 单个标记内的乱序已排序（`[3,1,2]` → `[1-3]`）。
- [ ] B4 文末表条目数 = 正文最大编号（无空号、无跳号）。
- [ ] B5 `citation_map.json.renumbered` 的 `new` 值是 `1..n` 的一个排列（无重复、无缺号）。
- [ ] B6 原稿 `[4]` 若指向被合并的重复条目，新表里落到**保留条目**上（查 `merged[].aliases`）。
- [ ] B7 LaTeX 稿件的 `\cite{}` 正文未被改号（编号交给样式）。
- [ ] B8 docx 稿件输出为 `.md`，且原 docx 未被改写（`uncertainty` 里有说明）。

## C. 文献是否收得净（5 项）

- [ ] C1 `check.json.n_duplicates_merged` 与人工预判的重复对数一致。
- [ ] C2 每条合并都有 `basis`（`doi` / `title+year` / `first-author+year`），无空 `basis`。
- [ ] C3 **档 3（首作者+年）的合并逐条人工复核**——这是最可能误合的一档。
- [ ] C4 同一作者的同年两篇不同论文**没有被合并**（抽查）。
- [ ] C5 `references_deduped.bib` 里没有重复 DOI（`check.json` 无 `duplicate_doi`）。

## D. 格式是否合 GB/T 7714—2015（6 项）

- [ ] D1 西文作者姓全大写、名缩写（`VASWANI A`）。
- [ ] D2 超过 3 位作者取前 3 加 `et al`；3 位及以内全列。
- [ ] D3 中文作者用`，`分隔、超过 3 人用`等`。
- [ ] D4 文献类型标识正确（`[J]/[M]/[C]/[D]/[P]/[S]/[R]/[Z]`）。
- [ ] D5 期刊格式 `刊名, 年, 卷(期): 起-止`。
- [ ] D6 DOI 统一为 `DOI: 10.xxxx/...`，且没有编造（`uncertainty` 已声明不联网核验）。

## E. 一致性是否对得上（5 项）

- [ ] E1 `check.json.dangling` 为空，或每条都已由人确认（`error` 级必须处理）。
- [ ] E2 `check.json.uncited` 逐条确认：是漏引还是该删条目。
- [ ] E3 `missing_fields` 的 `detail` 逐条补齐（文章需作者/题名/年）。
- [ ] E4 `candidates_needing_citation` 至少过一遍：这些句子有断言却没有引用。
- [ ] E5 悬空编号在正文里**原样保留**（没有被删掉或擅自改成邻近编号）。

## F. 交付与结论（4 项）

- [ ] F1 六件产物齐全：`manuscript_revised.*`、`references_gbt7714.txt`、`references_deduped.bib`、`citation_map.json`、`check.json`、`result.json`。
- [ ] F2 `result.json.status` 与实际情况相符（`ok` / `partial` / `failed`；`partial` 不代表跑挂了）。
- [ ] F3 `result.json.uncertainty` 至少含两条恒定限制（不联网核验 DOI、引哪篇是学术判断）。
- [ ] F4 若要主张"比人工更好"：按 `docs/BASELINE_PROTOCOL.md` 跑过 `scripts/compare_baseline.py` 且 `gain_verified: true`；**没跑过就不要在交付说明里写增益**。
