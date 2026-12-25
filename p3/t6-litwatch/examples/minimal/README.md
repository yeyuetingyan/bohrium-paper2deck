# examples/minimal —— 示例数据（非官方题目材料）

本目录是 **litwatch 的最小示例夹具**，用于本地跑通与阅读产物形态。  
**明确声明：这里的记录、订阅、快照与输出都是示例/合成数据，不是平台题目材料，也不代表任何真实文献数据库的检索结果。**

## 文件

- `input/task.md`、`input/case.json`、`input/subscription.json`
- `input/records.json`：3 条示例记录（1 条新增、1 条预印本→发表、1 条窗外）
- `input/prior_snapshot.json`：上一窗口快照（无已投递提醒）

## 本地运行

```bash
python scripts/lw_prep.py --input examples/minimal/input --work /tmp/lw-mini/work
python scripts/lw_scan.py --work /tmp/lw-mini/work
python scripts/lw_check.py --work /tmp/lw-mini/work
python scripts/lw_assemble.py --input examples/minimal/input --work /tmp/lw-mini/work --out /tmp/lw-mini/out
python scripts/lw_replay.py --input examples/minimal/input --work /tmp/lw-mini/work --out /tmp/lw-mini/out
```

预期：`lw_check.py` 输出 14 项全通过；`result.json.status=partial`（跨窗预印本/发表日差异记录在 `conflicts`，不是失败）；`new_items.json` 列出窗口内示例新增；窗外记录进 `excluded`；预印本→正式发表进入 `updates`（`merge_relation=preprint_to_published`）。
