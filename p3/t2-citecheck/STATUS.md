# STATUS · t2-citecheck

- 更新日期：2026-12-22
- 状态：**作者自检 + 独立盲验（R1/R2/R3 最终结论：通过）+ 包体预检均已完成；未提交（任何情况下不得由本包作者提交）**。
- 任务：`bohrium\status\TASK-T2-citecheck-2026-12-22.md` / TASK-P3-INDEX T2（优先级最高；历史得分 74.33，余 4 次机会，目标 ≥78–80）。

## 已完成

1. 包体：`bohrium\p3\t2-citecheck\`
   - `SKILL.md`（合法 YAML `name: citation-fact-check` + 单行 `description`、编号 `## Workflow`、6 条 `## Validation`、`## Failure modes`）
   - 脚本：`scripts/common.py`、`cite_prep.py`、`cite_verify.py`、`cite_check.py`、`cite_assemble.py`
   - 测试：`tests/selftest.py`
   - 说明：`README.md`、`SUBMISSION.md`、`references/verdict-rules.md`
   - 示例：`examples/demo/`（合成稿件 + sources.json + 调用说明；明确标注为示意）
   - `GITHUB_URL.txt`：指向计划发布路径 `.../p3/t2-citecheck`（需 lead 发布后生效；作者未动 `repo-sync\`）
2. 自检：`tests/selftest.py` → **28/28 checks passed，rc=0**。
   - 夹具：4 条 claims（C1 supported、C2 编造引用 `S404`、C3 页码错位 `[S2, p.1]` 实际 p.2、C4 unsupported），外加 sources.json 仅题录误读回归、`@key` 句末标点回归、claim severity 漂移注入。
   - 负向注入：C2 改判 supported、清空 C1 quote、把 supported quote 移到错误页码、删除 C2 finding、C2 claim severity 漂移，`cite_check.py` 均非零并点名 C1/C2（`supported_requires_real_evidence`、`quote_and_page_recomputable`、`claim_findings_complete`、`claim_verdict_consistent`）。
   - 变异测试：临时把 `SUPPORT_THRESHOLD=0.55`、`PARTIAL_THRESHOLD=0.30` 降为 0 后 C4 翻成 supported；R2 独立复验另证明把 `allow_file_path` 改回 True 或关闭 reported-page 判断会让作者自检变红（26/27、26/27），不是永绿。
3. 盲验修复记录（`bohrium\status\BLIND-T2-citecheck-2026-12-22.md`，含 R1 五节 + R2 复验）：
   - R1 阻断已修：sources.json 仅题录条目不再被当作容器 JSON 全文（`full_text_available=false` + `source_text_missing`/`not_verified`）；内联来源现带 container `path`/`sha256` provenance（metadata-only 仍无哈希、无全文）。
   - R1 `@S4.` 句末句号不再进入 citation key；`@T.1.` 等带点 key 保留。
   - R1 `cite_check` 盲区已修：supported quote 必须位于所报页码、空 evidence/source_found 非 True 被抓、删除 finding 由 `claim_findings_complete` 抓、跨页逐字引文不再误报、claim 级 verdict/issue/severity 必须与 findings 聚合一致；错误 quote_mismatch 标签也可被反查。
   - R2 残余已修：全题录输入 `result.status` 现为 `partial`（不再 ok）；claim severity 与 finding 一致（fabricated claim high）；`claim_verdict_consistent` 覆盖 claim 级漂移；inline 来源 path/SHA 已补。
4. 包体预检（作者计数，最终）：**16 文件，总 101,924 B，最大单文件 20,092 B（scripts/cite_prep.py）**；无二进制扩展名、无 `__pycache__`、无符号链接；≤50 文件 / ≤500 KB 单文件 / ≤2 MB 总量 / 纯文本全部通过。
5. 示例端到端：`examples/demo` 3 claims，supported=1，fabricated=1，page_mismatch=1；`cite_check` 9 检查 0 失败；`status=ok`。

## 待办 / 未完成

- [x] R3 快速复验已完成：独立盲验最终结论 **通过**（`bohrium\status\BLIND-T2-citecheck-2026-12-22.md` R3 节；28/28 rc=0、包体与当时 STATUS 一致；claim 级漂移与全题录 partial 均复验；R3 后仅 STATUS 文案变化，代码未变）。
- [ ] Lead 复核 + 包体预检确认；GitHub 发布与链接生效由 lead 在 `repo-sync\` 处理（作者未触碰 `repo-sync\`）。
- [ ] 提交：按用户指示 **一次都不要提交**；仅 lead 可通过 `tools\submit-locked.py` 操作。

## 已知边界

- 支持度是保守词面相似度 + 逐字引文匹配；同义改写、跨段综合、反讽需人工复核。
- 不联网核对 DOI 元数据/撤稿状态；仅依据输入材料文本。
- 来源只有题录/PDF 无文本层时只标 `not_verified`，不猜页码/原文。
- 复杂引用格式未识别时显式暴露为 `no_citation`；多引用聚合规则见 `references/verdict-rules.md`。
