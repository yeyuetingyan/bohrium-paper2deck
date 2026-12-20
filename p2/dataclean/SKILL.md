---
name: paper-data-clean
description: 把多篇文献的抽取记录、或「已发表汇总表的转写件」清洗成可统计的数据表。字段归一、单位换算、重复记录与同义名归一去重、缺失与异常报告、行级变更与待确认清单；并对输入做存储/编码故障取证（BOM、mojibake、混编码、行尾、CSV 引号、截断行），按数据字典套用每指标的单位/QC 规则，按清洗工单逐项执行并报告完成情况。每个改动都能沿规则编号与物理行号回到输入。当任务要求"文献数据清洗""汇总表清洗""抽取结果标准化""单位统一""编码/存储故障排查""可追溯导出"时使用。
---

# paper-data-clean

## 四条硬规矩（先读）

1. **原始记录永不改动**。单位换算只生成 `value_std` 新列，`value_raw` / `unit_raw` 原样留档；存储故障的修复写进 `unit_repaired` / `value_repaired`，原值不动；每个改动写进 `change_log.json`，带 `rule_id`、物理行号与（若是修复）可回退的 `inverse`。
2. **不敢确认的一律不猜**。缺值保持 `null`；区间与 ± 值不自动取中值；未知单位不换算；未映射列不硬塞；重复候选不自动合并；读不懂的工单条目进 `needs_human` —— 全部进 `pending.json`，等人或 Agent 显式裁决。
3. **不静默修复**。检出存储/编码故障只报告（带行号 + 原始字节 + 字符上下文）；要修就必须在 `decisions.json` 里声明，修复进 `change_log` 并可反向还原。修不了的（未闭合引号、截断行、已丢信息的字节）**拒绝并说明**，不假装修好。
4. **不推断总体统计量、不插补缺失/无效原值**。不把区间变成代表值、不把多行汇成均值/中位数，不用均值/插值/上游文献补缺失。工单若要求插补 → 拒绝执行并在报告里写明冲突。

## 何时触发

- 一组表格数据，列名不统一（`substance` / `材料` / `compound`）、单位混杂（`µM` 与 `mM` 并存）、有重复录入
- 一份**已发表汇总表的转写件**，单元格里带着 `Î¼M` / `Â°C` / `â€“` 这类编码残留，或行尾、引号、字节层出过问题
- 现场给了**数据字典**（字段语义 / 每指标允许单位 / QC 上下限）和**清洗工单**（逐项要做什么）
- 下游要做汇总统计，但作者不敢确定"这几行是不是同一条记录"
- 需要向审稿人或合作者交代"每个数值是从哪篇哪页来的"

## 输入

- `/input/case.json`：
  - 数据表：`table` / `csv`（字符串或 `table` 对象数组）、`rows` / `records` / `data` / `items`（数组）、`data` 路径字符串，或 `raw_bytes_b64`（**原始字节**的 base64，用于带存储故障的转写件）；也可嵌套在 `materials[]` / `inputs` 里（如 `materials[].raw_bytes_b64` / `materials[].path`）
  - 原始字节编码：声明编码 → UTF-8(sig)（**声明 utf-8 也剥 BOM**）→ UTF-16 LE/BE BOM（先解码再做解码后审计）→ cp1252/gb18030；CSV 支持逗号/制表符/**分号**（分号表按分号解析，交付标准逗号 CSV）
  - 字典 / 工单 / 输出契约：`dictionary` / `data_dictionary` / `codebook` / `schema` …；`workorder` / `cleaning_workorder` / `work_order` / `cleaning_plan` …；`output_contract` / `outputContract` / `required_fields` / `result_contract` / `deliverables` …；值可以是**路径字符串**也可以是内联对象；支持 JSON、markdown 表格与 **CSV 字典表**
  - `source_encoding` / `encoding`：声明编码（与字节不符会被当作故障报出来）
- `/input/materials/`、`data/`、`inputs/` 下的 `*.csv` / `*.tsv` / `*.txt` / `*.json`（数组行）；扫描时跳过字典/工单/README/task 类文件，`.txt` 与 `.csv` 一样宽松读入（`a,b` 也接受），只跳过无分隔符或明显散文的文本；引号外的空行跳过（物理行号保留）
- **宽表也支持**：没有 `metric`+`value` 列、但有行标识列（`material`/`sample`/`材料`…）且至少两个指标列（列头像 `PCE (%)`、`Voc (V)` 或字典指标名/缩写）时，`clean_prep.py` 自动按「行 × 指标列」投影成长表；`Unnamed: *`/`index`/`row.names` 索引列忽略并记账；原表完整快照写 `work/wide_table.json`，并随最终交付复制到输出目录，单位只从列头括号/单元格后缀/行内 unit 列/字典唯一声明取值；长表 `value` 单元格的合法单位后缀（`23.4%`/`1.15 V`/`±` 区间）会被拆出用于解析，但 `value_raw` 原串保留
- 路径找不到时：`case.json` 同目录 → 同目录 `materials/` → `/input` → `/input/materials`；再按文件名兜底（`*dict*` / `*codebook*` / `*work*order*`）

## 流程（三步，第一步与第三步确定性）

### 第 1 步：`scripts/clean_prep.py`

```bash
python scripts/clean_prep.py --case /input/case.json --out /app/work
```

产出：
- `work/plan.json` —— 列映射、单位现状与换算建议、缺值/区间/未知单位、重复候选，以及现场材料摘要（`dictionary` / `workorder` / `output_contract`）；另有 `row_fingerprints`（内容指纹）与 `dedup_suggestions`（顺序无关的去重判定：建议保留行、等价依据、可安全合并标记）
- `work/rows.json` —— 逐行原始记录（含 **`line`：物理行号**，表头为 1；宽表投影行另带 `wide`：原行号/原列/原值）
- `work/faults.json` —— 存储/编码故障的完整取证（见下）
- `work/issues.md` —— 人读清单
- `work/wide_table.json`（仅在宽表投影时）—— 原宽表完整快照与投影列/单位来源账本，可据此复原

这一步同时干四件新增的事：
1. **取证**（只读）：BOM、非法 UTF-8 字节、mojibake、混编码、行尾混乱、CSV 引号不配对、截断行、控制字符。每条带 `line` + `byte_offset` + `evidence_hex` + `evidence_repr`。
   CSV 结构按 **RFC4180 逻辑记录**核（引号字段可跨行）：取证与解析共用同一套记录切分，因此 `"line one\nline two"` 是**一条**记录而不是两条，也不产生幽灵行；只有当一条记录到文件末尾仍未闭合时，才报 `csv_quote_unbalanced` 并写明它跨了哪几行。
2. **读字典/工单/契约**：`present`（声明了没有）/`found`（读到了没有）分开报；读不到就写 `uncertainty`，不假装读到。
3. **哨兵前置**：`-999` 之类在数值解析**之前**先认成缺失，避免被当成合法读数。
4. **宽表投影**：先判断是否缺 `metric`+`value`；若是宽表形态（≥2 个指标列 + ≥1 个行标识列），投影为长表并保留 `wide` 谱系与原表快照。标准长表不会被误投影；判定不足时不做猜测性转换，仍在 `unmapped_columns` 里报告。

### 第 2 步：Agent 裁决（唯一需要判断的一步）

读 `plan.json` / `faults.json`，把"需要裁决"的东西写成 `work/decisions.json`：

```json
{
  "point_estimates": {"R006": {"value": 1.5, "reason": "汇总时声明取区间中值；原区间保留在 value_raw"}},
  "merges": [
    {"candidate_id": "D01", "keep": "R001", "drop": ["R002"],
     "reason": "同材料+指标+条件+实验，两位抽取者录入同一条记录"},
    {"candidate_key": "mapbi3|pllifetime|rt|expa", "keep": "suggested",
     "drop": ["all_others"],
     "reason": "单位等价（35 ns = 0.035 µs）的重复记录；按 dedup_suggestions 的 canonical 行保留"}
  ],
  "unit_overrides": {"R005": {"unit": "mM", "reason": "原文写作 mM，抽取时丢了前缀"}},
  "field_overrides": {"sample": "material"},
  "repairs": [
    {"kind": "mojibake", "line": 6, "reason": "该单元格是 µM 的 UTF-8 字节被按 cp1252 读；按取证结论还原"},
    {"finding_id": "F01", "reason": "文件头 BOM，文档级修复"}
  ]
}
```

> 顺序无关去重：`plan.json` 的 `dedup_suggestions` 按 `candidate_key` 排序并给每行内容指纹
> （`row_fingerprints`）；同一批数据打乱行序后，键、等价判定、建议保留内容都不变。合并时可写
> `candidate_key` + `keep: "suggested"` / `drop: ["all_others"]`（仅 `merge_safe=true` 的组），
> 或直接写 `keep`/`drop` 的内容指纹；`clean_assemble.py` 按当前行序解析成真实 `row_id`。
> `merge_safe=false`（含缺失/哨兵/非数值或值不等价）的组仍不自动合并。

裁决规则：

| 情况 | 做法 |
|---|---|
| 同一 material + metric + condition + **experiment** 出现多行 | 先看 `plan.json` 的 `dedup_suggestions`：`merge_safe=true` 才是值/单位等价的重复记录（可用内容指纹或 `candidate_key` 合并，写 reason）；`merge_safe=false`（含缺失/哨兵或同一键不同读数）**不合并**，保留两行 |
| 打乱行序的同一批数据 | 重复判定看 `dedup_suggestions`（按 `candidate_key` 排序、内容指纹稳定）；合并声明用 `candidate_key`/指纹而不是依赖首次出现的 `Rxxx` |
| 同材料不同 experiment | 一律**不合并**（不同实验的相同读数必须留两行） |
| 缺值 / 哨兵 | 不填补，留 `null` 并进待确认 |
| 区间 / ± | 默认不取中值；要汇总才声明 `point_estimates` 并写理由 |
| 未知单位 | 查 `references/unit-table.md` 后再 `unit_overrides`；查不到就保持原样 |
| 未映射列 | `field_overrides` 给规范字段名；给不出就保留并说明 |
| 存储/编码故障 | 默认**不修**（只报告）；确认可无损恢复才写 `repairs`（`finding_id` 或 `kind`+`line`）。结构性故障声明了也会被拒；**文档级故障（BOM/行尾/末行换行）一律被拒** —— 它作用于输入文件字节，本流水线不回写输入 |
| 单位覆盖 | `unit_overrides` 必须过白名单 + 量纲校验：跨量纲（V→s）或白名单外（furlong）会被拒并记为硬伤 `unit_override_valid`；`reason` 要写原文证据 |
| QC 越界值 | **不修**。它只进 `pending`；把 240% 改成 24% 是伪造数据 |

### 第 3 步：`scripts/clean_assemble.py`

```bash
python scripts/clean_assemble.py --case /input/case.json --work /app/work --out /app/output
```

产出：`clean.csv` / `clean.json`（可统计表）、`change_log.json`（行级变更）、`pending.json`（待确认）、`report.md`（覆盖度与异常报告）、`faults.json`（取证 + 修复结果）、`workorder_report.json`（工单逐项完成情况）、`result.json` + `verification.json`。

## 交付表的列语义（**别把两个口径拼在一起读**）

同一张表里存在**两套口径**，`result.json` 的 `columns` 键与 `report.md` 的「列语义」一节都写了同一份说明：

| 口径 | 列 | 含义 |
|---|---|---|
| 原表 | `(value, unit)` | **同一个读数**：原文数值 + 原单位（若声明了单元格修复，`unit` 用修复后的单位，原样仍在 `unit_raw`） |
| 原表·留档 | `(value_raw, unit_raw)` | 一个字符都没改的原始单元格（可能是 `Î¼M` 这种乱码原样） |
| 原表·修复 | `(value_repaired, unit_repaired)` | 仅在声明了对应单元格修复时非空 |
| 标准 | `(value_std, unit_std)` | 换算到该量纲目标单位（R02）；`unit_equiv_std` 记下换算目标单位便于交叉核对 |
| 区间/±·原表 | `(value_low, value_high, value_mid, value_plus)` | 仅 `value_status=range_pending` 的行：原单位下的端点/中点/半宽；`value` 仍为 `null`，不取中值 |
| 区间/±·标准 | `(value_std_low, value_std_high, value_std_mid, value_std_plus)` + `interval_affine_formula` | 区间/± 按仿射变换 `f(x)=ax+b` 换算：端点 `f(lo), f(hi)`；± 中心 `f(c)`、半宽 `|a|·d`（偏移 b 不进宽度）；不写成点值缩放 |

**所以**：`R005` 是 `value=2.5, unit=µM, value_std=0.0025, unit_std=mM`。
把 `value` 与 `unit_std` 拼起来读会得到 2.5 mM —— 那是 1000 倍误读，`value_unit_consistent` 这条硬核验就是拦这个的。

## Validation（29 项，脚本执行并逐条落盘）

条数随现场材料变化：矩阵样例（无字典/工单/契约）29 项，故障样例（字典 + 工单 + 契约全在）30 项；
**硬核验恒为 22 项**（`clean_assemble.HARD` 是权威目录，`hard_catalog_documented` 自检确保
"实际发出的硬核验 == 该目录"，防止悄悄多出一条硬伤把整单判死）。
| 检查 | 判据 | 硬/软 |
|---|---|---|
| `rows_accounted` | 输入行 = 输出行 + 已声明合并行 | 硬 |
| `missing_not_filled` | 缺值/哨兵/非数值行不得出现值 | 硬 |
| `conversion_recomputes` | 用变更记录里的公式重算，结果必须与 `value_std`（或区间行的 `value_std_low/high`）一致 | 硬 |
| `merges_declared` | 只允许合并 `plan` 里的重复候选，且被合并行必须属于该候选 | 硬 |
| `fields_in_dictionary` | 出现的规范字段必须在 `references/field-map.json` 里 | 硬 |
| `units_allowed` | 输出单位（含人工覆盖后的单位）必须在白名单内，比较用规范化单位 | 硬 |
| `unit_override_valid` | `unit_overrides` 必须过白名单 + 量纲校验；被拒即硬伤 | 硬 |
| `uninterpreted_units_reported` | 认不出的单位必须进 `pending`，不许静默留在表内 | 硬 |
| `changes_have_rule` | 每条变更必须带 `rule_id` | 硬 |
| `changes_have_line` | 每条变更必须带 `line`（物理行号），可单独回溯 | 硬 |
| `faults_reported_with_evidence` | 每条存储故障必须有行号/偏移 + 原始字节或字符证据 | 硬 |
| `no_silent_repair` | 修复必须被声明、进 `change_log`，且**必须在产物数据里留下痕迹**（不许"报告说修了、数据没变"） | 硬 |
| `repairs_reversible` | 每条修复变更必须带 `inverse` + `from/to` | 硬 |
| `repair_ledger_consistent` | 行上 `storage_repairs` 合计 == 真正生效的单元格修复数，且无重复记账（同一 finding 只算一次） | 硬 |
| `value_unit_consistent` | `(value, unit)` 必须是同一读数；换算口径只允许出现在 `(value_std, unit_std)` | 硬 |
| `no_imputation` | 不插补缺失/无效原值、不改写原标量值。**基准取修复后的 effective 值**：已声明并执行的可回退修复（`kind: text → scalar`）算修复，不算插补 | 硬 |
| `sentinels_not_filled` | 哨兵行不得出现值，且必须进待确认 | 硬 |
| `delivered_eol_lf` | **交付物磁盘字节**必须全为 LF（核 clean.csv / clean.json / change_log.json / pending.json / faults.json 这 5 份；不是核日志自述） | 硬 |
| `delivered_no_bom` | 上述交付物不得带 BOM（BOM 只作为输入故障报告，不传染产物） | 硬 |
| `dictionary_read` | 声明了字典就必须真的读到并解析出指标，否则 **blocked** | 硬（声明时） |
| `workorder_executed` | 每条工单条目必须有终态，`done` 必须带证据 | 硬（声明时） |
| `output_contract_mirrored` | 契约点名的字段必须全部出现在 `result.json` **根层**（字段在、值可为 `null`）。正常契约下镜像总会写键，所以这条硬伤实际只在"声明了契约却解析不出任何字段名"时触发 | 硬（声明时） |
| `output_contract_values_resolved` | 契约字段是否取到了具体值；取不到只记 `null` → **软伤**，整单降 `partial`，不判死 | 软（声明时） |
| `no_repair_without_declaration` | 已应用的修复必须在 `decisions.json` 里声明过 | 软 |
| `value_coverage` | 标准值覆盖率（诊断用，低于 50% 视为软伤） | 软 |
| `pending_listed` | 待确认清单存在且条数可核 | 软 |
| `no_point_estimate_without_reason` | 每次区间取值都必须写理由 | 软 |
| `synonyms_advised` | R06 建议必须进待确认，且**没有任何单元格被改写** | 软 |
| `qc_rules_applied` | 有字典时，每行都要按指标规则核过；越界只报告 | 软 |
| `hard_catalog_documented` | 实际发出的硬核验必须都登记在 `HARD` 目录里（防硬伤目录漂移） | 软 |

## 两个状态怎么读

- `status = ok`：无硬伤、无软伤
- `status = partial`：无硬伤但有软伤（覆盖率低 / 区间取值缺理由 / 修复未声明 / 同义建议未处理）
- `status = blocked` + 退出码 2：出现硬伤（合并未声明 / 缺值被填 / 换算对不上 / 单位越界 /
  单位覆盖越权 / 变更缺行号 / 故障无证据 / 静默修复 / 换个口径拼 value+unit / 补值 /
  哨兵被填 / 交付物行尾或 BOM 不合格 / 声明了字典却没用上）→ **不要交付**

## 存储/编码故障：报什么、怎么修

| 类型 | 含义 | 能否修复 |
|---|---|---|
| `mojibake` | UTF-8 字节被按 cp1252/latin-1 读（`Î¼`→`µ`、`Â°`→`°`、`â€“`→`–`） | ✅ 逐单元格（需声明；`unit_raw` 仍留原样，结果进 `unit_repaired`） |
| `control_char` | NUL 等控制字符 | ✅ 逐单元格（需声明；repair 带 `from`，真的能删） |
| `bom_utf8` / `bom_utf16*` | 文件头 BOM | ❌ **作用于输入文件字节**：本流水线不回写输入文件 → `refused_by_policy`；产物本身无 BOM 由 `delivered_no_bom` 独立核验 |
| `line_ending_mixed` / `line_ending_crlf` | 行尾混乱 / 纯 CRLF | ❌ 同上 → `refused_by_policy`；交付表行尾由 `delivered_eol_lf` 独立核验 |
| `missing_final_newline` | 末行缺行尾 | ❌ 同上 |
| `mojibake_gbk` | GBK 侧乱码特征（`锛`/`銆`/`鈥`） | ❌ 只报告（可能是有意外文），`repairable=false` |
| `invalid_utf8_bytes` / `mixed_encoding` | 非法字节 / 混编码 | ❌ 需原始字节 + 正确编码重解 |
| `decode_replacement` | 文本里已有 U+FFFD（信息已丢） | ❌ 无法从文本恢复 |
| `csv_quote_unbalanced` / `truncated_row` / `field_count_mismatch` | 引号不配对 / 截断行 / 字段数不符 | ❌ 拒绝修复（`refused_unsafe`） |
| `delimiter_semicolon` / `header_duplicate_field` / `header_empty_field` | 分隔符可疑 / 表头重复或空列 | ❌ 只报告 |
| `codec_guess` / `encoding_mismatch_declared` | 编码猜测 / 声明编码与字节不符 | ❌ 只报告 |

> **口径**：只有「单元格级、可无损还原」的故障才会被真正执行；文档级（BOM/行尾/末行换行）
> 描述的是**调用方输入文件**的性质，本包只产出不回写，因此一律 `declined(not_applicable_to_input_bytes)`，
> 绝不在 `change_log` 里记成"已修复"。交付物自身的字节性质另由两条硬核验保证。

## Failure modes

| 症状 | 动作 |
|---|---|
| `reason=no_rows`（退出码 2） | 检查 `case.json` 是否有 `table/rows/raw_bytes_b64`（或嵌套在 `materials[]`/`inputs` 里），或 `materials/` 里是否有 csv/tsv/表格 txt |
| `dictionary_read` 失败 → `blocked` | 仅显式声明的字典路径写错或格式没识别：看 `plan.json` 的 `dictionary.uncertainty`；先修路径，**别看数据**。自动发现的字典解析失败只记 soft uncertainty，不 blocked |
| 列全未映射 | 往 `references/field-map.json` 的 `fields` 里加同义词（不写死在脚本里） |
| 单位全未知 | 查 `references/unit-table.md`；仍没有就进待确认，不要换算 |
| 合并被判违规 | 只能在 `plan.json` 的 `duplicate_candidates` 里合并；行号必须属于该候选 |
| 覆盖率过低 | 通常是缺值或区间太多：先裁决，再重跑 assemble |
| 工单条目全是 `needs_human` | 工单不是列表格式：把它改成 `1. / - / \| step \| action \|` 结构，或直接给条目数组 |
| 想修故障但被 `refused_unsafe` | 该故障本身不可无损恢复；改从原始字节重取，别在文本层硬修 |

## 规则库 / 单位表 / 字段字典

- `references/rules.md`：**编号规则 R01–R20**，含适用条件、失效情形、冲突优先级（二期新增 R11 取证 / R11r 可回退修复 / R12 哨兵 / R13 单位与 QC / R14 禁令 / R15 契约镜像 / R16 现场材料三分 / R17 交付物字节与口径自证 / R18 插补基准取修复后 / R19 CSV 按 RFC4180 逻辑记录 / R20 宽表投影）
- `references/unit-table.md`：单位换算表（含复合单位与量级前缀）
- `references/field-map.json`：字段同义词与允许单位白名单（改这里就能适配新数据）

## 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
```

**107 项断言**真跑「预处理 → 裁决 → 清洗 → 核验」，九组内容：

- **A/B/C/D（23 项，与一期等价）**：正常路径、5 组"故意做错"的裁决（合并不存在的候选、区间取值不写理由、未知单位、不给裁决、空表）、2 条降级路径
- **E（19 项）**：故障转写件——读字典（6 指标）与工单（9 条）、8 类故障检出、证据完整性、无声明则不修、声明了就真修且可回退、原值不被改写、哨兵不填补、QC 越界只报告、单位越界只报告、工单逐项状态（含拒绝插补 / 拒绝不安全修复 / needs_human）、契约镜像、诚实性声明
- **F（2 项）**：声明了字典却读不到 → `present=True/found=False` → `blocked`
- **G（2 项）**：真实运行形态——数据来自 `materials/` 下的 `.csv` **字节文件**（不是内联字符串）、
  字典是**内联 JSON**、契约镜像与 240% 越界只报告
- **V（24 项）**：两轮独立验收 11 条否决项的回归 —— 首轮 V1–V7（GBK 乱码落单位列不崩、交付表行尾真为 LF、
  声明了改不动必须 declined、跨量纲 `unit_overrides` 被拒、`control_char` 真能修、变更带行号、
  R06 建议真的产出且不改写、`(value, unit)` 同口径 + 列语义）；复验轮 V8–V11（修复后基准不误判插补、
  契约字段进根层即算镜像、重复声明只记一次账、RFC4180 跨行字段不造幽灵行），含 3 条**反证**断言
- **K（12 项，round-1 回归）**：`mg/L` 与 `µg/mL`/`μg/mL`（U+00B5 / U+03BC 两种微符号）及常用单位
  （`ng/mL`、`ng/L`、`pg/mL`、`mmol/L`、`L`、`mL`、`µL`、`‰`）与量纲换算、`parse_number("1,234")` 千分位、
  契约 list/list-of-dicts/JSON Schema/`null`/别名、`mg/L`+`µg/mL` 临时案例端到端 + QC 单位等价、
  损坏的 `decisions.json` 记入 `declaration_problems`、嵌套 `materials[].raw_bytes_b64`、文本扫描跳过字典/工单
- **W（7 项，round-2 回归）**：宽表 3 行 × 4 指标 → 12 条长表记录；列头括号单位剥离与来源；`wide_table.json` 快照与 `wide` 行谱系；`-999` 仍按缺失；宽表进入 assemble 行数守恒且硬检查全过；标准长表不被误投影；无字典宽表按数值列识别且单元格后缀单位可拆
- **X（9 项，R3 边界回归）**：UTF-16LE/BE BOM 解码后审计、分号+小数逗号+BOM、长表值内单位后缀/±、零单位哨兵守卫、`Unnamed: 0` 索引宽表、CSV 字典与 `V / mV`、`result` 列名与契约别名、`data` 路径与 `table` 对象数组
- **Y（6 项，R4 回归）**：区间/± 仿射换算单元测试（°C→K 偏移、%→fraction 宽度缩放）、端到端区间输出不取中值并写标准界限/公式、point estimate 仿射换算、打乱行序后重复建议/指纹一致、内容指纹合并通过核验且清洗结果一致、`keep=suggested`/`drop=all_others` 简写
- **R2 辅助脚本**：`scripts/check_result.py` 只拿最终输出目录独立复核（21 项，不依赖内存状态）；`examples/minimal/` 为字节文件驱动的宽表最小示例；`schema/` 给出 result/workorder JSON Schema

## 预算与边界

- 预处理与清洗都是纯脚本，Agent 只做一遍裁决；3 个案例不需要 64 次模型请求。
- 只处理**表格型数据**（抽取记录或汇总表转写件）；不做 PDF 解析、不做文献检索、不判断数值的物理合理性。
- 编码取证是**字节级**的：需要能拿到原始字节（文件或 base64）。只给结构化数组时没有字节可取证，会明确写"无字节可取证"。
- 单位表覆盖浓度 / 质量浓度（含 `mg/L`、`µg/mL`/`μg/mL`、`ng/mL`、`ng/L`、`pg/mL`、`mmol/L`）/ 体积（`L`、`mL`、`µL`）/ 时间 / 温度 / 压力 / 质量 / 长度 / 比例（含 `‰`）等常见项；学科特有单位需扩表。
- **宽表支持范围**：自动投影要求「缺 `metric`+`value` 列 + 至少两个指标列 + 至少一个行标识/元数据列（`material`、`sample`、`condition`、`temperature`、`experiment`、`method` 等，或明显的 ID 列）」。若只有一个指标列、没有行标识列或列头单位无法识别，不做猜测性转置；原表完整快照始终保存在 `wide_table.json`，可人工复核后再转。宽表投影不替代原值：`value_raw`/`unit_raw` 仍保留，投影行带 `wide` 谱系（原行号、原指标列、原值）。
- `decisions.json` 损坏时不会崩，但也不猜内容：按未提供裁决处理并记入 `declaration_problems`。
