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

## 表头、编码与数值边界

- **编码**：读分隔符文本先按 BOM（UTF-8 / UTF-32 / UTF-16）、无 BOM 的 UTF-16 NUL 分布、
  严格 UTF-8、严格 GB18030（覆盖 GBK/GB2312）、Big5、cp1252 顺序探测；记录
  `data.encoding` / `encoding_reason` / `provenance.encoding` / 合同 `data_format.encoding`，
  非 UTF-8 会进 `uncertainties`，不清空原始字节 sha256。
- **分隔符**：对 `,` `;` `\t` `|` 按引号规则切分后比较每行列数一致性与主列数，
  不只看字符总出现次数（避免把分号文件里的逗号小数当分隔符）；`delimiter` 写入
  `notation` 与 `data_format`。
- **表头**：按整列类型一致性判断是否有表头；真实 UCI `iris.data` / `wine.data` 等无表头文件保留首行，
  列名用 `column_N` 或登记的同列宽名。**多表头**（标题/单位行 + 列名行）在有 ≥2 个开头非数值行
  且后续含数值数据时，选非空格子最多的开头行作列名，前面行写入 `preamble_text`，不当作数据；
  **重复列名**稳定去重为 `value` / `value_2` …，所有列都保留、不静默覆盖，记录在
  `notation.duplicate_columns` / `data_format.duplicate_columns` / `uncertainties`。
- **数值脏值**：`statkit.num_info` 支持 `.28`/`-.5`/`1.`（UCI Wine 原件）、千分位逗号
  （`1,234.5` / `1,234,567`）、逗号小数（`12,5` / `0,125`）、欧洲写法（`1.234,5`）、
  值内单位/百分号（`12 mg` / `12,5 mg` / `12.5mg/dL` / `12%`）、前置货币与括号负数。
  点与逗号同时出现时最后出现者为小数点；单逗号且恰有 3 位小数按千分位（保留旧 `1,234 -> 1234` 语义），
  单逗号且整数部分为 0 时按小数（`0,125 -> 0.125`）；其余单逗号按小数。含数字残余（如日期
  `2024-01-01`）不误判为数值。
- **值内单位**：扫描列值后缀得到的单位记入 `provenance.units_from_values`；只在该列单位唯一时
  以 `unit_status=declared_in_values` 报出，同一列多单位则 `mixed_in_values` 并保留计数，
  不擅自归一；`cleaned-table.csv` 仍保留原始字符串。
- **日期/时间分组与索引宽表**：`date` / `datetime` / `time` / `timestamp` / `日期` / `时间` 等列名
  可作为分组键；自动选目标时避开 `id` / `index` / `rowid` 等索引列（显式 `value_key` 仍照用），
  多列宽表保留全部列，统计量只使用选定分组/目标列并由原始数据复算。
- **既有分支**：SQLite、无表头、`.data`/`.tsv` 等既有输入路径与上述解析共用同一 `statkit.num_info`
  和编码/表头逻辑；SQLite BLOB 文本也按同一解码器读出，不因脏文本格式而跳过统计。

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
