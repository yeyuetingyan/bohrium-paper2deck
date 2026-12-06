# rubric 对照表：每一分对应哪一处实现、哪一个可核验文件

题面（`/api/challenges/product-arena-03-429cc14d/content`）的五维 rubric 与本题六类动作，逐条落到实现与证据文件。

## 1. 实际效果 40 分

| 评分点 | 分值 | 题面要求（摘） | 实现 | 可核验文件 |
|---|---|---|---|---|
| 任务完成度 | 15 | 完成**引用插入**、编号更新、文献去重、格式转换、来源核验、一致性检查六类动作 | `--insert` 插入计划（机械落点）+ `renumber()` + `dedupe()` 三档判据 + `format_gbt7714()` + `check_entries()` 五类检查 | `manuscript_revised.*`、`references_gbt7714.txt`、`citation_map.json.insertions`、`check.json` |
| 结果正确性 | 15 | 每条引用落到真实可定位记录；元数据准确；正文论断与所引文献匹配 | 原号语义先固定（`old_index`+`aliases`）再重排；悬空引用只报不猜；合并留 `basis` | `citation_map.json.renumbered`、`check.json.issues`、`result.json.evidence` |
| 结果完整性 | 5 | 覆盖全部章节、全部引用点、全部文献条目 | 全稿正则扫描（`[n]`/`[n-m]`/`(Author, 2020)`/`\cite{}`），逐条比对入库条目 | `check.json.n_entries` / `n_cited` / `n_citations` |
| 结果可核验性 | 5 | 从成品回溯到原稿、文献库快照、每条引用的匹配依据、每步改动 | `evidence` 三类记录（renumber / dedupe / insert）+ `artifacts` 带 sha256 + `change_log` | `result.json.evidence`、`result.json.artifacts[*].sha256` |

## 2. 使用增益 25 分

| 评分点 | 分值 | 题面口径 | 本项目的做法 | 可核验文件 |
|---|---|---|---|---|
| 质量增益 | 15 | 同稿件、同文献库、同目标规范下比基础 Agent 更好 | 差异点在**确定性**：编号映射、去重判据、GB/T 格式全部可复算（基础 Agent 每次结果不同） | `METHOD.md` 第 3 节、`tests/selftest.py` |
| 效率增益 | 5 | 人工修改量、逐条核对量、返工轮次下降 | 一次调用出六件产物；`--insert` 把"机械落点"从人手里拿走，只留"引不引/引哪篇"这一个判断 | `docs/WORKFLOW.md` 第 4 节（只剩三处人工确认） |
| 增益可验证性 | 5 | 公平对照证明改善 | **预先登记判定规则**的对照协议 + 可复算脚本；缺真值时明确返回 `gain_verified:false`，不自我认证 | `docs/BASELINE_PROTOCOL.md`、`scripts/compare_baseline.py`、`tests/example_truth.json` |

## 3. 创新增益 15 分

| 评分点 | 分值 | 题面口径 | 本项目 | 证据 |
|---|---|---|---|---|
| 新增能力 | 5 | 基础 Agent 或现有工具不具备/难稳定实现 | **原号语义固定后再重排**（`aliases` 承载被合并条目的旧号）+ **悬空引用零猜测** + **锚点唯一性校验**的插入 | `scripts/citekit.py` `renumber()`、`scripts/run_cite.py` `apply_insertions()` |
| 方法改进 | 5 | 匹配策略、去重判据、重排算法、格式映射有实质改进 | 去重三档（DOI → 题名≥0.90 且同年 → 首作者+年），拒绝"同名作者即同一文献"；每条合并写 `basis` | `SKILL.md` 规则 3、`citation_map.json.merged` |
| 创新证据 | 5 | 证明创新点相对已有方案的边界与价值 | `METHOD.md` 四方案边界表（Zotero / bibtex-tidy / pandoc-citeproc / 投稿预检），逐项写"它擅长什么、缺什么" | `METHOD.md`「与已有方案的边界」 |

## 4. 可靠体验 10 分

| 评分点 | 分值 | 本项目 | 证据 |
|---|---|---|---|
| 调用与易用性 | 3 | 两种调用形态（`--case` / 显式路径）；字段名容错匹配；`SKILL.md` 给出最小示例与预期输出 | `SKILL.md`、`docs/WORKFLOW.md` |
| 运行稳定性 | 4 | 纯标准库、无网络、无随机；同一输入两次运行产物逐字节相同；33 项自检 | `tests/selftest.py`、`tests/selftest-report.json` |
| 异常处理 | 3 | 材料层 6 类 / 解析层 5 类 / 判定层 5 类 / 输出层 3 类，逐条给处置；降级写 `status=failed` 而不抛栈 | `docs/ERROR_HANDLING.md`、自检的三条降级断言 |

## 5. 生态贡献 10 分 + GitHub 5 分

| 评分点 | 分值 | 本项目 | 证据 |
|---|---|---|---|
| 文档完整性 | 3 | 方法说明 + 工作流 + 异常处理 + 对照协议 + 自检报告，五件齐 | `METHOD.md`、`docs/*` |
| 资源可复用性 | 4 | 模板 3 件（BibTeX 条目、去重裁决记录、GB/T 7714 速查）、两个 JSON Schema、对照脚本 | `templates/*`、`schema/*`、`scripts/compare_baseline.py` |
| 分享推广价值 | 3 | 离线、零依赖、可进 CI；对"中文 GB/T 7714 + 正文一致性"这一 pandoc 覆盖不到的空档有直接价值 | `METHOD.md`「与已有方案的边界」 |
| GitHub 链接 | +5 | 仓库根 + `GITHUB_URL.txt` | `GITHUB_URL.txt` |
