# 去重键规则表（示例/可复用规则）

> 本文件是 litwatch 的规则说明与示例，不是任何正式案例的结果。

| 优先级 | 键 | 归一化规则 | 适用与合并动作 |
|---:|---|---|---|
| 1 | `doi` | 去 `https://doi.org/`、`doi:` 前缀、转小写、去空白 | 同 DOI 必合并；`10.` 前缀保留；无 DOI 才降级 |
| 2 | `arxiv_id` | 去 `arXiv:` 与 `.pdf`；保留版本号 `vN`，比较版本链时用 base id | 同 arXiv base id 合并；预印本版本保留原始 `vN` |
| 3 | `title_year_first_author` | 标题转小写、去标点/多余空白；年份取 `published/updated/imported` 首个可解析日期；一作取姓氏/名字去标点小写 | 前两键不可用时合并；避免标题相同但年份/作者不同的误并 |
| 4 | `related_doi` / `preprint_of` | 目标 DOI 归一化后与作品 DOI 比对 | 强制合并：预印本记录指向正式版 DOI 时并入同一作品 |
| 5 | 版本内容哈希 | `sha256(work_id|doi|arxiv_base|title_norm|published|updated|journal|version|status)` 前 20 位 | 同作品同内容的多来源记录合并为一个 version，保留全部 `source_records` |

## 合并与冲突约定

- 同一作品保留 `versions[]`：预印本（arXiv）与正式版（DOI + 期刊）并存时 `merge_relation=preprint_to_published`，不丢任一版本。
- 同一 DOI 标题不一致、或预印本/正式版日期不同 → 写入 `conflicts`，不静默覆盖。
- 缺作者/期刊/日期 → 写入 `missing_metadata` / `missing_date`，不补造。
- 重复运行：`delivered_alert_keys` 命中的 `alert_key` 进 `suppressed`，不二次推送。

## 示例（合成数据，非正式案例）

- `10.1000/examplepub` 与 `https://doi.org/10.1000/EXAMPLEPUB` → 同一 DOI，合并。
- `arXiv:2612.00001v1` 与 `2612.00001` → 同一 arXiv base id，版本链内按 `v1`/无版本比较。
- 标题 `"Example: A Study!"` 与 `"example a study"`、同年、同一作姓氏 → 合并候选。
