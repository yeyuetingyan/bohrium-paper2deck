# 独立验收整改记录（V1–V11）

- 验收报告：`status/verify-dc-2026-12-13.md`（验收人 verify-dc，2026-12-13；两轮：首轮 V1–V7 + 复验 V8–V11）
- 对象：本包（`p2/dataclean`）
- 结论：**11 条否决项全部采纳并修复，无一条驳回**；每条新增回归断言，断言名与 V 编号一一对应。
- 自检：`python tests/selftest.py` → `{"total": 82, "passed": 82, "failed": 0, "ok": true}`，rc=0（round-1 增补 K 组 12 项回归后）。

**为什么没有一条被驳回**：7 条全部是「声明与实现不一致」或「产物与日志不一致」的可复现事实（验收员附了最小复现脚本与字节级证据），不是口味之争。其中 V1 是崩溃、V2 是交付物字节与声明相反、V4 是"声称可修但结构上不可达"，都属于必须改的类型；V3/V5/V6/V7 改动量小、且都能收敛到一条硬核验上，没有拒绝的理由。

| # | 严重度 | 处理 | 根因 | 改法 | 回归断言 |
|---|---|---|---|---|---|
| V1 | 崩溃级 | ✅ 修 | `clean_forensics` 造 `mojibake_gbk` 时不写 `repair` 键，而 `clean_prep` 在"单位认不出"分支无条件下标取 `mf['repair']['to']` → `TypeError`、rc=1、零产物 | `clean_prep` 的提示改为 `(mf.get('repair') or {}).get('to')` 并分两支：有修复建议才写"疑似应为 X"，否则写"不自动还原，需对照原文确认"；`clean_forensics.add()` 的 `repairable` 改为由"有没有 repair 协议"推出，从结构上杜绝"声明可修却没有协议" | **V1 / V1b / V1c**（`Tc=0`、plan/rows/faults/issues 四件齐全、检出 `mojibake_gbk`、单位认不出时进 pending 且提示说真话） |
| V2 | 交付级 | ✅ 修 | ①`clean.csv` 用 `csv` 默认 `lineterminator="\r\n"` + `newline=""` → Windows 上 100% CRLF，与工单「统一为 LF」相反；②`no_silent_repair` 只比对 `applied` 与 `change_log` 的 id 集合，两者同源 → "报告说修了、数据没变"照样 pass（自证循环） | ①交付表改用 `lineterminator="\n"` 渲染成文本再落盘，并新增**两条硬核验**：`delivered_eol_lf`（读**磁盘字节**，非日志自述）、`delivered_no_bom`；②文档级故障（BOM/行尾/末行换行）改为 `declined(not_applicable_to_input_bytes)`，**不再记 applied**；③`no_silent_repair` 现在要求 effective 修复必须在**产物数据**里留下痕迹（`storage_repairs`），否则判失败 | **V2**（纯 CRLF 输入 → 交付 clean.csv 只有 LF）、**V2b**（文档级 → declined + delivered_eol_lf pass）、**V2c**（声明了却改不动 → declined，且不出现在 R11"已修复"里）、**V2d**（全部交付物无 CR 无 BOM，含 result.json/report.md） |
| V3 | 高 | ✅ 修 | `unit_overrides` 直接改写工作副本，而 `units_allowed` 只看 `_unit_interpreted=True` 的行 → 覆盖成 UNITS 表外的 `furlong` 被排除、覆盖成 `s` 还能把 1.15 V 换算成 0.000319444 h，`status` 仍 ok | 覆盖必须过 ①白名单（`field-map.json` 的 `allowed_units`，比较用规范化单位）②量纲校验（量纲表由 `allowed_units` 的"量纲→单位"结构现成得到，`V` 不在换算表里但量纲是 voltage）；不通过则**拒绝覆盖**、保持原单位、进 `pending(unit_override_rejected)`，并新增硬核验 `unit_override_valid`；`R01u` 的 `reason` 为空另记待确认 | **V3**（V→s 被拒：blocked + `unit_override_valid` 硬伤 + 原值原单位不变 + pending 带 `dimension_mismatch`）、**V3b**（同量纲白名单内的 V→mV **仍被接受**，R01u 带物理行号 —— 证明闸门不是一刀切）；老 **C3** 同步收紧（仍断"未知单位→进待确认+不换算"，另断单位未被改写、无 R02） |
| V4 | 诚实级 | ✅ 修 | `control_char` 标 `repairable=True` 但 `repair={"op":"strip_control","to":""}` **没有 `from`**，`_repair_findings` 恒走 `token is None` → 拒绝，理由还是假的「找不到该行对应的记录」 | 真修：`repair` 补 `from`（待删除的控制字符本身），逐单元格删除；拒绝理由按真实原因拆分（`repair_protocol_incomplete` / `row_not_found`）；`repairable` 的默认值由 repair 协议推出，不再出现"声明可修却无协议" | **V4**（声明后 repaired=True、R11 带 `from`、行内 NUL 真的消失） |
| V5 | 中 | ✅ 修 | `clean_log` 里 R02/R05 条目**连 `line` 键都没有**（7/11 条），与「每个改动都能沿物理行号回到输入」不符 | 所有变更分支补 `line`（R01u/R02/R04/R05/R11）；新增硬核验 `changes_have_line`，缺行号即 blocked | **V5**（`change_log` 每条都有 line，且 `changes_have_line` 通过） |
| V6 | 中 | ✅ 修 | 规则 R06「同义名归一（只建议）」在 `rules.md` ×2 与 `plan.rules` 声明，产物**零实现**；验收员的 `power conversion efficiency` / `光电转换效率` 没被认出，QC 也套不上 | 真实现，且**只建议不改写**：①字典指标的已知全称/中文名/缩写写法表 `METRIC_ABBREV`（PCE/Voc/Jsc/PLQY/FF/EQE/IQE）②同表内同一材料 NFKC+小写相同但字面不同。建议进 `plan.synonym_suggestions` → `pending(synonym_suggestion)` → `result.synonym_suggestions` → `report.md` 专节；新增软核验 `synonyms_advised`（建议必须进待确认且**无一处被改写**）。顺带修正 `plan.rules` 的编号错位（原来 R06 写成"变更记录"、R08 才是，与 `rules.md` 对不上） | **V6**（指标全称/中文名 → PCE 建议 ≥2 条 + 材料写法建议 + 进 pending）、**V6b**（clean 表里仍是原写法 + `synonyms_advised` 通过） |
| V7 | 中高 | ✅ 修 | `clean.csv` 的 `value` 取原文数值、`unit` 取**换算目标**单位 → `(2.5, mM)` 假读数（真值 2.5 µM，1000 倍）；且全包无列语义文档 | 列语义重定：`(value, unit)` = 原表口径（同一读数），`(value_std, unit_std)` = 标准口径，新增 `unit_equiv_std` 做交叉核对（只在两口径不同时出现）；新增硬核验 `value_unit_consistent`；`result.json` 增 `columns` 列语义字典，`report.md` 增「列语义」节与口径对照，`SKILL.md`/`README.md` 同步。另按加分项 P2 把 `notes` 列纳入交付表 | **V7**（R005 = value 2.5 / unit 微摩尔 / value_std 0.0025 / unit_std mM / unit_equiv_std mM）、**V7b**（`result.columns` 覆盖 6 个口径列 + report.md 有口径说明） |

## 第二轮复验整改（V8–V11）

复验结论：V1–V7 全部翻篇，新增 4 条不通过；其中 V9 附带**验收员自我更正**（第一轮 P1 原话是"unresolved 非空时**至少降为 partial**"，作者当时按更强的"判失败"执行，现按 P1 本意改回）。

| # | 严重度 | 处理 | 根因 | 改法 | 回归断言 |
|---|---|---|---|---|---|
| V8 | 高·否决级 | ✅ 修 | `no_imputation` 拿 `rows.json` 里**修复前**的 `value_parsed` 当基准。`20\x00.1` 在 prep 里解析不了 → `kind=text`；声明 R11 修掉控制字符后产出 20.1，被这条核验判成"来源是 text 却出现了值"= 插补 → `blocked`。**同一份输入只把 NUL 换列就结论相反**：NUL 在 value 列 `rc=2 blocked`，在 notes 列 `rc=0 ok`。修好一个故障反而使整单不可交付 —— 而"控制字符插在数字中间"正是最典型的存储故障 | 基准改为**修复后的 effective 解析**（`eff_parse`：已声明的可回退修复 + 字段覆盖之后的那一份单元格，与真正喂给下游的值同源）。判定抽成纯函数 `imputation_violations(out_rows, eff_parse)`，让"这条核验没变空转"可以被直接反证 | **V8**（NUL 在 value 列：`rc=0`、`status=ok`、无硬伤、`value=20.1`、`storage_repairs=1`、`value_raw` 仍留 `\x00` 原文）、**V8b**（同一输入只换 NUL 到 notes 列：两列结论一致都是 ok —— 就是验收员那组 A/B）、**V8c 反证**（喂真插补：源仍 missing / 哨兵 / 原标量被改写 → 三者**都被抓**；而"声明修复带来的 text→scalar"放行） |
| V9 | 高·否决级 | ✅ 修 | `output_contract_mirrored` 把"包认不出的契约字段名"升级成硬伤：`charts`/`quality_checks`/`code`/`figures`/`runs`/`notes` 全部让整单 `blocked`。可题面就写着要保留"图表/代码和质量检查"，`notes` 还是本包 `field-map.json` 自己的字段名；那次 `charts` 键**存在、值 null**、`all(f in result)` 为真、9 个产物照样全写盘 —— 它照题面做了（字段进根层、不编造值），却因为"值只能是 null"把自己判死 | 一条硬核验拆成两条：`output_contract_mirrored`（**硬**，只查合同点名的字段是否进了根层）+ `output_contract_values_resolved`（**软**，查值是否取到）。`blocked` 只留给"字段根本没进根层"；取不到值 → `partial`，并写进 `uncertainties` 说明"没编造" | **V9**（`charts`/`quality_checks`/`notes` 进根层：`rc=0`、`status=partial`、无硬伤、`output_contract_mirrored=pass`、`output_contract_values_resolved=fail`、clean.csv 照写）、**V9b**（硬分支的真实触发场景：`output_contract` 声明了却解析不出任何字段名 → `rc=2` / `blocked` / `failed_hard=['output_contract_mirrored']`。如实说明：正常契约下镜像**总会写键**（哪怕值是 `null`），所以"字段没进根层"这条硬伤只在"契约给了、却一个字段名都读不出"时才触发 —— 不是空转，而是**唯一**该判死的场景）、**V9c 反证**（硬核验目录自检不是空转：故障样例实发硬核验数 == `HARD` 目录数 22，无未登记项） |
| V10 | 中 | ✅ 修 | 同一 finding 被声明两次（一次按 `finding_id`、一次按 `kind/line`）→ `storage_repairs=2`、`change_log` 两条一样、`repairs_applied` 记 2 条，而 `no_silent_repair` 自报 `applied=1`（集合口径）。数据没错（第二次是 no-op），是**记账不一致** | `_match_repairs` 对同一 finding 只认第一次声明，重复的记进 `repairs.declaration_problems`（`duplicate_declaration`）；行上的 `storage_repairs` 再按 `finding_id` 去重兜一道，与 applied 同为"去重后条数"；新增硬核验 `repair_ledger_consistent`（行上 `storage_repairs` 合计 == 真正生效的单元格修复数，且无重复记账） | **V10**（同一故障声明两次：`R11` 变更 1 条、`storage_repairs=1`、`repairs.applied=1`、`declaration_problems` 里有 `duplicate_declaration`、`repair_ledger_consistent=pass`、`status=ok`） |
| V11 | 中 | ✅ 修 | 解析器与取证都**按物理行**切 CSV，于是合法 RFC4180 跨行引号字段 `"line one\nline two"` 被切出续行：判 `csv_quote_unbalanced` + `truncated_row`，并多造一条幽灵记录 `R002(material='line two', value=null)` 进 clean.csv（2 条逻辑记录 → 输出 3 行） | `clean_kit` 新增 `scan_csv_records()`（按 RFC4180 把物理行拼成**逻辑记录**，`""` 转义天然支持）与 `split_csv_cells()`；`parse_csv_lines`/`parse_csv` 都改走它；`clean_forensics` **共用同一套记录切分**（取证与解析用两套规则正是幽灵行的来源）——引号只在"记录到 EOF 仍未闭合"时判 `csv_quote_unbalanced`（并写明从第几行延续到第几行、共几个物理行），字段数按记录核；行索引按记录覆盖的**每一行**建，跨行字段里的故障也能定位到行 | **V11**（跨行引号字段：2 条记录解析成 2 行、不再报引号/截断、`notes` 保留换行、无幽灵行、`rows_accounted=pass`）、**V11b**（含跨行字段的交付表仍是合法 CSV：磁盘字节无 CR、`delivered_eol_lf=pass`） |

**行为变化（如实说明）**：按 RFC4180 记录切分后，故障样例里"引号未闭合的尾部"不再被冒充成独立行 —— 它本来就是同一条记录的续行。因此该样例 `rows_in 16 → 14`（物理行 17：表头 1 + 数据 16；其中第 15–17 行属同一条未闭合记录），输出 `14 → 13`（合并 1 行），覆盖率 `0.733 → 0.692`；故障条数 `15 → 14`（原来那条"续行也算截断行"的重报消失），类别仍 12 类。**不是静默丢行**：`csv_quote_unbalanced`（high）明写"从第 15 行延续到第 17 行仍未闭合，共 3 个物理行"，`truncated_row` 明写缺哪几列、**不填补**。

## 顺带处理的加分项（不阻塞提交）
| # | 处理 | 说明 |
|---|---|---|
| P1 | ✅ 采纳（第二轮按本意更正） | 契约字段取不到具体值时仍出现在根层（记为 `null` 并列入 `output_contract.unresolved`）。首轮把它判成硬伤 → 被 V9 打回；现按 P1 原话"**至少降为 partial**"执行：`output_contract_mirrored`（硬，只查字段进没进根层）+ `output_contract_values_resolved`（软，查值取没取到） |
| P2 | ✅ 采纳 | `notes` 纳入 `OUT_COLS`（它本来就是取证线索：`mojibake unit` / `sentinel -999` / `unbalanced quote`） |
| P3 | ✅ 采纳 | 文档补一句：三件材料读不到时 `workorder_executed` 也会一并失败（行为比原文更严，已如实写明） |
| P4 | ✅ 采纳 | 根层 `value_coverage` 不再留 `None` 占位：不声明契约就不产出该键（镜像只在契约要求时发生），数值仍在 `result.result.value_coverage` |
| P5 | ✅ 采纳 | `README.md` 的故障清单标注 `empty_file` 属"输入为空 → rc=2 `no_rows`"路径，不会出现在 `faults.json` |
| P6 | ✅ 采纳 | `SUBMISSION.md` 文中不再把 `.csv` 列为包内文件类型（本包用 base64 承载原始字节） |

## 复跑方式（Windows / 与验收环境一致）

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"; $env:PYTHONIOENCODING="utf-8"
cd <本包>
& python tests\selftest.py --json tests\selftest-report.json
```

- 只看 V 组：断言名以 `V1`/`V1b`/`V1c`/`V2`/`V2b`/`V2c`/`V2d`/`V3`/`V3b`/`V4`/`V5`/`V6`/`V6b`/`V7`/`V7b`/`V8`/`V8b`/`V8c`/`V9`/`V9b`/`V9c`/`V10`/`V11`/`V11b` 开头（V 组共 24 条）。
- V1 的四组字节形态（验收员的 tR1–tR4）现已全部 `rc=0`：`tests/selftest.py` 的 V1 系列覆盖其中两组（GBK 乱码在单位列、单位为空/正常），其余两组由 G 组与 E 组覆盖同类路径。
- **反证 1**：把 `clean_assemble.py` 里交付表的 `lineterminator="\n"` 改回 `"\r\n"`，`delivered_eol_lf` 立刻判失败、`status=blocked` —— 说明这条核验不是空转（本机已实测：`failed_hard=['delivered_eol_lf']`）。
- **反证 2（V8）**：`imputation_violations()` 是纯函数，`V8c` 直接喂"源仍 missing / 命中哨兵 / 原标量被改写"三种真插补，三者都被抓；把基准换回修复前快照会让"声明修复"重新变成硬伤（这正是 V8 的原始故障形态）。
- **反证 3（V9）**：`V9c` 用故障样例（字典 + 工单 + 契约全在）核对"实发硬核验数 == `HARD` 目录数 22"；自检若被挪到条件核验发出之前，这条立刻失败（本包已修过这个顺序失误）。
