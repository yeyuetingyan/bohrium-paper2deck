# Verdict and issue rules

本文件固定 `cite_verify.py` 的判定口径，方便复核与二次开发。

## 四态 verdict

| verdict | 含义 | 典型情形 |
|---|---|---|
| `supported` | 来源直接支持该论断 | 逐字引文在 cited page 命中且数字齐全；或保守词面支持度 ≥ 0.55 且数字齐全、页码一致 |
| `partially_supported` | 只部分支持或定位有瑕疵 | 引文在另一页；数字缺失；词面支持度 0.30–0.55；多引用中混合 supported/不支持 |
| `not_supported` | 来源存在但不支持 | 逐字引文找不到；词面支持度 < 0.30；引用与结论方向相反 |
| `not_verified` | 无法核验 | 引用键在来源库和参考文献表中都不存在；来源没有全文；没有引用标记 |

## issue_type

| issue_type | 触发条件 | 建议 severity |
|---|---|---|
| `none` | 无问题 | none |
| `fabricated_citation` | 引用键在资料库与稿件参考文献表中都找不到 | high |
| `page_mismatch` | 引文/最佳支撑句出现在另一页（`evidence.matched_page`） | medium |
| `quote_mismatch` | 给出的逐字引文在来源文本中找不到 | high |
| `numeric_missing` | claim 中数字/单位未出现在来源 | high |
| `weak_support` | 引用存在但词面支持度仅达到部分支持区间 | medium |
| `unsupported_claim` | 来源存在但词面支持度低于 0.30 | high |
| `source_text_missing` | 来源只有题录/摘要，或 PDF 无可用文本 | medium |
| `no_citation` | claim 没有任何引用标记 | medium |

## 不可越过的底线

1. 不凭标题、DOI 或“看起来像真的”补造来源全文、页码或引文。
2. `supported` 必须能指出实际来源文本中的句子与页码；`cite_check.py` 会重新在 `sources[].pages` 中查 quote。
3. 找不到来源时只写 `not_verified`，不要写成“可能支持”或省略该 finding。
4. 支持度是词面保守筛查；同义改写、跨段综合、反讽与领域语义需要人工复核，并在报告 `uncertainty` 中保留。
