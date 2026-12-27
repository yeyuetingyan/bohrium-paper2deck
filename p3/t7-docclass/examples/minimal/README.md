# 最小示例说明（example，合成数据）

输入：`input/case.json`、`input/task.md`、`input/catalog.json`、`input/files/example_paper.txt`。

调用（在包根目录）：

```bash
python scripts/run_all.py --input examples/minimal/input --work /tmp/docclass-demo/work --out /tmp/docclass-demo/out
```

示意输出（示例，不是正式案例结果）：`result.json` 含 `case_id=example-docclass-minimal`、`status=ok`、`资料结果.文件清单` 1 项、`操作证据.变更` 1 条、`library/综述/example-author-2026-...txt` 副本与 `rollback.json`；`selection_basis.candidates` 给出归类与筛选依据；`omissions` 明确仅本地输入、未访问外部来源。实际字段以运行产物为准。
