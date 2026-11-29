# 参数表模板（`params.tsv`）

制表符分隔，**表头必须一行不改**：

```
name	value	unit	source
```

## 填法

- `name` 用配置里的点号路径（`model.hidden_dim`），不要自创层级；
- `value` 逐字取自材料（`3.0e-05` 不要写成 `3e-5`，`true` 不要写成 `yes`）；
- `unit` 只在材料明确给出时填（`token`、`GiB`、`s`），没有就留空；
- `source` 一律「文件:行号」，例如 `configs/sparse.yaml:10`；同一参数出现在多处时写主要来源，冲突另记。

## 示例

```
name	value	unit	source
model.hidden_dim	768		configs/sparse.yaml:4
model.max_seq_len	512	token	configs/sparse.yaml:8
sparse.window_size	64	token	configs/sparse.yaml:10
train.learning_rate	3.0e-05		configs/sparse.yaml:15
train.batch_size	64		train.log:6
seed	1234		train.log:6
eval.metrics	[recall@20, ndcg@10]		configs/sparse.yaml:28
```

## 三个常见错法

| 错法 | 后果 |
|---|---|
| 把 `source` 写成 `配置文件` | `param_source_missing`，无法复核 |
| 材料里没有的参数按经验补一行 | `param_value_not_in_material`，且污染正文 |
| 同名参数只留一个值、不提冲突 | `conflict_unreported`，作者事后才发现 |

## 覆盖要求

`method_prep.py` 产出的 `param_candidates.tsv` 是配置里出现的全部候选。参数表可以省略一部分，但**每一行的省略都要在 `gaps.json` 或 `review.md` 里说明理由**，否则判 `param_candidates_uncovered`。
