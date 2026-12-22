# examples/minimal · T2 最小调用示例

> **示例，非正式案例结果。** 本目录只提供一组最小输入与调用方式；`sample_output.md` 是示意输出，不是平台正式案例结果。

## 输入

- `case.json` / `task.md`：任务与输出合同字段。
- `manuscript.md`：3 条 claims（C1 支持、C2 编造引用、C3 页码错位）。
- `sources.json`：S1（1 页全文）与 S2（2 页全文）。

## 调用（在包根目录，临时目录自定）

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
$in="$env:TEMP\minimal-cite\input"; $work="$env:TEMP\minimal-cite\work"; $out="$env:TEMP\minimal-cite\out"
New-Item -ItemType Directory -Force $in,$work,$out | Out-Null
Copy-Item examples/minimal/case.json,examples/minimal/task.md,examples/minimal/manuscript.md,examples/minimal/sources.json $in
python -B scripts/cite_prep.py --input $in --work $work
python -B scripts/cite_verify.py --work $work
python -B scripts/cite_check.py --work $work
python -B scripts/cite_assemble.py --input $in --work $work --out $out
```

## 示意输出

见 `sample_output.md`：C1 `supported`、C2 `fabricated_citation`（`citation_exists=false`）、C3 `page_mismatch`（cited p.1 / matched p.2），并输出六类问题计数与 `itemized_checklist`。
