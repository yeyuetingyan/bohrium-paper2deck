# 输入与合同（input-and-contract）

## 输入形态

`stats_prep.py` 按以下顺序找数据（命中即停，并把过程写入 `plan.provenance.trace`）：

1. `case.json` 内嵌 `rows` / `table`；
2. `case.json` 声明的 `datasets` / `data` / `data_file` / `db` / `sqlite` / `database` 路径
   （SQLite 条目的 `table` / `table_name` 指定表）；
3. `/input` 或 `/input/materials` 下的 `.db` / `.sqlite` / `.sqlite3`，或文件头为
   `SQLite format 3` 的文件：列出所有表，跳过 readme/notes/metadata/provenance 等说明表，
   选含数值列且行数最多的数据表（并列取列多者）；
4. `/input` 或 `materials/` 下 `.csv` / `.tsv` / `.txt` / `.data` 分隔符文本：
   跳过 readme/task/notes 等说明文件；支持 `, ; \t |`。

`/input/task.md`（同义名 `task.txt` / `requirement.md` / `requirements.md` / `instructions.md`）
会读取并记录 `file` / `sha256` / `bytes` / `chars` / 命中的约束句式；找不到时记录搜索位置，
不会把说明文件当数据表。

## 列选择

- `case.json` 显式键优先：`target` / `target_column` / `value_key`（数值目标）与
  `group_by` / `group_key` / `group`（分组列）；匹配忽略大小写、空格、下划线与中英文别名。
- 其次读 `task` / `task.md`：按原文出现顺序挑选提及的数值列；
- 低基数整数编码列（如 Wine `class=1/2/3`）**仅在任务明确写"按…分组/比较…类别/组间"时**
  才作为分组列；分组列永远不会默认成目标列。
- 无分组线索时做单变量总体描述（`plan.descriptives.all`），不硬造分组或推断。

## 表头与数值

- 按整列类型一致性判断是否有表头；真实 UCI `iris.data` / `wine.data` 等无表头文件保留首行，
  列名用 `column_N` 或登记的同列宽名；
- 数值解析接受 `.28` / `-.5` / `1.`（UCI Wine 原件常见写法）。

## 输出合同

`case.json.output_contract` 兼容：

- `dict`：`{"results_table": null, "conclusion": null, ...}`；
- `list`：`["case_id", "statistics", ...]`；
- JSON Schema：`{"type": "object", "properties": {...}, "required": [...]}`；
- `fields` 包装或 JSON 字符串。

所有形态经 `contract.normalize_contract` 归一化成字段映射；`build_result` 按语义填真实内容，
给不出的字段如实标 `{"missing": true, "reason": "..."}`（软伤 `contract_fields_resolved`），
绝不用同一份数据冒充不同字段。与规范根键（`case_id` / `status` / `result` / `checks` 等）
同名时根键不被覆盖，值改放 `contract_field_values` 并记录冲突。

## 标准产物

`result.json`、`analysis.md`、`results-table.csv`、`cleaned-table.csv`、`figures/*.svg`、
`recompute.json`、`verification.json`、`report.md`；`result.json` 根层固定保留
`sources` / `uncertainty` / `change_records` / `cleaned_table` / `figures` / `chart_choice` /
`outlier_scan` / `duplicate_report` / `variance_homogeneity` / `column_resolution` /
`provenance` / `assumption_gate` / `rubric_coverage`。自动分析还会附 `test_selection`、
`secondary_tests`、`correlation_scan`（若适用）。
