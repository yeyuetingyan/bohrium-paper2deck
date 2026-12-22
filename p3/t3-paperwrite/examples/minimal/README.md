# examples/minimal · T3 最小调用示例

> **示例，非正式案例结果。** 本目录只提供一组最小输入与调用方式；`sample_output.md` 是示意输出，不是平台正式案例结果。

## 输入

- `case.json` / `task.md`：任务与输出合同字段。
- `materials.json`：M1 可用全文（含 `n = 40; p = 0.01`）、M2 缺页；S1 引用（含 DOI 与 quote）。
- `plan.json`：Results 段落（C1 支持、C2 数字缺失未支持、C3/C4 缺页）、Figure 1/Table 1 图注编号与引用格式。

## 调用（在包根目录，临时目录自定）

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
$in="$env:TEMP\minimal-paper\input"; $work="$env:TEMP\minimal-paper\work"; $out="$env:TEMP\minimal-paper\out"
New-Item -ItemType Directory -Force $in,$work,$out | Out-Null
Copy-Item examples/minimal/case.json,examples/minimal/task.md,examples/minimal/materials.json,examples/minimal/plan.json $in
Copy-Item examples/minimal/plan.json $work
python -B scripts/pw_prep.py --input $in --work $work
python -B scripts/pw_draft.py --work $work
python -B scripts/pw_check.py --work $work
python -B scripts/pw_assemble.py --input $in --work $work --out $out
```

## 示意输出

见 `sample_output.md`：C1 supported；C2 红色未支持（`number_not_in_materials`）；C3/C4 为 `not_verified`/`missing_page`；`fact_consistency` 含 `n = 40`、`p = 0.01`、`25%` 与 DOI `10.0000/demo.s1` 的来源落点；`material_index` 显式列出 M1 支撑的 claims 与 M2 缺失。
