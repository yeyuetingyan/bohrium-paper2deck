# 最小示例说明（example，合成数据）

输入：`input/case.json`、`input/task.md`、`input/paper.md`、`input/example_method.py`、`input/data.csv`（均为合成示例）。

调用（包根目录）：`python scripts/run_all.py --input examples/minimal/input --work /tmp/repro-demo/work --out /tmp/repro-demo/out`

示意输出（示例，不是正式案例结果）：`result.json` 含 `case_id=example-repro-minimal`、`阅读/解析结果`（参数与 expected accuracy=0.90）、`证据与边界`（来源哈希/定位）、`运行状态`（候选实际运行）、`comparison_table`（accuracy 0.91 在容差 0.05 内，`reproducible`）、`attribution`、`selection_basis` 与 `omissions`。实际字段以运行产物为准。
