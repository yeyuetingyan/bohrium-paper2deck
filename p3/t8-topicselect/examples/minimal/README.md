# 最小示例说明（example，合成数据）

输入：`input/case.json`、`input/task.md`、`input/literature.json`（合成示例文献记录）。

调用（包根目录）：`python scripts/run_all.py --input examples/minimal/input --work /tmp/topic-demo/work --out /tmp/topic-demo/out`

示意输出（示例，不是正式案例结果）：`result.json` 含 `case_id=example-topicselect-minimal`、`研究产物`（问题定义/已有工作比较/创新点识别/可行性判断）、`证据矩阵` 1 条带 locator 的记录、`不确定性` 中列出缺失的问题要素与可行性前提，以及 `selection_basis`/`omissions`。实际字段以运行产物为准。
