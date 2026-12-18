# examples/minimal — 最小可跑示例（示意输出，非正式案例结果）

> 这里的输入与输出都是**自检合成样例**（与 `examples/example_paper.json` 同源的合成数据），
> **不是任何固定案例的答案**，也不是真实论文结论。

## 有什么

| 文件 | 是什么 |
|---|---|
| `plan.json` | 输入：6 页纯文本计划（cover → question → method → result → limitation → closing），不需要模板/PDF |
| `run_example.py` | 一键运行：`validate_narrative` → `build_deck`（无模板，走内置版式）→ `check_deck` → `scan_placeholders` |
| `sample_output.json` | 本机实跑得到的**示意输出**（`minimal_output.json` 的副本），标明为示例 |

## 怎么跑

```bash
python examples/minimal/run_example.py --out D:/tmp/ppt2-minimal
# 或：python examples/minimal/run_example.py --plan examples/minimal/plan.json --out ...
```

输出目录里会有：`presentation.pptx`、`narrative_check.json`、`check.json`、
`placeholder_scan.json`、`minimal_output.json`（与 `sample_output.json` 同形）。
不给 `--out` 时写到系统临时目录，路径打印在 `stderr`（`OUT_DIR=...`）。

## 实跑读数（对应 `sample_output.json`）

- 4 步全 `rc=0`：`validate_narrative` pass（errors 0 / warnings 0）、`build_deck` ok
  （`mode=builtin_layouts`、6 页）、`check_deck` pass（errors 0 / warnings 0）、
  `scan_placeholders` pass（hit_count 0，扫了 55 段文本）。
- `presentation.pptx` 44,019 B（本机一次实跑；不同库版本可能略有出入）。
- `build_deck` 的 warning「未提供模板，使用内置版式」是**如实声明**——本示例故意不带模板。

## 能证明什么、不能证明什么

- 能：接口与调用方式（一组输入 + 调用命令 + 示意输出）；计划能落成可打开、可编辑的 pptx；
  版面体检、残留占位符扫描在干净输入上全绿。
- 能（负向）：往 `plan.json` 的任意一句里塞一个 `TODO` 再跑同一命令，
  `scan_placeholders` 一步 `rc=1`、示例 `status=failed` —— `tests/selftest.py` 的
  `example.minimal_clean_vs_todo` 断言钉住这一对。
- 不能：本示例**不**跑模板解剖/就地编辑/引文与数字溯源/母版血缘/导出渲染/`result.json` 组装，
  也没有证据映射（`evidence`）——完整链路见 `tests/e2e.py`、`examples/example_plan.json`
  与 `SKILL.md` 的 9 步 Workflow。
- 缺 `python-pptx` 时 `build_deck` 返回 `rc=3` / `status=not_available`，本示例同样以 3 退出、
  `minimal_output.json` 写 `not_available` —— **不假装生成了一份 deck**。
