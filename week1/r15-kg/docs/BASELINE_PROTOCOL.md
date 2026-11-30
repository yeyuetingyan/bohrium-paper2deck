# 对照基线口径（先登记，后跑，事后不改）

本文件是**登记表**：口径在跑对照之前写死，跑完只许照着念，不许回头挑口径。
配套脚本：`scripts/compare_baseline.py`（复算与判定）、`bench/run_matrix.py`（跑两臂）。

## 1. 三条硬约束

| 约束 | 内容 |
|---|---|
| 同输入 | 两臂用**同一份语料**（`examples/make_sample_corpus.py` 生成的 `corpus/case.json`，两篇材料同一版本） |
| 同版本 | 两臂用**同一版脚本**（同一份 `kg_prep.py` / `kg_assemble.py` / `answer_contract.py`）与**同一批合并裁决**（`examples/example_merges.json`） |
| 同判据 | 两臂的分数只取自 `check.json.metrics` 与 `verification.json` 的 10 项核验，**不取自述、不取文章字数** |

## 2. 两个臂

| 臂 | 做法 | 代表什么 |
|---|---|---|
| A `skill` | 用 `examples/` 的实体/关系（关系名在 `references/relation_vocab.json` 内、`quote` 逐字来自材料、条件与冲突照实记录） | 本 Skill 的交付方式 |
| B `baseline` | 同一份 prep 候选，但关系由脚本敷衍生成：关系名写成词表外的 `related_to`、`quote` 掏空、`conditions` 全丢 | "抽完就交"的常见失败 |

## 3. 指标方向（预先登记）

| 越高越好 | 越低越好 |
|---|---|
| `relation_vocab_rate`（关系名命中受控词表的比例） | `issues_high` |
| `evidence_verified_rate`（引文能回原文逐字找到的比例） | `issues_medium` |
| `conditions_kept_rate`（关系条件被保留的比例） | |
| `merge_addressed`（已裁决的合并候选数） | |
| `queries_with_results` / `queries_with_evidence` | |

**刻意不当作主指标**：`entity_count` / `relation_count`（条数多不代表对；B 那侧反而条数更多）。

## 4. 判定规则

1. 任一主指标变差 → `no_gain`；
2. A 交付 `complete` 且 B 非 `complete`，且有主指标严格更高 → `gain_verified`；
3. 主指标严格更高的项数 ≥3 → `gain_verified`；
4. `compare_baseline.py` **不给 `--truth` 就拒绝自证增益**（退出码 1），因为自评不算证据。

## 5. 判负也记

判定为 `no_gain` 时同样把 `bench/result.json` 留在包里——**失败记录和成功记录一样是证据**，
不许只留赢的那次。

## 6. 复算方法

```bash
python bench/run_matrix.py --out bench/runs --json bench/result.json
python scripts/compare_baseline.py bench/runs/A bench/runs/B \
       --json bench/compare.json --truth examples/example_case.json
```

`bench/runs/` 与 `bench/compare.json` 的内容都能由上面两条命令重新生成；
把这两个目录删掉也不会丢证据。

## 7. 限制（也登记下来）

- 样例语料是两篇合成论文（`synth-damp-heat-2papers`），**不代表全部论文类型**；
- 语义级判断（断言是否真被原文支持、方法归类是否恰当）不在自动核验范围内，需人工复核；
- 本对照只覆盖"用不用受控词表、引文是否可回查、条件是否保留"这三件事，不覆盖其他维度。
