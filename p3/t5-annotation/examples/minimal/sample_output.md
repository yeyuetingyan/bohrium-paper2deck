# 示例输出（示例，非正式案例结果）

> **示例，非正式案例结果**。以下为 `examples/minimal` 合成输入按流程实跑的字段摘录，不是平台固定案例结果。

- `case_id`: `minimal-annotation-demo`
- `status`: `ok`
- `checks`: 13/13 pass
- `result`: `files=2`、`readable_files=2`、`annotations=6`、`entries=2`、`links=1`、`conflicts=0`、`duplicates=2`、`missing=0`
- `annotation_types`: `{"highlight":3,"underline":1,"margin":1,"handwriting":1,"other":0}`
- 批注（节选）：
  - `A1`：`materials/article.md` page 1，`highlight`/yellow，`"Perovskite solar cells have reached 25% efficiency in small-area devices."`，`anchor_ok=true`
  - `A2`：page 2，`underline`/blue，方法条件，`anchor_ok=true`
  - `A3`：page 2，`highlight`/green，核心结果（82% vs 35%），`anchor_ok=true`
  - `A4`：page 3，`margin`/gray，作者推断 + 户外验证空白，`anchor_ok=true`
  - `A5`：page 3，`handwriting`/red，协议不统一，`anchor_ok=true`
  - `A6`：与 A3 同页逐字重复，输出重复记录 `DUP1`（`A3/A6`），不静默合并
- 重复文件：`article.md` 与 `article_copy.md` 同 sha256，输出 `AUTO_F1`/file_duplicate 组
- 知识条目（节选）：
  - `K1` title=`小面积钙钛矿效率与封装稳定性`，status=`supported`；C1 证据 A1（page 1），C2 证据 A2/A3（page 2），全部 `quote_verified=true`
  - `K2` title=`测试协议与户外验证空白`，status=`inference`；C3 证据 A4/A5（page 3）
- 关联：`L1 K1 -> K2`，`basis=shared_annotation`，证据 A4；`an_search.py --query "encapsulation 82%"` 命中 `K1`
- 输出文件：`result.json`、`knowledge_entries.json`、`knowledge_entries.csv`、`annotations.csv`、`search_index.json`、`report.md`
