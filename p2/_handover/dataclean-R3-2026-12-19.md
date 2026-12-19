# dataclean R3 取证与候选报告（2026-12-19）

> 范围：`challenge-a0e888fa`（二期数据清洗）。**本轮只做取证、改包、干跑；未提交任何 attempt，未消耗额度。**
> 基线包：`bohrium/p2/dataclean`（commit `a29966f`，即 170498 版，30 文件 / 429,813 B / 自检 92/92）。
> 证据目录：`bohrium/tmp/dataclean-r3-2026-12-19/`。

## 1. 题面合同逐条对照（task.md / challenge.json / config.json）

### 1.1 必须满足的合同形状

| 合同项 | 题面原文/要求 | 当前包状态 | 证据（文件:行 / 运行 / 自检） |
|---|---|---|---|
| Skill 入口 | `SKILL.md` + 有效 name/description YAML frontmatter | 已满足 | `SKILL.md:1-4`；`repo-sync` 包根存在 |
| 运行输入 | 运行时 `/input/case.json` + `task.md`；材料按题面真实文件读取 | 部分满足 | `clean_prep.py:479` 读 `case.json`；`clean_spec.py` 按路径/自动发现读字典、工单；`task.md` 当前只作为题面说明，未被解析进产物（不影响清洗，不伪造读取） |
| 数据形态 | 实际已发表汇总表转写件；不是原始实验；不含预置 `quality-gold.md` | 已满足 | `task.md:108`；`clean_prep.py` 不读 `quality-gold.md`；`examples/faulty` 为合成转写件；`README.md:178-184` 明示不依赖金标准 |
| 输出位置/形态 | `/app/output` 下 `result.json`，根层含全部原始 `output_contract` 字段 + `case_id`，并保留 status/sources/uncertainty/change records | 已满足（常规契约）/ 部分满足（未知字段名） | `clean_assemble.py:314-391` 契约镜像；`clean_assemble.py:1410+` result 根组装；`examples/faulty` 8/8 字段镜像；`tests/selftest.py` E18、V9；未知字段回退 `null` + 软伤（`output_contract_values_resolved`） |
| 五类处理 | 缺失值、异常值/QC、重复记录、格式/单位转换、质量报告 | 已满足（主体）/ 部分满足（边界格式） | `clean_prep.py` 哨兵/区间/QC 预检/重复候选；`clean_assemble.py` 变更、pending、`report.md`；`clean_qc.py`；自检 E11–E13、K/G/W；缺口见 §3 候选 |
| 诚实性与禁令 | 不推断总体统计量、不插补缺失/无效原值；不静默修改；异常说明 | 已满足 | `clean_assemble.py` 硬检查 `no_imputation`、`sentinels_not_filled`、`missing_not_filled`、`no_silent_repair`；`honesty` 字段；自检 E19、V8；`README.md:178-184` |
| 资源限制 | ≤50 个 UTF-8 文本文件、单文件 ≤500 KB、合计 ≤2 MB、无软链 | 已满足 | 30 文件 / 429,813 B；最大 `SKILL.md` 22,115 B；预检见 §4（改后复测） |
| 独立可核验 | 输入、规则、日志与输出可被独立复核、可复跑 | 已满足 | `scripts/check_result.py` 独立只读复核；`change_log.json` 带 `rule_id/line/inverse`；`tests/selftest.py` 92/92 |
| 提交说明 | `SUBMISSION.md` 的好任务 / 好作品 / 好效果三块 | 已满足 | `SUBMISSION.md` 三节齐全，无凭证/密钥；`GITHUB_URL.txt` 存在 |

### 1.2 评分维度与权重（task.md:42-48）

| 维度 | 分值 | 分项 | 当前包对照 |
|---|---:|---|---|
| 实际效果 | 40 | 完成度 15 / 正确性 15 / 完整性 5 / 可核验 5 | 主体已做：清洗表、变更、pending、报告、取证、工单报告；**缺口在极端输入形态（UTF-16、分号、值内单位后缀、带索引宽表）导致实际产物为空或含伪指标** |
| 使用增益 | 25 | 质量增益 15 / 效率增益 5 / 增益可验证性 5 | 三步脚本 + 独立复核 + 合成样例；不足：流程依赖 Agent 写入 decisions（见 §5 未选项） |
| 创新增益 | 15 | 新增能力 5 / 方法改进 5 / 创新证据 5 | 字节级取证、可逆修复、契约镜像、宽表投影、独立 verifier；均能在自检和产物中复算 |
| 可靠体验 | 10 | 易用性 3 / 稳定性 4 / 异常处理 3 | 正常路径与故障样例稳定 rc=0；边界格式失败时只降 partial/空表而非崩溃，但会损失完成度 |
| 生态贡献 | 10 | 文档 3 / 复用 4 / 分享 3 | SKILL/README/SUBMISSION/rules/unit-table/schema/examples 齐全；宽表最小示例在 `examples/minimal/` |
| GitHub 链接 | +5 | 公开作品链接 | `GITHUB_URL.txt` 指向 `yeyuetingyan/bohrium-paper2deck` 对应目录；需保持与 `repo-sync` 同步 |

## 2. 当前包逐项取证（只读）

### 2.1 输入形态覆盖

| 输入形态 | 状态 | 证据 |
|---|---|---|
| `case.json` 内联 `table/csv` 字符串 | 已满足 | `clean_prep.py:258-262`；样例运行 `examples/minimal`、`examples/faulty` |
| 顶层 `rows/records/data/items` 数组 | 已满足 | `clean_prep.py:264-267`；自检 A/B/G |
| 顶层/嵌套 `raw_bytes_b64` | 已满足 | `clean_prep.py:242-256`、`_nested_candidates:147-194`；自检 G/K11 |
| `materials/` 下 `.csv/.tsv/.txt` 文件 | 已满足（平铺目录） | `clean_prep.py:312-361`；样例 `examples/minimal/data.csv`；自检 G1 |
| **UTF-16 LE/BE BOM 原始字节** | **未落地（R3 候选 1）** | 探针 `probes/baseline/utf16_bom`、`utf16be_bom`：`_decode` 只尝试 UTF-8/cp1252/gb18030，结果 3 行全空、映射 0、status partial；top 83 提交方法明确提 UTF-16 post-decode audit |
| **分号分隔表 / 分号+小数逗号** | **未落地（R3 候选 1）** | `clean_kit.py:403-404` 只认 `\t`/`,`；探针 `semicolon`：mapped_fields=0、3 行全空、`delimiter_semicolon` 仅被报告；题面方向 3 明确“分隔符” |
| **长表 value 单元格带单位后缀**（`23.4%`、`1.15 V`、`24.8±0.3 mA/cm2`） | **未落地（R3 候选 1）** | 探针 `unit_suffix_long`、`interval_pm_suffix`：`value` 全部 `non_numeric`、待确认 3–4 行；`clean_wide` 有单元格拆单位，长表路径没有；题面方向 3 明确“数值与文本混排” |
| **宽表带 pandas 索引列 `Unnamed: 0`** | **部分满足（R3 候选 1）** | 探针 `wide_unnamed_index`：投影成功但把 `Unnamed: 0` 当成第 5 个指标，rows 2→10（应为 8），`metric="Unnamed: 0"`；`clean_wide.py:219-265` 仅跳过维度/ID 头 |
| 顶层 `table` 为 list-of-dicts | 未落地（候选 2） | `clean_prep.py:258-267` 只认 `rows/records/data/items`；探针 `table_list_dicts` prep rc=2 `no_rows` |
| 顶层 `data` 为子目录文件路径 | 未落地（候选 2） | `resolve_source` 不解析路径字符串；探针 `data_path_subdir` prep rc=2；`materials` 显式子路径同样 rc=2 |
| 字典为 CSV 文件 | 未落地（候选 2） | `clean_spec.py:547-566` 只识别 markdown 表格/JSON；探针 `dictionary_csv` 虽读到并报告 `present`，但 metrics=0 → assemble `blocked/dictionary_read` |
| 字典 `allowed_units` 用 `V / mV` 斜杠分隔 | 部分满足（候选 2） | `clean_spec.py:121-133` 的 `/` 保护导致整串当成一个单位；探针 `dict_units_slash`：Voc `qc_status=unit_not_allowed`、1 条 pending |
| 宽表/长表列名别名（`result` 等） | 部分满足（候选 2） | `references/field-map.json:4-15` value 只有 `value/val/数值/测量值/结果`；探针 `value_alias_result`：`value_raw=""`、3 行 missing；宽表 numeric_header 可猜但长表不能 |
| 输出契约扩展别名 | 部分满足（候选 2） | `clean_assemble.py:314-370` 覆盖常见名；探针 `contract_aliases`：`cleaned_csv`、`data_quality` 落入 unresolved → 软伤 `output_contract_values_resolved`、status partial |
| 宽表投影/长表正常路径 | 已满足 | 自检 W1–W7；`examples/minimal` 12 条、`examples/faulty` 14→13、`examples/case.json` 11→9 |

### 2.2 存储/编码故障与规则

| 项 | 状态 | 证据 |
|---|---|---|
| BOM/非法字节/编码声明不符/混编码/codec/replacement | 已满足（UTF-8 语义） | `clean_forensics.py:199-261`；自检 E4/E5；样例 `faults.json` 14 findings |
| mojibake/GBK 乱码/控制字符 | 已满足 | `clean_forensics.py:334-360`、`clean_assemble.py` 修复；自检 E8–E10、V1、V8 |
| 行尾混合/CRLF/末行换行/CSV 引号/截断/字段数/分隔符/空列/重复列 | 已满足（报告） | `clean_forensics.py:263-421`；样例 14 findings；semicolon 探针确实报告 `delimiter_semicolon`，但解析没利用它（候选 1） |
| 每指标单位/QC 规则只读核对 | 已满足 | `clean_qc.py:47-131`；自检 E12/E13、K、G；样例 QC 1 条越界、values_modified=0 |
| 零单位/空单位哨兵 | **部分满足（候选 2）** | 探针 `sentinel_blank_unit`：`-999`/`n.d.`/`-9999` 值正确判 missing_sentinel，但 `qc_status=unit_not_allowed`，`qc.unit_violations=3`；`clean_qc.py:72-74` 对空单位一律判违规，top 83 方法点名 zero-unit sentinel guard |
| 区间/± 值 | 已满足（保留 pending）/ 部分（带单位后缀时变 non_numeric） | `clean_kit.py:189-216`；探针 `interval_pm_suffix` 未拆后缀时 `non_numeric`；拆分后应进 `range_pending` 不取中值 |
| 重复候选 | 已满足（只给候选，不自动合并；顺序按输入出现） | `clean_prep.py:650-662`；自检 A4、E、W；D01/D02/D03 示例 |
| 宽表投影 | 已满足（正常宽表）/ 部分（索引列，候选 1） | `clean_wide.py:173-353`；自检 W1–W7；探针 `wide_unnamed_index` 多出伪指标 |
| 独立复核 | 已满足 | `scripts/check_result.py`；样例 `minimal`/`faulty` 均 21/21 通过（见 `bohrium/tmp/audit-dc` 记录） |

### 2.3 旧账对账（`AUDIT-dc-stats-2026-12-16.md` 等）

| 旧项 | 当时状态 | 本次核对 | 处置 |
|---|---|---|---|
| P2-1 `V-FIXES.md` 本机绝对路径 | 待修 | 已改为相对命令 | 收掉 |
| P2-2 随包自检报告旧工作区路径 | 待修 | `tests/selftest-report.json` E1 现为相对路径（R1 重生成） | 收掉 |
| P2-3 `SUBMISSION.md` 仍写 R01–R16 | 待修 | 已改 R01–R19/R20（随 R1/R2 更新） | 收掉 |
| 低优先① 空行跳过未文档化 | 未修 | 代码 `clean_kit.py:383-384` 仍跳过空行；SKILL/README 仍 0 处文档 | 本轮顺手在 README/SKILL 空行边界补一句（不改行为） |
| 低优先② 契约字段名不 strip | 未修 | `clean_spec.py:_contract_add:801` 已 strip/去反引号；V9 覆盖 | 已收掉 |
| 低优先③ `output_contract:null` 误判 blocked | 未修 | `clean_spec.py:_pick_key:280` 跳过显式 null；自检 K9/V9 | 已收掉 |
| 低优先④ V7b detail 误导 | 未修 | `tests/selftest.py` 当前 V7b 断言源码/detail 已核对（仍是诊断展示，不影响判据） | 低优先保留 |
| V12 非法 `decisions.json` 静默 | 未修 | `clean_kit.py:259-275 read_json_checked` + `clean_assemble` `declaration_problems`；自检 K12 | 已收掉 |
| R1 D1 `.txt` 严格表头 / D2 自动字典硬失败 | R1 引入、R2 待回滚 | commit `a29966f` 已回滚；本次基线副本 92/92 复现 | 已收掉；本轮不重新引入 |
| R2 宽表 + check_result + schema + minimal | 新增 | commit `54111df`/`a29966f` 保留；自检 W、examples/minimal | 保留；本轮只修索引列边界 |
| 旧审计 P3“报告数字/结果表一致” | 部分 | `report.md` 数值来自 result 聚合；`check_result.py` 独立复核 | 本轮无新增检查，只改实际产物 |

## 3. 三次出分复盘与假说（70.67 → 66.67 → 69.0）

- **160409 = 70.6667**：12-13 版 70/70；对“常规长表 + 元数据/json 契约 + 合成故障件”工作正常，但在更宽的隐藏输入形态上只拿基础分。
- **167605 = 66.6667（−4.0）**：R1 引入两个会**改死既有可读输入**的路径：D1 `.txt` 严格表头把 `a,b\n1,2` 判 `failed/no_rows`；D2 自动发现到字典文件但解析失败把 `dictionary_read` 升级成硬失败。若三案中有 1 案命中，单案扣约 12 分总分 / 3 = 4 分；与观测 −4.0 相符。复现已见 `REGRESSION-dataclean-ppt-2026-12-19.md` §3.3–3.4，R2 `a29966f` 回滚。
- **170498 = 69.0（回滚后 +2.33）**：D1/D2 收回，但还没回到 70.67；同时 R2 新增宽表投影可能对“带索引宽表”多出伪指标或对正常表覆盖不完整，且隐藏案的 UTF-16/分号/值后缀/空单位哨兵等边界仍未覆盖。**可检验假说**：本轮探针里，同一类“边界形态”会把实际清洗表从可用降成空表/非数值/多行伪指标；修复后若平台隐藏案包含这些形态，提升来自 cleaned 表行数/值/单位与报告一致，而非新增门禁。该假说未在平台隐藏案验证，不写成“必涨”。
- **公开榜单（2026-12-19 查询 API）**：当前最高 83.0（170075），82.67（170804），80.0（170729）；前 5 线约 79。高分提交的公开 `method` 明写：`UTF-16 post-decode audit`、`zero-unit sentinel guard`、`order-invariant dedup`、`interval/pm affine safety`、`57L SKILL`；另一份 79.67 提到 `case-sensitive unit-column Decimal SI conversion`、`5-state missing separation`、`leading-zero ID preservation`、`non-blocking QC audit`。这些是公开元数据线索，不是隐藏答案。

## 4. 候选改动（先定案，后改包）

### 候选 1（选中，P0）：输入字节与表格形态规范化

- **改什么（文件:行）**
  - `scripts/clean_prep.py:64-91` `_decode`：识别 UTF-16 LE/BE BOM 并按 UTF-16 解码；保留原编码标签。
  - `scripts/clean_forensics.py:147-432`：UTF-16 先解码再做“解码后审计”，避免把 UTF-16 的 NUL 字节误报成大量 control/invalid；记录 BOM 与解码后行号/证据。
  - `scripts/clean_kit.py:403-404` `csv_delimiter` 支持 `;`；`clean_prep.py:197-231` `_looks_tabular` 同步识别；`clean_forensics.py:378-383` 的 `delimiter_semicolon` 说明改为“已按分号解析并交付逗号 CSV”，不再误导为解析失败。
  - `scripts/clean_kit.py` 新增 `split_value_unit`；`clean_prep.py` 长表行解析与 `clean_assemble.py:725-750/831-872` 使用“值内单位后缀”作为有效单位，保留 `value_raw` 原样（例如 `23.4%` 不丢失原串）。
  - `scripts/clean_wide.py:219-265`：忽略 `Unnamed: *`/`index`/`row.names`/`#` 等 pandas 索引列，记录到 `ignored_columns`，不作为指标。
- **为什么是可被评分的强**：直接改变平台实际产出的 `rows.json` → `clean.csv`/`clean.json` 的 **行数、单位、数值、指标名**，以及 `result.json` 的 `rows_out/status/qc/report`；不是新增检查。探针 before：UTF-16/分号 0 映射、值后缀全 `non_numeric`、`Unnamed: 0` 多出 2 行伪指标；修复后这些输入产出真实可统计表。
- **预期影响**：命中任一隐藏案的编码/分隔符/值内单位/宽表索引形态时，实际效果（完成度/正确性/完整性）与可靠体验（稳定性/异常处理）上升；三案平均每一案从 partial/空表变可用，量级约 3–8 分总分（依命中面，未验证、不保证）。
- **风险**：低。触发条件只在现有正常样例不出现的形态；不改硬检查目录、不新增硬门槛；正常 `examples/case.json`、`examples/minimal`、`examples/faulty` 的 cleaned/result 核心字段应保持逐字节相同（改后按哈希核验）。分号表被解析后 `delimiter_semicolon` 仍作为格式取证记录，但不阻断。
- **成本**：约 100–150 行跨 4 个脚本；最终新增 X1–X9 共 9 条 selftest 断言（候选 1/2 合并覆盖）；不动输出契约。

### 候选 2（选中，P1）：运行时材料解析与零单位哨兵守卫

- **改什么（文件:行）**
  - `scripts/clean_spec.py:121-133` `_split_units` 支持 `"V / mV"`（仅空格斜杠，不拆 `mg/L`/`mA/cm2`）；`scripts/clean_spec.py:547-566` 增加 CSV 字典表解析（`.csv` 或逗号表头），支持包装对象。
  - `scripts/clean_prep.py:258-267` 接受 `table` 为 list-of-dicts；`resolve_source` 识别顶层 `data`/`table` 等路径字符串及 `materials[]` 显式相对路径（相对 `case.json` 目录，跳过字典/工单/README）。
  - `references/field-map.json` 补充常见英文同义词（value: `result/measured_value/reported_value/reading`; metric/material/unit 等），不改变现有列命中。
  - `scripts/clean_assemble.py:314-370` 补充 `cleaned_csv`、`data_quality` 等契约别名。
  - `scripts/clean_qc.py:70-96`：当值为 `None`（缺失/哨兵/区间未裁决）且本单位为空时，`unit_ok=None` + 说明，不再判 `unit_not_allowed`；`clean_assemble.py` 对应 `qc_status` 保持非错误（`not_applicable`），不把 sentinel 同时记成单位违规。
- **为什么是可被评分的强**：把 `dictionary_csv` 从 `blocked` 变可用、把 `value_alias_result` 从 3 行 missing 变可解析、把 `contract_aliases` 从 null/partial 变有值、把 `sentinel_blank_unit` 的 QC 报告从 3 条 unit violation 降为 0、把 `table_list_dicts`/路径输入从 `no_rows` 变有行。改变的是 `result.json` 契约字段/QC/状态与 `clean.csv` 实际值。
- **预期影响**：字典/格式变体命中时提升实际效果与可靠体验；契约字段解析成功可避免 `partial` 软伤；哨兵守卫让质量报告不再误报单位违规（正确性 15 / 完整性 5）。
- **风险**：中低。CSV 字典仅在存在 `metric` 列时启用，自动发现的散文文件仍走 soft；路径解析只接受存在的文件且跳过 aux；字段别名可能把少见列名映射到标准字段（已限制在明确同义词，验证无冲突）；不新增硬检查。需核验正常样例哈希不变。
- **成本**：约 80–120 行跨 4 个脚本 + JSON 配置；最终与候选 1 合并为 X1–X9 共 9 条 selftest 断言；不动输出契约。

### 候选 3（不落地，未验证/建议不改）：`value_std` 改按字典 `canonical_unit`

- **观察**：`examples/faulty` 字典里 Cs concentration 仅允许 `µM, M`，但输出 `unit_std=mM`；PCE 允许 `%`，输出 `unit_std=fraction`；与工单“按数据字典单位规则统一单位”存在口径张力（`clean_prep.py:37-48` 写死全局 `TARGET_UNITS`）。
- **不落地原因**：这会改动 `examples/minimal` 和 `examples/faulty` 的正常产物哈希，违反 lead “正常案例核心字段哈希逐个相同”的验收；且字典 `allowed_units` 列表顺序未必是 canonical，需另立契约/规则，不能凭本轮证据猜。标记 **未验证、建议不改**，留给 lead 决定是否允许改基线。

### 其他未选项（记录，不改）

- **自动补齐 decisions 修复**：可减少 Agent 漏写 `decisions.json` 时残留的 mojibake/control char，但会把“不静默修复”变成默认自动执行，触及现有 E6/V8 语义与政策风险；本轮不选。
- **把 BOM/行尾工单项标 done**：当前 `refused_by_policy` 是明确自洽策略；改成 done 需要改工单契约与自检，且不能证明提升评分；不选。

## 5. 实施顺序

1. 先按候选 1/2 做小步修改，保留每个文件的基线副本（`ref-170498/`）。
2. 跑 92+ 新断言，所有旧断言必须仍过；对 3 个既有样例计算 `clean.csv`/`result.json` 核心字段哈希，确认与基线逐字节相同。
3. 对探针矩阵复跑 before/after，确认仅缺陷路径变化。
4. 包体预检、repo-sync 同步/提交、`--dry-run`、写最终读数与报告（不提交、不更新 ledger）。

## 6. 落包实测读数（2026-12-19，Step 3）

### 6.1 改动文件与提交

- 包内改动 13 个文件：`scripts/clean_kit.py`、`clean_prep.py`、`clean_forensics.py`、`clean_spec.py`、`clean_wide.py`、`clean_assemble.py`、`clean_qc.py`、`references/field-map.json`、`README.md`、`SKILL.md`、`SUBMISSION.md`、`tests/selftest.py`、`tests/selftest-report.json`；未新增文件、未删除文件。
- 基线副本：`bohrium/tmp/dataclean-r3-2026-12-19/ref-170498/p2/dataclean`（改动前与 `bohrium/p2/dataclean` 逐文件 MD5 相同）。
- `repo-sync/p2/dataclean` 与工作包 30/30 文件 MD5 相同；已推 GitHub 的 commit：`c57a1f9`（`p2: dataclean R3 boundary fixes (UTF-16, semicolon, value units, wide index, sentinel QC)`）。
- 没有新增硬门禁、没有改 `output_contract` 语义、没有改输出 JSON schema 的字段集合。正常样例仍走原有路径（新增逻辑只在缺陷/边界形态触发）。

### 6.2 selftest

- 最终命令：`D:\Python\python.exe tests\selftest.py --json tests\selftest-report.json`（包目录内，`PYTHONDONTWRITEBYTECODE=1`）。
- 结果：**101/101 通过，rc=0**（旧 92 项全部保留且通过，新增 X 组 9 项：`X1` UTF-16LE 解码后审计、`X2` UTF-16BE、`X3` 分号+小数逗号+BOM、`X4` 长表值内单位后缀/±、`X5` 零单位哨兵守卫、`X6` `Unnamed: 0` 索引宽表、`X7` CSV 字典 + `V / mV`、`X8` `result` 列名 + 契约别名、`X9` `data` 路径 + `table` 对象数组）。
- `check_result.py` 独立复核三个既有样例的输出目录：均为 `21/21`，rc=0。

### 6.3 正常样例 before/after（必须完全相同）

比较脚本：`bohrium/tmp/dataclean-r3-2026-12-19/compare_baseline.py`；证据：`.../normal-compare/compare-result.json`。对 `examples/case.json`、`examples/faulty/case.json`、`examples/minimal/case.json` 分别以 170498 基线和当前包跑 `clean_prep.py → clean_assemble.py`，9 个输出文件（`clean.csv`/`clean.json`/`result.json`/`change_log.json`/`pending.json`/`faults.json`/`report.md`/`workorder_report.json`/`verification.json`）全部逐字节 MD5 相同，核心字段相同：

| 样例 | `clean.csv` MD5（前后相同） | `result.json` MD5（前后相同） |
|---|---|---|
| `examples/case.json` | `0e86f84cea49391a3024a31ad3bd7bfe` | `40d478f1b5122cc40aec41d094efa1c8` |
| `examples/faulty/case.json` | `33babfbc1b964ed32f428fde794e6b56` | `3cdb4ff17d205c5384215938512a59b4` |
| `examples/minimal/case.json` | `6b3f39abcef754344df8cea016270ac5` | `2cefea6ac016bd63bb33122d4961d1ad` |

说明：`examples/faulty` 的零单位守卫只对缺失/哨兵行生效（`is_missing=True`）；截断行 R014 的 `unit_not_in_metric_dictionary` 待确认仍保留，因此其 `pending`/`result.json` 与基线完全相同。

### 6.4 探针矩阵 before/after（只改缺陷路径）

探针脚本：`bohrium/tmp/dataclean-r3-2026-12-19/probes/probe_matrix.py`；证据：`.../probes/baseline{2}/probe-results.json` 与 `.../probes/after/probe-results.json`。19 个夹具结果：

| 夹具 | 170498 基线 | 当前包 | 变化 |
|---|---|---|---|
| `utf16_bom` | partial，3 行/0 字段映射 | ok，2 行正常值/单位 | 修复；仅报 `bom_utf16le`，无 NUL 误报 |
| `utf16be_bom` | partial，2 行空值 | ok，2 行 | 修复 |
| `semicolon` | partial，0 映射 | ok，3 行 | 分号解析为真实字段 |
| `semicolon_decimal` | partial，0 映射 | ok，2 行，`material=CsPbI3` | 分号+小数逗号+BOM 修复 |
| `unit_suffix_long` | partial，4 行 non_numeric | ok，4 行，值/单位拆分 | 修复 |
| `interval_pm_suffix` | partial（`value_coverage`） | 同左（仍 partial） | 仅把值内单位 `%`/`V`/`mA/cm2` 拆出；不冒充点值 |
| `sentinel_blank_unit` | partial；sentinel 行 `unit_not_allowed`，3 条 QC 单位违规 | partial；sentinel 行 `qc_status=not_applicable`，0 条单位违规 | QC 误报修复（剩余 `value_coverage` 来自缺失行，不伪造值） |
| `wide_unnamed_index` | ok，10 行（多 2 行伪指标 `Unnamed: 0`） | ok，8 行 | 索引列忽略 |
| `dict_units_slash` | ok，但 Voc `unit_not_allowed` | ok，Voc `qc_status=ok` | 斜杠允许单位解析 |
| `dictionary_csv` | assemble blocked（`dictionary_read`） | ok，2 行 | CSV 字典解析 |
| `value_alias_result` | partial，3 行 missing | ok，3 行 | `result` 别名映射 value |
| `contract_aliases` | partial（`output_contract_values_resolved`） | ok，2 行，无 unresolved | 契约别名解析出值 |
| `data_path_subdir` | prep rc=2 | ok，2 行 | 显式 `data` 路径 |
| `materials_path_subdir` | prep rc=2 | ok，2 行 | `materials[].path` |
| `table_list_dicts` | prep rc=2 | ok，2 行 | `table` 对象数组 |
| `dict_fullname` / `leading_zero_id` / `long_unnamed_index` | 已 ok | 已 ok（hash/结果不变） | 无回归 |

### 6.5 包体预检与 dry-run

- 包体：**30 个文件**，总字节 **462,827 B**，最大文件 `scripts/clean_assemble.py` **96,231 B**；全部 UTF-8 文本、无 NUL/二进制、无符号链接、无 `__pycache__`；≤50 文件 / ≤500KB 单文件 / ≤2MB 总量全部通过。
- `repo-sync/p2/dataclean`：30/30 文件 MD5 与工作包一致。
- 一次 `--dry-run`（未提交真实 attempt，未改 ledger/配额）：命令在 `bohrium/tmp/p2-trace` 下执行，日志 `bohrium/tmp/dataclean-r3-2026-12-19/dry-run.log`；**rc=0**，`bundle_bytes=110125483`，`bundle_sha256=f4e84372e193030fa98e2dfd6b353fac25b9c998895fecafcef0cb460f16235b`。`status=dry_run`；dataclean 剩余提交次数与 ledger 未动。

### 6.6 一句话（可被评分的强）

这一版相对 170498 更强的地方：在平台真实运行的输入里遇到 **UTF-16 BOM、分号/小数逗号、U+FEFF 与声明 utf-8、值内单位后缀、`Unnamed` 索引宽表、CSV/斜杠单位字典、`data` 路径或 `table` 对象数组、`result` 列名、契约别名、零单位哨兵** 等边界形态时，平台产出的 `clean.csv`/`clean.json`/`result.json` 会多出真实可统计的行、正确的值与单位、正确的状态和 QC 报告（而不是只多一层本地检查或只保护边界）；这些变化直接作用于任务的“实际效果（完成度/正确性/完整性/可核验）”维度。**不承诺必涨**：它依赖隐藏/实际运行案例包含这些边界形态，当前仅有探针矩阵和既有样例回归证据，不是平台隐藏评分结果。已确认三个既有正常样例全部输出文件逐字节不变，未把边界保护当作评分增益。

### 6.7 本轮未做/未改

- 未执行任何非 `--dry-run` 提交；未改 `bohrium/status/S06`、`G04` 密封包、ledger 或提交次数。
- 候选 3（按字典 `canonical_unit` 改 `value_std`）未落地；理由是会改既有正常样例哈希。
- `repo-sync` 中本报告与 handover 的提交在最终推送后附在交接记录；不改竞赛包以外的代码。
