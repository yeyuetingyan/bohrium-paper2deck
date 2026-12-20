# SUBMISSION.md

## 好任务

**面向的任务**：把**已发表汇总表的转写件**（或文献抽取记录）清洗成一张可统计、可追溯的数据表 ——
列名归一、单位统一、重复录入处理、缺失与异常报告；同时**排查输入字节层的存储/编码故障**，
按现场给的**数据字典**套用每指标的单位/QC 规则，按**清洗工单**逐项执行并报告完成情况，
把交付契约要求的字段镜像到结果根层。

**二期题面的口径（逐字）**：「actual published aggregate table transcriptions with explicitly
injected storage/encoding faults, dictionary, per-metric unit/QC rules and an explicit cleaning
workorder. Not raw experiments.」+「Do not infer population statistics or impute missing/invalid
source values.」

**适用对象与场景**：做 meta 分析 / 综述汇总表的研究者；从 PDF、OCR 或抽取工具拿到一张
"看起来是数字、其实是坏字节"的表；需要向合作者或审稿人交代"每个数值来自哪张表哪一页、
以及我到底改过什么"的人。

**典型输入**：一张表（CSV/TSV/JSON 数组，或**原始字节**的 base64）+ 一份数据字典 +
一份清洗工单 + 一份 output_contract；单元格里可能夹着 `Î¼M`、`Â°C`、`â€“`，行尾可能混着
CRLF/CR/LF，某行可能少几个字段，某个字节可能根本不是 UTF-8。

**期望产出**：`clean.csv` / `clean.json`（原表口径与标准口径**并列且各自同口径**，列语义见表内
`columns` 键与 `report.md` 的「列语义」节）、`change_log.json`（行级变更，每条带物理行号）、
`pending.json`（待确认）、`report.md`、`faults.json`（故障取证 + 修复结果）、
`workorder_report.json`（工单逐项）、`result.json`（契约字段镜像到根层）、`verification.json`。

**明确不处理**：PDF 解析、文献检索、数值的物理合理性判断、总体统计量推断、
缺失/无效原值的插补、跨文献的同义不同物合并（只建议不落表）。

**为什么值得做**：这一期真正的坑不是"写个换算函数"，而是三个**看起来像做完了**的假象：

1. **单位坏在字节里**。`Î¼M` 认不出来，如果"顺手改成 `µM`"再换算，就等于**静默伪造了原值**；
   如果不管它，这一行就永远换算不了。正确做法是先取证（附字节证据）、再决定修不修、修了必须可回退。
2. **缺失被当成读数**。`-999` 是哨兵不是数值。按普通数值解析，它会拉低整列均值；
   按缺失处理，它必须保持 `null` —— 而任何"用均值补上"的动作都违反题面禁令。
3. **越界值被"修正"**。PCE 240% 明显不合理，但改成 24% 是**伪造数据**；
   正确做法是原值留在表里、写进待确认清单、在报告里点名。

机器能核验的正是这三件事："故障有没有证据"、"修复有没有声明且可回退"、"缺失有没有被填"。
所以把这三件事做成带核验的流水线，比让 Agent 每次凭直觉删行/补值可靠得多。

## 好作品

**分工**：

| 部分 | 职责 |
|---|---|
| `scripts/clean_kit.py` | 原语：单位表（含复合单位与量级保护）、数值/区间/± 解析、字段归一、**缺失哨兵表**、安全换算、**带行号的 CSV 解析** |
| `scripts/clean_forensics.py` | **字节级取证**：BOM / 非法 UTF-8 / mojibake（cp1252 回环可验证，不是模式猜测）/ GBK 乱码特征 / 混编码 / 控制字符 / 行尾 / CSV 引号 / 截断行；每条带 `line` + `byte_offset` + `evidence_hex` + `evidence_repr` |
| `scripts/clean_spec.py` | **容错读取现场材料**：字典（JSON 与 markdown 表格）、工单（列表/编号行/表格）、output_contract；`present` / `found` / `uncertainty` 三分 |
| `scripts/clean_qc.py` | 每指标单位/QC 规则的**只读**核对；越界只产出报告，`values_modified` 恒为 0 |
| `scripts/clean_prep.py` | 预处理：列映射、哨兵前置、单位现状、重复候选、取证、材料摘要；宽表自动投影（`clean_wide.py`） |
| `scripts/clean_wide.py` | 宽表 → 长表确定性投影：指标列/单位来源/`wide` 谱系与 `wide_table.json` 可复原快照 |
| `scripts/check_result.py` | 只拿最终输出目录独立复核 21 项（行数守恒、原值、报告数字、契约与内建 checks） |
| `scripts/clean_assemble.py` | 清洗 + **29/30 项核验（硬 22）** + 修复执行（可回退、且必须留下痕迹）+ 工单逐项报告 + 契约镜像 + 交付 |
| `references/rules.md` | **规则库 R01–R20**：编号、适用条件、失效情形、冲突优先级（二期新增 R11–R20；R20 为宽表投影） |
| `references/unit-table.md` | 单位换算表与"量级离谱不换算"的保护规则 |
| `references/field-map.json` | 字段同义词 + 允许单位白名单（改这里即适配新数据） |
| `examples/` | 一期合成抽取记录 + **二期故障转写件**（真实字节 + 字典 + 工单 + 契约）；`minimal/` 为字节文件驱动的宽表最小示例 |
| `schema/` | `result.schema.json` 与 `workorder.schema.json`（顶层契约参考） |
| `tests/selftest.py` | **107 项断言**真跑全流程（一期 23 + 二期 47 + round-1/审核整改 15 + W 宽表 7 + X 边界 9 + Y R4 6） |

**主要判断规则**：

1. **原始值永不改动**：换算只写 `value_std`；故障修复只写 `unit_repaired`/`value_repaired`；
   `value_raw`/`unit_raw` 永远留原样。
2. **缺值不填**：`value=null` 且进待确认；`missing_not_filled` 与 `no_imputation` 双重核验。
3. **哨兵优先于数值解析**：`-999` 在 `parse_number` 之前就被认成缺失。
4. **不静默修复**：检出不改；要改必须声明，改了就写 `change_log`（`rule_id=R11` + `inverse`）
   **并在产物数据里留下痕迹**；修不了的按真实原因拒绝（`refused_unsafe` / `refused_by_policy`），
   绝不把"没改"记成"已修复"。`no_silent_repair` 检查的是痕迹，不是日志自洽。
5. **越界只报告**：QC 越界、单位不在指标允许列表、区间不取中值 —— 全部只进 `pending`。
6. **现场材料三分**：声明了没有 / 读到了没有 / 读到了哪部分没读懂；声明了却读不到 → `blocked`。
7. **契约必须落地**：每个契约字段出现在 `result.json` 根层；取不到具体值的记 `null` 并**判失败**
   （空壳镜像不算落地，也不编造值）。
8. **两条硬伤的边界**：认不出的单位不再是"单位越界硬伤"，而是"必须在待确认里报出来"
   （`uninterpreted_units_reported`）—— 报告了就是 `partial`，瞒着才是 `blocked`。
9. **人工覆盖也要过闸**：`unit_overrides` 必须过白名单 + 量纲校验，跨量纲（V→s）或白名单外
   （furlong）一律拒绝并记硬伤 —— 人工声明不能成为绕过核验的后门。
10. **一个读数一个口径**：`(value, unit)` 同属原表口径，换算口径只在 `(value_std, unit_std)`；
   列语义写进 `result.columns` 与 `report.md`。`value_unit_consistent` 拦"原值 + 目标单位"的假读数。
11. **交付物字节自证**：交付前核**磁盘字节**（全 LF、无 BOM），而不是核日志里的自我声明。

**如何复用到新数据**：只依赖 `case.json` / `materials/`。换列名改 `field-map.json` 的 `fields`，
换单位改 `clean_kit.py` 的 `UNITS` + `allowed_units`，换字典/工单格式改 `clean_spec.py` 的
候选键与列同义词表 —— 脚本逻辑不用动。

## 好效果

**做过的验证**（全部可复跑，命令见下）：

```bash
python tests/selftest.py --json tests/selftest-report.json
```

- **107 项断言 107/107 通过，退出码 0**。其中一期原有的 23 项（含 5 组"故意做错"的裁决与
  2 条降级路径）**全部保持通过，断言语义全部保留**；二期 47 项 = E(19) + F(2) + G(2) + V(24)；
  round-1 回归 12 项（K 组）= 单位表微符号与常用单位（`mg/L`、`µg/mL`/`μg/mL`、`ng/mL`、`ng/L`、
  `pg/mL`、`mmol/L`、`L`、`mL`、`µL`、`‰`）、`parse_number("1,234")` 千分位、契约
  list/list-of-dicts/JSON Schema/`null`/别名、`mg/L`+`µg/mL` 临时案例端到端与 QC 单位等价、
  损坏的 `decisions.json` 记入 `declaration_problems`、嵌套 `materials[].raw_bytes_b64`、
  文本扫描跳过字典/工单；round-2 回归 W 组 7 项 = 宽表投影/单位来源/原表快照/哨兵/assemble 守恒/
  标准长表负向/无字典宽表；R3 边界 X 组 9 项 = UTF-16LE/BE 解码后审计、分号+小数逗号+BOM、
  长表值内单位后缀/±、零单位哨兵守卫、`Unnamed: 0` 索引宽表、CSV 字典与 `V / mV`、
  `result` 列名与契约别名、`data` 路径与 `table` 对象数组；R4 回归 Y 组 6 项 = 区间/± 仿射换算
  （°C→K 偏移、%→fraction 宽度缩放）、端到端区间标准界限与不取中值、point estimate 仿射、
  打乱行序去重建议/指纹一致、内容指纹合并跨行序结果一致、`keep=suggested`/`drop=all_others` 简写。判据调整共两处，都在 好作品/整改记录里写明、且都是**变严**：
  ① `units_allowed` 把"认不出的单位"拆给新增的 `uninterpreted_units_reported`（要求必须上报）；
  ② 老断言 C3 由"未知单位进待确认"收紧为"未知单位进待确认 **且**单位未被改写、无换算"。
- **一期合成脏数据（11 行）**：3 组重复候选、4 处需换算、7 条问题；正常路径
  `rows_in 11 → rows_out 9`（合并 2 行，均带理由），标准值覆盖率 **0.889**，`status=ok`，29 项核验全过。
- **二期故障转写件（17 个物理行 = 表头 1 + 数据 16）**：检出 **14 条**存储/编码故障，横跨 **12 类**
  （`bom_utf8` / `invalid_utf8_bytes` / `encoding_mismatch_declared` / `mixed_encoding` /
  `codec_guess` / `decode_replacement` / `mojibake`×3 / `control_char` / `line_ending_mixed` /
  `missing_final_newline` / `csv_quote_unbalanced` / `truncated_row`），
  每条都带行号与原始字节 hex。按 RFC4180 切逻辑记录后 `rows_in 14 → rows_out 13`（合并 1 行；
  第 15–17 行是**同一条未闭合引号记录**，不冒充行边界、不拆幽灵行），覆盖率 **0.692**，
  **30 项核验全过，`status=ok`，退出码 0**。
- **字典**：从 markdown 表格读出 6 个指标（含允许单位与 QC 上下限）。
- **工单**：读出 9 条并逐条给出终态 —— `done` 3、`pending_declaration` 1（工单要求修 mojibake，
  但其中 1 处未声明修复：不静默修）、`refused_by_policy` 3（**第 7 条要求均值插补 → 与题面禁令冲突，
  拒绝执行**；第 1、3 条要求去掉 BOM / 统一行尾 → 作用于**输入文件字节**，本流水线不回写输入文件，
  如实拒绝而不是假装修了）、`refused_unsafe` 1（第 15 行未闭合引号无法无损恢复 → 拒绝）、
  `needs_human` 1（"按课题组惯例处理"没有可识别动作 → 不猜）。
- **输出契约**：8 个字段全部镜像到 `result.json` 根层，`unresolved` 为空。
- **四条"看起来做完了"的假象被实测挡住**：
  1. 不给修复声明时 → **0 条 R11 变更，14 条 finding 全为未修复**，工单 3 条 `pending_declaration`；
  2. 声明修复后 → 恰好 2 处**单元格级**执行（2 处 mojibake），每条带 `inverse`；
     `unit_raw` 仍是乱码 `Î¼M`，修复结果只在 `unit_repaired`；文档级 2 处被如实拒绝执行；
  3. PCE `240 %` 原值原样留在 `clean.csv`，同时进 `pending(qc_out_of_range)`；
     `-999` / `N/A` 两处哨兵都没有被改写、没有被填补；
  4. **交付物行尾实测为 LF**（`clean.csv` CRLF=0 / bareCR=0 / LF=16，全部交付物无 CR 无 BOM），
     且把写出改回 `\r\n` 会让 `delivered_eol_lf` 立刻判 blocked（已实测反证）。
- **降级路径**：声明了字典却读不到 → `present=True/found=False` → `blocked` + 退出码 2，
  硬伤点名 `dictionary_read`（**不假装读过**）；契约字段取不到具体值 → 字段照样进根层、值记 `null`，
  `output_contract_mirrored` 仍 pass 而 `output_contract_values_resolved` 记软伤 → 整单 `partial`
  （**不判死**：题面要的字段进了根层、也没有编造值）。
- **真实运行形态**：数据放在 `materials/table.csv`（**真实字节文件**，不是内联字符串）时同样工作 ——
  从文件字节检出 BOM / mojibake / 行尾混乱，内联 JSON 字典被读出，契约字段落到根层。
  这条路径由自检 G 组覆盖；期间发现并修掉了一个真 bug：`materials/` 曾按**当前工作目录**
  而不是 case 所在目录解析，从别处调用会误报 `no_rows`。
- **独立验收后的整改**：验收报告 `status/verify-dc-2026-12-13.md` 的两轮共 11 条否决项
  （首轮 V1–V7 + 复验 V8–V11）**全部采纳并修复，无一条驳回**，
  逐条记录（根因 / 改法 / 回归断言 / 反证 / 复跑方式）见 [`V-FIXES.md`](V-FIXES.md)。
- 包内**只有文本文件**（`.md` / `.json` / `.py` / `.txt`），无二进制、无 `__pycache__`；
  故障样例的原始字节以 **base64 字符串**存在 `case.json` 里，解码后与真实 `.csv` 字节完全一致。

**仍会失败或有限制的地方**（如实写）：

- **不判断物理合理性**：把 24% 写成 240% 只要单位换算自洽就查不出来 —— 这正是 QC 上下限存在的理由，
  但没有字典时就没有任何越界判断（程序会明说"无规则"，不会发明默认区间）。
- **编码取证的覆盖有限**：`mojibake` 的判定基于 cp1252/latin-1 回环，**可验证**；
  GBK 侧只做特征字提示（`mojibake_gbk`，`confidence=medium`，不自动替换）；
  其它编码（Big5、Shift-JIS 等）目前只在 `invalid_utf8_bytes` + `codec_guess` 层面报告，不做还原。
- **结构性故障不可修**：未闭合引号、截断行、已丢信息的非法字节、GBK 侧乱码 —— 只报告、
  标 `uncertain`，需要回原始字节 + 正确编码重解。本包不声称能修好它们。
- **文档级故障不修**：BOM / 行尾 / 末行换行描述的是**调用方输入文件**的字节。本包只产出、
  不回写输入文件，因此声明了也一律 `refused_by_policy`（`not_applicable_to_input_bytes`）。
  交付物自身的行尾/BOM 由 `delivered_eol_lf` / `delivered_no_bom` 保证 —— **输入文件不会被本包改好**，
  这一点不要误读。若需要真正修输入文件，请显式要求"允许回写"（本包当前不提供）。
- **同义建议的依据是字符串关系，不是语义**：`METRIC_ABBREV` 是人工维护的小表（PCE/Voc/Jsc/PLQY/
  FF/EQE/IQE 的全称与中文名），表外的写法（缩写变体、拼写错误、不同语言的命名）不会被认出；
  材料侧只认"同表内 NFKC+小写相同但字面不同"。所有建议都只进待确认，不落表。
- **QC 量纲比较依赖白名单**：跨量纲覆盖校验用的是 `field-map.json` 的"量纲→单位"结构；
  白名单里没有的学科特有单位只能靠字符串比对，无法判断量纲。
- **字典/工单的格式容错有边界**：字典的字段语义（`description`）只做摘要，不参与任何判断；
  工单条目靠关键词分类到 10 类动作，读不懂的进 `needs_human`（不是猜着执行）。
  哨兵表在散文段里时只取**反引号内**的 token，没加反引号就取不到（会明说池子里只有内置默认）。
- **重复候选的判定键较粗**：`material+metric+condition+experiment`，不含 `source`/`page`，
  所以同一张表里的"区间行"可能与"点值行"同组 —— 它只给候选，不自动合并，合并必须声明。
- **没有在真实（非合成）汇总表上做过对照实验**：本包不含任何固定案例的答案，
  故障样例是为演示各类故障而**人工注入**的，未声称跑过官方 A/B 或与 gold 做过比对。
- **规模**：验证规模在 11–17 个物理行（9–14 条逻辑记录）；更大规模只保证复杂度线性（每行常数次比对），
  没有做过压力测试。
- **宽表支持范围**：缺 `metric`+`value` 列、至少两个指标列、至少一个行标识/元数据列时自动投影为长表；
  原表完整快照保存在 `wide_table.json` 并随输出交付，投影行带 `wide` 谱系（原行号/原列/原值）。
  只有一个指标列、缺行标识列或单位不可识别时不猜测性转置，仍在 `unmapped_columns` 报告。
  round-2 的宽表回归只在合成案例上验证，**没有**在官方固定案例上跑过；仍须以平台实际评分为准。
- **round-1 修复的可信度边界**：新增的 `mg/L`/`µg/mL` 等换算与契约形态解析只由自检 K 组的临时
  案例与单元级断言覆盖，**没有**在官方固定案例上跑过；仍须以平台实际评分为准。
