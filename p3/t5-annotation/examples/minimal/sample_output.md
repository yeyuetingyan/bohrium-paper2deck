# 示例输出（示例，非正式案例结果）

> **示例，非正式案例结果**。以下为 `examples/minimal` 合成输入按流程实跑的字段摘录，不是平台固定案例结果。

- `case_id`: `minimal-annotation-demo`
- `status`: `ok`
- `checks`: 18/18 pass（17 硬 + 1 软）
- `result`: `files=2`、`readable_files=2`、`directories=2`、`all_input_files=8`、`skipped_files=6`、`version_groups=1`、`version_diffs=1`、`annotations=6`、`entries=2`、`links=1`（`links_basis_ok=1`）、`conflicts=0`、`duplicates=2`、`missing=0`、`closed_loop_steps=4`
- `annotation_types`: `{"highlight":3,"underline":1,"margin":1,"handwriting":1,"other":0}`
- 批注（节选）：
  - `A1`：`materials/article.md` page 1，`highlight`/yellow，`"Perovskite solar cells have reached 25% efficiency in small-area devices."`，`anchor_ok=true`
  - `A2`：page 2，`underline`/blue，方法条件，`anchor_ok=true`
  - `A3`：page 2，`highlight`/green，核心结果（82% vs 35%），`anchor_ok=true`
  - `A4`：page 3，`margin`/gray，作者推断 + 户外验证空白，`anchor_ok=true`
  - `A5`：page 3，`handwriting`/red，协议不统一，`anchor_ok=true`
  - `A6`：与 A3 同页逐字重复，输出重复记录 `DUP1`（`A3/A6`），不静默合并
- 重复文件与版本：`article.md` 与 `article_copy.md` 同 sha256，输出 `AUTO_F1`/file_duplicate 组；版本组 `article` 含 `versions[]`（sha/大小/mtime/行数/段数）与 `identical_copy` diff
- 目录/元数据：`directory_tree` 根 `depth=0`、`materials/` `depth=1`、`materials/article.md` `depth=2`；每文件带 `permission/source/metadata/mtime_utc`
- 知识条目（节选）：
  - `K1` title=`小面积钙钛矿效率与封装稳定性`，status=`supported`；C1 证据 A1（page 1），C2 证据 A2/A3（page 2），全部 `quote_verified=true`
  - `K2` title=`测试协议与户外验证空白`，status=`inference`；C3 证据 A4/A5（page 3）
- 关联：`L1 K1 -> K2`，`basis=shared_topic`（共享 `stability`），`basis_ok=true`，证据 A4；`an_search.py --query "encapsulation 82%"` 命中 `K1`
- 闭环与操作记录：`closed_loop` 四步（annotation_extraction/note_structuring/knowledge_linking/indexing）；`operation_log.json` 四阶段 `extract/structure/check/assemble`、`skipped=6`、`failures=0`、`conflicts=0`、`recoveries=4`、replay 记录含 4 阶段与 7 个确定性输出哈希；`an_replay.py` rc=0
- 输出文件（8）：`result.json`、`knowledge_entries.json`、`knowledge_entries.csv`、`annotations.csv`、`search_index.json`、`library_manifest.json`、`operation_log.json`、`report.md`
