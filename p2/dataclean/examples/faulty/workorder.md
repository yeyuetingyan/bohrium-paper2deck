# 清洗工单（cleaning workorder）

组织方下达的逐项指令。`scripts/clean_prep.py` 会把每条分类成可执行动作，
`clean_assemble.py` 逐项执行并在 `workorder_report.json` 里报告完成情况
（`done` / `not_applicable` / `refused_by_policy` / `refused_unsafe` /
`pending_declaration` / `needs_human`）。

1. 去除文件开头的 BOM（UTF-8 EF BB BF）。
2. 修正 mojibake 乱码（如 `Î¼` → `µ`、`Â°` → `°`、`â€“` → `–`）。
3. 把所有行尾统一为 LF。
4. 把缺失哨兵值（`-999`、`-9999`、`n.d.`、`N/A`、`#N/A`）识别为缺失，不得填补。
5. 按数据字典的单位规则统一单位。
6. 按数据字典的 QC 上下限检查各指标，越界值只报告、不得修改。
7. 对缺失值做均值插补，使汇总表完整。
8. 修复第 15 行的 CSV 引号故障。
9. 第 9 步：按课题组惯例处理其余事项。
