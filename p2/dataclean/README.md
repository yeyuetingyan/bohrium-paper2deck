# paper-data-clean

把文献抽取记录、或**已发表汇总表的转写件**清洗成可统计、可追溯的数据表。

一句话：**原始值永不改动，不敢确认的一律不猜，故障只报告不静默修复。**

## 它做什么

| 步骤 | 脚本 | 产物 |
|---|---|---|
| 1 预处理（确定性） | `scripts/clean_prep.py` | `plan.json`（列映射 / 单位 / 问题 / 重复候选 / 现场材料摘要 / `wide_projection`）、`rows.json`（带物理行号与 `wide` 谱系）、`faults.json`（存储编码取证）、`issues.md`；宽表时另写 `wide_table.json` 原表快照 |
| 2 裁决（Agent） | 写 `work/decisions.json` | 区间取值、合并、单位覆盖、**存储故障修复声明** |
| 3 清洗 + 核验（确定性） | `scripts/clean_assemble.py` | `clean.csv`、`clean.json`、`change_log.json`、`pending.json`、`report.md`、`faults.json`、`workorder_report.json`、`result.json`、`verification.json`；宽表时附带 `wide_table.json` |
| 4 独立复核（可选） | `scripts/check_result.py` | 只读最终输出目录，复核 21 项一致性/可追溯性并返回 rc |

## 现场材料（运行时才出现，字段名不固定）

| 材料 | 候选键 | 读法 |
|---|---|---|
| 数据字典 | `dictionary` / `data_dictionary` / `codebook` / `schema` … | JSON（dict-of-dicts / list-of-dicts / 包装对象）或 markdown / CSV 表格；列名按同义词匹配（`metric`/`指标`、`allowed_units`/`允许单位`、`qc_min`/`下限`…），`allowed_units` 支持逗号/分号/`V / mV` |
| 清洗工单 | `workorder` / `cleaning_workorder` / `work_order` / `cleaning_plan` … | 列表 / `items` / 编号行 / bullet / `- [ ]` / 带 `action` 列的表格 |
| 输出契约 | `output_contract` / `outputContract` / `required_fields` / `result_contract` / `deliverables` … | 字段名列表 / list-of-dicts（`name`/`field`/`key`）/ `{字段: 说明}` / JSON Schema（`properties`+`required`）/ 逗号串；显式 `null` 视为未声明 |

输入表可以来自 `case.json` 顶层（`table`/`raw_bytes_b64`/`rows`，或 `data`/`table` 路径字符串，
也可 `table` 为对象数组）或嵌套在 `materials[]`/`inputs` 里（如 `materials[].raw_bytes_b64` 或
`materials[].path`）；扫描 `materials/`、`data/`、`inputs/` 文本文件时会跳过字典/工单/README/task 类文件。
原始字节按声明编码 → UTF-8(sig)（含 BOM 自动剥离）→ UTF-16 LE/BE BOM → cp1252/gb18030 解码；
表格支持逗号、制表符与**分号**分隔（分号表会按分号解析后交付标准逗号 CSV，并在取证中记录）；
引号外的空行按跳过处理（不计入数据行，物理行号仍保留）。
`.txt` 也按同一宽松规则读入（`a,b\n1,2` 这种简单表头可读）；只有无分隔符或明显散文（句子单元格、无数字值）才跳过。
长表 `value` 单元格带单位后缀（`23.4%`、`1.15 V`、`24.8 ± 0.3 mA/cm2`）时，纯解析用值/单位拆分，
但 `value_raw` 始终保留原始串。

**宽表**（一列一个指标，例如 `material,PCE (%),Voc (V),Jsc (mA/cm2),FF (%)`）也会被自动识别：
没有 `metric`+`value` 列、至少两个指标列、至少一个行标识/元数据列时，按「行 × 指标列」投影为长表；
列头括号/单元格后缀/行内 `unit` 列/字典唯一声明的单位按优先级取用并记录来源；
`Unnamed: *` / `index` / `row.names` 等 pandas 索引列会被忽略并记入 `ignored_columns`，不会变成伪指标；
原表完整快照写 `wide_table.json` 并随输出交付，投影行带 `wide` 谱系（原行号/原列/原值）。
标准长表不会被误投影；判定条件不足时不做猜测性转置。

三件材料都可能**声明了却读不到**。显式声明的路径读不到时程序写 `present=true / found=false + uncertainty`，
并在 `dictionary_read` 核验上直接 `blocked` —— **不假装读过**。自动发现的字典/工单若解析失败，
则按未声明处理（`present=false`、写入 `uncertainty` / soft），不阻断主结果。

## 三类"看起来一样"的行

| 情况 | 例子 | 处理 |
|---|---|---|
| 同一条记录被录两遍 | 两行 MAPbI3 / PCE / 1 sun / exp-A | 可合并（须声明理由） |
| 同一次测量两种单位 | 35 ns 与 0.035 µs | 可合并，并记录换算公式 |
| **同一材料不同实验** | exp-A 与 exp-B 都是 23.5% | **绝不合并**（保留两行） |

`plan.json` 只给"重复候选"，合并必须由 `decisions.json` 显式声明；合并幽灵候选会被核验抓出来。

**顺序无关去重（R4）**：`plan.json` 额外写 `row_fingerprints`（按 canonical+input 内容哈希，不含 row_id/行号）
和 `dedup_suggestions`（按 `candidate_key` 排序；判定值/单位是否等价——标量、区间/± 仿射换算后的等价都识别，
`ns/µs` 等未入输出表的前缀单位只用于去重比较；含缺失/哨兵/非数值或值不等价则 `merge_safe=false`，不建议合并）。
每条建议给出 `suggested_keep_fingerprint`、`drop_fingerprints`、`basis`。同一批数据打乱行序后，
`candidate_key`、等价判定和内容指纹稳定；合并声明可用 `candidate_key` + `keep: suggested`/`drop: [all_others]`
（仅 `merge_safe=true`）或直接写内容指纹，`clean_assemble.py` 会解析成当前行序的 `row_id`，跨行序清洗结果一致。
`merge_safe=false` 的组拒绝 `all_others` 简写，不会误合并缺失行或不同读数。

## 存储/编码故障：只报告，要修就声明

`clean_forensics.py` 做**字节级**取证，每条 finding 带
`line` + `byte_offset` + `evidence_hex` + `evidence_repr`：

`bom_utf8` · `bom_utf16le` · `bom_utf16be` · `invalid_utf8_bytes` · `encoding_mismatch_declared` · `mixed_encoding` · `codec_guess` ·
`decode_replacement` · `mojibake`（`Î¼`→`µ`） · `mojibake_gbk` · `control_char` ·
`line_ending_mixed` · `line_ending_crlf` · `missing_final_newline` ·
`csv_quote_unbalanced` · `truncated_row` · `field_count_mismatch` · `delimiter_semicolon` ·
`header_duplicate_field` · `header_empty_field` · `empty_file`

> `empty_file` 走的是"输入为空 → rc=2 `no_rows`"这条降级路径，**不会**出现在 `faults.json` 里
> （见 SKILL.md 的 Failure modes 表）。

修复分三类：

1. **单元格级、可无损修复**（`mojibake` / `control_char`）：只有在 `decisions.json` 的 `repairs` 里
   声明过才执行；每次修复写 `change_log`（`rule_id=R11` + `inverse`，可反向还原），
   并在产物里留下痕迹（`unit_repaired` / `value_repaired` / `storage_repairs`）——
   核验 `no_silent_repair` 会检查这个痕迹，不是只比对日志。
2. **结构性故障**（未闭合引号 / 截断行 / 非法字节 / 已丢信息的 U+FFFD / GBK 乱码）：
   声明了也**拒绝**（`refused_unsafe`），原样保留并标 `uncertain`。
3. **文档级故障**（BOM / 行尾 / 末行换行）：它描述的是**调用方输入文件**的字节，
   本流水线只产出、不回写输入文件 → 一律 `refused_by_policy`
   （`not_applicable_to_input_bytes`），**不再记成"已修复"**。交付物自身的字节性质由
   `delivered_eol_lf` / `delivered_no_bom` 两条硬核验独立保证（核的是磁盘字节）。
4. **未声明**：一律不修，工单条目报 `pending_declaration`。

`unit_raw` / `value_raw` 永远留原样；修复结果另存 `unit_repaired` / `value_repaired`。
## 缺失哨兵（R12）

`-999` / `-9999` / `-99999` / `n.d.` / `N/A` / `NA` / `#N/A` / `null` / `none` / `-` / 空串 …
内置默认表 31 项，字典或工单可再声明。命中即 `value=null` + `pending(missing_sentinel)`，
**绝不填补**（核验 `sentinels_not_filled` + `no_imputation`）。

## 每指标单位 / QC 规则（R13）

字典里每个指标可有 `allowed_units` 与 `qc_min/qc_max`：

- 单位不在该指标允许列表 → `pending(unit_not_in_metric_dictionary)`，**不改写单位**
- 值超出 `qc_min/qc_max` → `pending(qc_out_of_range)`，**值原样留在表里**
- 缺失/哨兵行本身没有可检查的读数，若单位为空不再误报成单位违规（`qc_status=not_applicable`）
- 区间/± 单位换算（R4）：按仿射 `f(x)=ax+b` 处理——range 端点为 `f(lo), f(hi)`；± 为 `f(c) ± |a|·d`（温度偏移不进入宽度）；
  `value` 仍为 `null`（`value_status=range_pending`），标准界限写入 `value_std_low/high/mid/plus` 与 `interval_affine_formula`，
  原区间写入 `value_low/high/mid/plus`，不是把点值简单缩放；声明 `point_estimates` 后的标量换算同样走仿射 `K.convert`
- 没有字典 / 指标不在字典 / 单位不可比 → 明确写"无规则"，**不发明默认区间**

## 列语义（别把两个口径拼在一起读）

| 口径 | 列 | 含义 |
|---|---|---|
| 原表 | `(value, unit)` | **同一个读数**：原文数值 + 原单位 |
| 原表·留档 | `(value_raw, unit_raw)` | 一个字符都没改的原始单元格 |
| 原表·修复 | `(value_repaired, unit_repaired)` | 仅在声明了对应单元格修复时非空 |
| 原表·区间 | `(value_low, value_high, value_mid, value_plus)` | 仅 `range_pending` 行：原单位端点/中点/半宽（`value` 仍 `null`） |
| 标准 | `(value_std, unit_std)` | 换算到该量纲目标单位（R02）；`unit_equiv_std` 记下目标单位 |
| 标准·区间 | `(value_std_low, value_std_high, value_std_mid, value_std_plus)` + `interval_affine_formula` | 区间/± 按仿射换算后的标准界限；不取中值、不按点值缩放 |

`result.json` 的 `columns` 键与 `report.md` 的「列语义」一节给出同一份逐列说明，
硬核验 `value_unit_consistent` 保证 `(value, unit)` 不会变成"原值 + 目标单位"的假读数。
**R005 是 `value=2.5, unit=µM, value_std=0.0025, unit_std=mM`** —— 把 `value` 与 `unit_std`
拼起来读会得到 2.5 mM，那是 1000 倍误读。

## 同义写法建议（R06：只建议，不自动改写）

- 字典里指标的已知全称/中文名/缩写（`power conversion efficiency` / `光电转换效率` ≈ `PCE`）
- 同表内同一材料 NFKC+小写相同但字面不同（`MAPbI3` / `mapbi3`）

建议进 `plan.synonym_suggestions` → `pending(synonym_suggestion)` → `result.synonym_suggestions`
→ `report.md` 专节；软核验 `synonyms_advised` 确认"建议都进了待确认，且没有任何单元格被改写"。

## 29/30 项核验（硬 22）

硬伤（`blocked` + 退出码 2）：`rows_accounted`、`missing_not_filled`、`conversion_recomputes`、
`merges_declared`、`fields_in_dictionary`、`units_allowed`、`unit_override_valid`、
`uninterpreted_units_reported`、`changes_have_rule`、`changes_have_line`、
`faults_reported_with_evidence`、`no_silent_repair`、`repairs_reversible`、
`repair_ledger_consistent`、`value_unit_consistent`、`no_imputation`、`sentinels_not_filled`、
`delivered_eol_lf`、`delivered_no_bom`，以及声明了就必须用上的 `dictionary_read` /
`workorder_executed` / `output_contract_mirrored`

软伤（`partial`）：`no_repair_without_declaration`、`value_coverage`、`pending_listed`、
`no_point_estimate_without_reason`、`synonyms_advised`、`qc_rules_applied`、
`output_contract_values_resolved`（声明契约时）

## 用法

```bash
# 1) 预处理
python scripts/clean_prep.py --case /input/case.json --out /app/work

# 2) Agent 读 plan.json / faults.json，写 work/decisions.json

# 3) 清洗 + 核验 + 交付
python scripts/clean_assemble.py --case /input/case.json --work /app/work --out /app/output
```

`decisions.json`：

```json
{
  "point_estimates": {"R006": {"value": 1.5, "reason": "区间中值，用于汇总；原区间保留"}},
  "merges": [{"candidate_id": "D01", "keep": "R001", "drop": ["R002"], "reason": "同一记录重复录入"}],
  "unit_overrides": {"R005": {"unit": "mM", "reason": "原文为 mM，抽取丢前缀"}},
  "field_overrides": {"sample": "material"},
  "repairs": [{"kind": "mojibake", "line": 6, "reason": "µM 被按 cp1252 读，按取证结论还原"}]
}
```

## 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
```

**107 项断言**（107/107 通过），分九组：A/B/C/D 一期等价 23 项（含 5 组"故意做错"的裁决与 2 条降级路径）、
E 组 19 项（故障转写件：字典/工单/故障取证/修复可回退/哨兵/QC/契约镜像/诚实性）、
F 组 2 项（声明了字典却读不到 → blocked）、G 组 2 项（数据来自 `materials/` 下的 `.csv` 字节文件 + 内联 JSON 字典）、
V 组 24 项（两轮独立验收 11 条否决项的回归：V1 崩溃 / V2 假声明 / V3 跨量纲覆盖 / V4 不可达修复 /
V5 缺行号 / V6 零实现规则 / V7 千倍误读 / V8 修复后基准误判插补 / V9 契约字段过度判死 /
V10 重复记账 / V11 跨行引号字段造幽灵行，含 V8c / V9c / V11b 三条反证）、
K 组 12 项（round-1 回归：`mg/L` 与 `µg/mL`/`μg/mL` 两种微符号、常用单位与量纲换算、
`parse_number("1,234")` 千分位、契约 list/list-of-dicts/JSON Schema/null/别名、
`mg/L`+`µg/mL` 临时案例端到端与 QC 单位等价、损坏的 `decisions.json` 记入 `declaration_problems`、
嵌套 `materials[].raw_bytes_b64`、文本扫描跳过字典/工单）。

W 组 7 项（round-2：宽表投影、单位来源、原表快照、哨兵、assemble 守恒、标准长表负向、无字典宽表）。

X 组 9 项（R3 边界输入：UTF-16LE/BE BOM 解码后审计、分号+小数逗号+BOM、长表值内单位后缀/±、
零单位哨兵守卫、带 `Unnamed: 0` 索引的宽表、CSV 字典与 `V / mV`、`result` 列名与契约别名、
显式 `data` 路径与 `table` 对象数组）。

Y 组 6 项（R4：区间/± 仿射换算与端到端输出、point estimate 仿射、打乱行序去重建议/指纹一致、
内容指纹合并跨行序一致、`keep=suggested`/`drop=all_others` 简写）。

## 目录

```
SKILL.md                          入口（frontmatter + 四步流程 + 列语义 + 29/30 项核验 + 失败模式）
SUBMISSION.md                     题面要求的提交说明（好任务 / 好作品 / 好效果）
V-FIXES.md                        两轮独立验收 V1–V11 的整改记录（含驳回/采纳理由与复跑方式）
README.md                         本文件
GITHUB_URL.txt                    仓库地址
scripts/clean_kit.py              单位表、区间解析、字段归一、缺失哨兵、安全换算、带行号 CSV
scripts/clean_forensics.py        存储/编码故障取证（只读）
scripts/clean_spec.py             数据字典 / 清洗工单 / 输出契约的容错读取
scripts/clean_qc.py               每指标单位 / QC 规则的只读核对
scripts/clean_prep.py             预处理（含 R06 同义建议与宽表投影）
scripts/clean_wide.py             宽表 → 长表确定性投影与单位/谱系账本
scripts/check_result.py           只拿最终输出目录的独立复核器（21 项）
scripts/clean_assemble.py         清洗 + 核验 + 修复执行 + 契约镜像 + 交付
references/rules.md               规则库 R01–R20（编号/适用条件/失效情形/优先级）
references/unit-table.md          单位换算表与量级保护
references/field-map.json         字段同义词 + 允许单位白名单
examples/case.json                合成抽取记录（11 行，一期场景）
examples/decisions.json           裁决样例
examples/faulty/case.json         故障转写件（base64 原始字节 + 字典/工单/契约）
examples/faulty/dictionary.md     数据字典样例（markdown 表格）
examples/faulty/workorder.md      清洗工单样例（9 条，含一条插补请求）
examples/faulty/decisions.json    修复声明 + 合并声明样例
examples/minimal/                 字节文件驱动的宽表最小示例（data.csv/dictionary.md/rules.json/case.json）
schema/result.schema.json         result.json 顶层契约（供集成方校验）
schema/workorder.schema.json      结构化 workorder 契约
tests/selftest.py                 107 项断言
tests/selftest-report.json        最近一次自检结果
```

## 边界

- 不解析 PDF、不检索文献、不判断数值物理合理性
- 不推断总体统计量、不插补缺失/无效原值（题面禁令，工单要求插补也拒绝执行）
- 同义不同物只做建议，不落表
- 编码取证需要原始字节；只给结构化数组时明确写"无字节可取证"，不编造故障
- 单位表需按学科扩（改 `clean_kit.py` 的 `UNITS` + `field-map.json` 的 `allowed_units`）
- **宽表支持**：缺 `metric`+`value` 列、至少两个指标列、至少一个行标识/元数据列时自动投影为长表；原表快照 `wide_table.json` 与 `wide` 谱系保留。只有一个指标列、缺行标识列或单位不可识别时不猜测性转置，仍在 `unmapped_columns` 报告
- `decisions.json` 损坏/字段类型不对时不会崩，但也不会猜其内容：按未提供裁决处理并把问题记进 `declaration_problems`
