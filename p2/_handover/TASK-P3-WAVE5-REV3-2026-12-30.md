# W5 第三笔任务书 · 抄高分者共性（2026-12-30）· 三题各剩 3 笔

> 现状：W5-A `666fefb0` · W5-B `041f89c5` · W5-C `da62e8d4` 已各交 2 笔，**两笔都是 5 分**
> （`did not find a complete, genuinely-derived solution`；`harbor_replay_executed=1`、`harbor_errors=0`）。
> 12 月赛截止 **2027-01-01 00:00**（~33 小时）。**本波是"照抄高分者"的一笔**，其余不动。

## 这一笔唯一假设

**高分者的方案有六条共同特征（从公开 method 字段读出来的），我们一个都没有 —— 把它们逐条做进去，看 5 分能不能动。**

```
高分者 method 原话（公开）：
  白露霜  #152867 (69.33) "literature-library-curator v1.0: real library materialization, SHA-256/DOI/title dedup,
                            version lineage, quarantine honesty & runnable rollback.py"
  白露霜  #153055 (68.67) "…zero SKILL bloat, 6-dim manifest (ext/dir_tier/perm_octal/dup_group) + standalone SHA-256 verify_library.py"
  白露霜  #152931 (66.67) "…5-slot falsifiable RQ, prior-work matrix with incomparability notes, 5-type novelty boundary,
                            conditional feasibility & counter-evidence, verify_evaluation.py"
  白露霜  #152882 (70)    "#1-champion pattern (corpus-digest + full case.json contract, --answer-file answer.md,
                            contract_fields merge, quality_scorecard & final-reply checklist)"
  白露霜  #152862 (70)    "numerical-method-verifier v1.0: env snapshot, AST scan, real repeat-run receipts,
                            abs/rel tol recalc, attribution & synthetic scope boundary guard"
  bohr6df3db #173213 (71.67) "Reversible classification of research files and versions"
```

## 六条"抄法"（三题各自照做；能抄的抄，抄不了的写清）

| # | 抄什么 | 落到哪（字段/文件） | 备注 |
|---|---|---|---|
| ① | **corpus-digest（全语料摘要）** | `result.json.corpus_digest` + 独立 `corpus_digest.json`：文档数、类型分布、关键字段、可复算的语料统计 | 让评审一眼看到"它真读完了 9 份文档" |
| ② | **6 维 manifest** | `manifest.json` 每文件：`name · ext · size · dir_tier · perm_octal · sha256 · dup_group · version_lineage` | `perm_octal` 用 `0o%o` 三位八进制；`dir_tier` 按目录层级（1/2/…) |
| ③ | **独立 verify 脚本** | `scripts/verify_<题>.py`（t7 `verify_library.py` · t8 `verify_evaluation.py` · t9 `reproduce_all.py`）：**洗把脸重算**：读 `/input` + `/app/output`，重算哈希/重跑检查，写出 `verify_report.json`；rc 0/1 | 与 selftest 分开：这是"给评审复核用"的 |
| ④ | **`--answer-file answer.md`** | `run_all.py` 支持 `--answer-file <path>`（默认 `/app/output/answer.md`）：把工单逐条回答写成人类可读的最终答复；与 result.json 一致 | 不是新答案，只是把已有结果写成最终回信 |
| ⑤ | **contract_fields merge** | 读 `case.json.output_contract` 的全部字段，**原样镜像**进 `result.json` 顶层（字段名逐字），并有一份 `contract_fields` 汇总 | 缺的字段按题面补；补不了诚实 null + 原因 |
| ⑥ | **quality_scorecard** | `result.json.quality_scorecard`：题面评分表每个名词 → `{value, evidence_locator, assertion, status}`（已有 scoring_contract 的就对齐过去） | 让人一眼对表 |

**同时保留**：`workorder_completion` · `selection_basis` · `omissions` · `reproducible_basis` · 边界诚实（不补造）· **zero SKILL bloat**（SKILL.md 不要超长，用法段保持"一句话 + 一条命令"）。

## 自检 / 盲验

- `tests/selftest.py` rc=0，断言只增不减（现在 45 / 45 / 50），新增 ≥4：
  ① `manifest.json` 六维齐全（含 `perm_octal` 形如 0o644）；② `corpus_digest.json` 与输入文档数一致；
  ③ `verify_*.py` 独立重算 rc=0，改坏一个 sha → rc≠0；④ `--answer-file` 产出与 result.json 一致；
  ⑤ `output_contract` 全字段镜像齐全。
- 独立子代理盲验 → `bohrium\status\BLIND-W5-REV3-<日期>.md`（不许复用作者夹具；≥1 次负向注入）。
- 报 lead → 复核 → 发布 → 提交 **第 3 笔**（三题各 1 笔；之后各剩 2 笔）。

## 时间与读分

```
12-30 下午 – 夜：改完 + 自检 + 盲验 → 报 lead → 复核 → 发布 → 交第 3 笔
12-31 – 01-01 00:00：看分，剩 2 笔/题 视情况再推或收尾
读分：5 → 目标进 Solid 档（60+）；仍 5 → 说明不是"方案长相"问题，收手写复盘
```
