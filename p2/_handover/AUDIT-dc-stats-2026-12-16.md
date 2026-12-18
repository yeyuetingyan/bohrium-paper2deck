# 审计报告 · `p2/dataclean` 与 `p2/stats`

**日期**：2026-12-17（基于 2026-12-16 交接快照）　**方式**：只读审计
**对象**：`bohrium\p2\dataclean`、`bohrium\p2\stats`（各 22 文件，mtime 均为 2026-12-13 18:0x，第三轮盲审后未再改动）
**边界**：未改包、未连网、未调平台、未读 token/凭据；写入仅本报告与 `bohrium\tmp\audit-dc-stats-2026-12-16\`。

## 结论速览

| 包 | 12-13 三轮盲审 | 本次自检（副本内真跑） | 包体（22 文件） | 新发现 | 结论 |
|---|---|---|---|---|---|
| dataclean | 通过（V1–V11 全部翻篇） | rc=0，70/70，0 fail | 322,345 B；最大 84,095 B | 无 P0/P1；P2×3、P3×5 | **可交**（P2 建议顺手修） |
| stats | 通过（V1–V10 + NB1–5 翻篇） | rc=0，103/103，0 fail | 382,013 B；最大 75,117 B | P1×1、P2×3、P3×4 | **先修再交**（只改文档/断言，不动算法） |

两包的功能代码与上一轮审计后完全一致（sha256 核对），上一轮修复仍在；本次未发现新的功能性阻断缺陷。stats 唯一的 P1 是 `SKILL.md` 里一个会被包自身门禁判死的错误 P 值示例（改一行字）。

## 一、上一轮遗留项抽查（当前源码）

### dataclean（依据 `bohrium\status\verify-dc-2026-12-13.md` 第三轮：通过）

| 项 | 现状 | 源码 / 证据 |
|---|---|---|
| V1 GBK 落单位列崩溃 | 已修 | `scripts\clean_prep.py:366-376` 仅在 finding 带修复协议时写"疑似应为"，否则"不自动还原"；自检 V1/V1b/V1c pass |
| V2 CRLF / 假修复 | 已修 | `scripts\clean_assemble.py:1130-1138` 核磁盘字节 `delivered_eol_lf` / `delivered_no_bom`；V2–V2d pass |
| V3 unit_overrides 越权 | 已修 | `scripts\clean_assemble.py:933` `unit_override_valid`；V3/V3b pass |
| V4 control_char 不可达 | 已修 | `scripts\clean_forensics.py:152` `add()` 由协议推出 repairable；V4 pass |
| V5 change_log 缺行号 | 已修 | `scripts\clean_assemble.py:949` `changes_have_line`；V5 pass |
| V6 R06 零实现 | 已修 | `scripts\clean_prep.py:425,450`、`scripts\clean_assemble.py:849,1210`；V6/V6b pass |
| V7 value/unit 混口径 | 已修 | `scripts\clean_assemble.py:1000` `value_unit_consistent`；V7/V7b pass |
| V8 插补基准与修复互斥 | 已修 | `scripts\clean_assemble.py:158` 纯函数 `imputation_violations()`，`:567/:619` effective 基准；V8/V8b/V8c pass |
| V9 未知契约字段被判死 | 已修 | `scripts\clean_assemble.py:1258/1261` 拆成硬 `output_contract_mirrored` + 软 `output_contract_values_resolved`；V9/V9b/V9c pass |
| V10 重复记账 | 已修 | `scripts\clean_assemble.py:208,220` `duplicate_declaration`；`:1017` `repair_ledger_consistent`；V10 pass |
| V11 跨行引号幽灵行 | 已修 | `scripts\clean_kit.py:293` `scan_csv_records()`；V11/V11b pass |
| 低优先① 空行跳过未文档化 | **未修** | 代码 `scripts\clean_kit.py:304-305` 跳过空行；SKILL/README/rules 仍 0 处"空行"说明 |
| 低优先② 契约字段名空白不 strip | **未修** | `scripts\clean_spec.py:652-665` 原样 `str(k)` |
| 低优先③ `output_contract=None` 仍算已声明→blocked | **未修** | `scripts\clean_spec.py:643-651` `present=True` 且 fields 空；`clean_assemble.py:1258` 判死 |
| 低优先④ V7b detail 误导 | **未修（仅展示）** | `tests\selftest.py:498-503` 仍 `sorted(columns)[:6]`（实跑 detail 为 `['condition',…,'method']`） |
| V12 非法 `decisions.json` 静默当 `{}` | **未修** | `scripts\clean_kit.py:191-196` 吞异常；`scripts\clean_assemble.py:520` |

### stats（依据 `bohrium\status\verify-stats-2026-12-13.md` 5.5/5.6）

| 项 | 现状 | 源码 / 证据 |
|---|---|---|
| V1 门禁只查键名 | 已修 | `scripts\stats_assemble.py:369-406` 读 `ok` 值与 `normality_hint`；V1/V1b/V1c pass |
| V2 不复算 P / 示例错 | 已修 | `scripts\stats_assemble.py:280` `p_value_recomputes`；`examples\analysis.example.json:11` 为 `1.5978e-06`；V2/V2b/V2c pass |
| V3 p_note 未落地 | 已修 | `scripts\stats_assemble.py:310-336`；V3/V3b pass |
| V4 合同覆盖根键 | 已修 | `scripts\contract.py:510` `contract_root_keys_protected`；V4–V4d pass |
| V5 task.md 未读 | 已修 | `scripts\datasource.py:459` `read_task_md()`；V5–V5c pass |
| V6 仅 welch_t 复算 | 已修 | `scripts\statkit.py:144` 7 种 `SUPPORTED_INFERENCE`，`:197` `recompute_statistic()`；V6–V6c pass |
| V7/V8 表头误读 / 同义误杀 | 已修 | `scripts\tabular.py`、`scripts\contract.py`；V7–V7e、V8–V8d pass |
| V9 单例组崩溃 | 已修 | `scripts\stats_assemble.py:78-89` `fmt()`、`:258-272` `single_member_group_handled`、`:99-117` `internal_error` 兜底；V9–V9e pass |
| V10 卡方 P 用错分布 | 已修 | `scripts\statsmath.py:180` `chi2_upper_p=Q(df/2,χ²/2)`；`stats_assemble.py:207,336` `chi2_upper_tail_exact`；V10–V10d pass |
| NB1–NB5 非阻塞 | 已修 | `stats_assemble.py:448` `CI_INAPPLICABLE_NOTE`、`:369` `normality_hint`；NB1–NB5 pass |
| 5.5-1 V9f 弱断言 | **未修** | `tests\selftest.py:1116-1130` 夹具 `statistic="not-a-number-format"` → 实跑 detail `{'rc': 2, 'status': 'blocked', 'reason': None, 'error': None}`，未进 `stats_assemble.py:99` 的 `except Exception` |
| 5.5-2 相关检验按组内 n≥2 判 | **未修（边角）** | `stats_assemble.py:262-263` `needs_two_samples` 含 `pearson_r`/`spearman_rho` |
| 5.5-3 卡方期望频数<5 只提示 | 保留（已书面声明为边界） | 仅 `p_note`/`aux.min_expected`；SKILL/SUBMISSION 已写明 |

## 二、发现清单（P0/P1/P2 + 低优先）

### dataclean：P0 无，P1 无

- **P2-1 包内文档含本机绝对路径**：`V-FIXES.md:48` 写 `& D:\Python\python.exe tests\selftest.py --json tests\selftest-report.json`。
  - 评分者为什么在意：平台容器/Linux 评审查不到 `D:\Python\python.exe`，照抄失败；也暴露本机环境。
  - 最小修法：改为 `python tests\selftest.py --json tests\selftest-report.json`（与 `SKILL.md:196`、README 一致）。
- **P2-2 随包自检报告带旧工作区绝对路径**：`tests\selftest-report.json:121` 的 E1 detail 为 `path=D:\波尔工作区\bohrium\p2\dataclean\examples\faulty\dictionary.md`（旧工作区已不存在）。本次实跑报告与随包报告 70 个名称/状态全同，仅该路径不同。
  - 评分者为什么在意：评审看到无法解析的旧本机路径，会认为报告不是最终包在本机生成的（"证据是搬来的"）。
  - 最小修法：打包前在当前工作区重跑 `python tests\selftest.py --json tests\selftest-report.json`；更彻底可让 E1 detail 只记相对路径/文件名再重生成。
- **P2-3 规则编号过期**：`SUBMISSION.md:55` 写「规则库 **R01–R16**（二期新增 R11–R16）」，实际 `references\rules.md:1,19` 与 `SKILL.md:189` 均为 **R01–R19**（R11–R19）。
  - 评分者为什么在意：提交材料与规则库/SKILL 自相矛盾，属"文档-实现不一致"。
  - 最小修法：改为 `R01–R19`（二期新增 `R11–R19`）。
- **P3（不拦提交，建议顺手）**：①空行跳过行为写进 SKILL/README（`clean_kit.py:304-305`）；②契约字段名 `.strip()`、全空白即忽略（`clean_spec.py:652-665`）；③`output_contract: null` 视为未声明（`clean_spec.py:643-651`）；④V7b detail 列出 9 个口径列或只写个数（`tests\selftest.py:503`）；⑤非法 `decisions.json` 记入 `declaration_problems` 而非静默 `{}`（`clean_kit.py:191-196`、`clean_assemble.py:520`）。

### stats：P0 无

- **P1-1 SKILL 示例仍是旧的错误 P 值，且会被包自身门禁判死**：`SKILL.md:79` 的 `analysis.json` 示例写 `"p_value": 0.0000022`；而正确示例 `examples\analysis.example.json:11` 为 `1.5978e-06`，同文件 `:12` 的 `_p_value_note` 明说 `2.2e-06` 是错的（相对偏差 0.377，会被 `p_value_recomputes` 判硬伤）。
  - 实测：把示例 analysis 的 `p_value` 换成 SKILL 里的 `2.2e-06` 跑 `stats_assemble.py` → **rc=2、status=blocked、failed_hard=['p_value_recomputes']，相对偏差 0.37689 > 容差 0.10**（`tmp\...\out\claims-probe.txt`）。
  - 评分者为什么在意：SKILL.md 是平台 Agent 照做的说明书；照抄示例就可能被自己的硬门禁挡住，消耗 64 次请求/900 秒预算，命中"可靠体验/一致性"扣分。
  - 最小修法：`SKILL.md:79` 改为 `"p_value": 1.5978e-06`。
- **P2-1 断言数过期**：`SUBMISSION.md:42` 写「`tests/selftest.py` | **87 项断言**真跑全流程」；同文件 `:78`、`SKILL.md:215`、`README.md:95` 与随包报告均为 **103**。
  - 评分者为什么在意：同一份提交材料内自检数字对不上，直接击中"自述不可信"。
  - 最小修法：`:42` 的 87 改成 103。
- **P2-2 回归断言数过期**：`REVISIONS.md:7` 写「回归断言共 **43 条**（V1–V10 系列 + NB1–NB5）」；从随包报告逐条数：V 系列 37 条 + NB 5 条 = **42 条**。
  - 评分者为什么在意：数字一数就穿，属诚实性/一致性小扣分。
  - 最小修法：改为 42 条（或写明「V 系列 37 + NB 5 = 42」）。
- **P2-3 V9f 是弱断言，文档却称已验证 `internal_error` 兜底**：`tests\selftest.py:1116-1130` 夹具只给 `statistic="not-a-number-format"`，走正常 blocked 路径（随包报告 detail：`{'rc': 2, 'status': 'blocked', 'reason': None, 'error': None}`），从未进入 `scripts\stats_assemble.py:99-117` 的 `except Exception`；而 `REVISIONS.md:272`、`SUBMISSION.md:130` 把它记为"未处理异常留下 `failed`/`internal_error` 失败记录"。上一轮变异已证明：把 `except Exception` 收窄成 `except ZeroDivisionError`，103/103 仍全绿。
  - 评分者为什么在意：兜底代码是真的（上轮独立注入验过），但回归网罩不住它；以后改坏兜底自检不会红，文档还在替它作证。
  - 最小修法：把 V9f 夹具换成会在下游真实抛异常的场景并断言 `reason=="internal_error"`、`status=="failed"`、rc==1；或加单测直接 `raise RuntimeError` 走 `main()`。
- **P3（低优先）**：①`examples\case.json` 是 UTF-8 **带 BOM**（首字节 `EF BB BF`），包内用 `utf-8-sig` 读没问题，但严格 `json.load(..., encoding="utf-8")` 会失败，建议无 BOM 重存；②`SKILL.md:194,227` 写"仅标准库 + numpy"，实际计算全为标准库，numpy 只在 `datasource.py:758-762` 可选记录版本，建议改为"纯标准库（可选记录 numpy 版本）"；③`SUBMISSION.md:139-141` 两个 bullet 粘连成一段；④相关检验边角（见上表 5.5-2）。

## 三、跑过什么 vs 读了什么

**读了**：`status\HANDOVER-P2-2026-12-16.md`；`status\verify-dc-2026-12-13.md` 三轮结论与低优先观察（:397-412、:601-785）；`status\verify-stats-2026-12-13.md` 复验结论/残留（:395-539）；两包 `SUBMISSION.md`、`SKILL.md`、`README.md`、`V-FIXES.md`/`REVISIONS.md`；`tests\selftest.py` 写入/网络相关与 V 组代码；相关 `scripts\*.py` 抽查；两份 `tests\selftest-report.json`。

**跑了**（均在 `bohrium\tmp\audit-dc-stats-2026-12-16\`，`D:\Python\python.exe` 3.14.6，`PYTHONDONTWRITEBYTECODE=1`，TMPDIR 重定向到 scratch；无网络、无平台调用）：
1. 源包 44 文件 sha256 记账 → 复制到 `dataclean\`、`stats\`。**先检查 `tests\selftest.py`**：不写源包（工作目录全为 `tempfile.mkdtemp`，`--json` 只写指定路径），无网络 import。`stats\demos\fail_demo.py` 会把报告写回包内 `tests\selftest-report.json`，故未在源包运行。
2. `wk-dataclean` 中 `..\dataclean\tests\selftest.py --json ..\dc-selftest.json` → **rc=0，70/70（failed=0，ok=true），stderr 0 B，10.6 s**（首跑 8.6 s）。与随包报告：70 个名称/状态全同，仅 E1 绝对路径不同。
3. `wk-stats` 中 `..\stats\tests\selftest.py --json ..\stats-selftest.json` → **rc=0，103/103（failed=0，ok=true），stderr 0 B，47.2 s**（首跑 34.3 s）。与随包报告**逐字节相同**（sha256 前缀 `5cf7d7b2e265d802`）。
4. 包体静态检查：dc 22 文件 / 322,345 B / 最大 84,095 B（`clean_assemble.py`）；stats 22 文件 / 382,013 B / 最大 75,117 B（`tests\selftest.py`）；均 ≤50 文件、单文件 ≤500 KB、总 ≤2 MB；全部 UTF-8 可解码；无 NUL、无 `__pycache__`、无符号链接/重解析点；BOM 仅 `stats\examples\case.json`。
5. 样例流程实测：dc matrix → 29 检查 / 22 硬 / status=ok / coverage 0.8889；dc faulty → 14 findings / 12 类、字典 6 指标、工单 9 条（done 3、pending_declaration 1、refused_by_policy 3、refused_unsafe 1、needs_human 1）、30 检查 / 22 硬 / status=ok / rows_in 14→13 / coverage 0.6923（与 `SUBMISSION.md:99-121` 一致）；stats 示例 → 25 检查 / 19 硬 / status=ok，P 值复算 delta_rel=2.88e-6；`fail_demo` 口径匹配 32 条、0 失败（与 `SUBMISSION.md:106` 一致）；SKILL 错误 P 值反例 → rc=2 blocked（见 P1-1）。
6. 完整性：源包 44 文件前后 sha256 **0 差异**；副本 22+22 文件与源 **0 差异**；源包/副本 `__pycache__` 0；源包 mtime 全为 12-13。**未修改任何包文件。**
   （注：首轮自检沿用主机 TMPDIR，在 host temp 留下临时目录；随后把 TMPDIR 重定向到 `tmp-dc`/`tmp-stats` 重跑，本报告采用重跑数据，两轮 rc/计数一致。）

## 四、若重交：这一版强在哪 / 是否值得动用剩余配额

**dataclean（剩 4 次，最好分 70.67）**：当前就是 12-13 三轮盲审通过后、本期首次提交（160409）的那一版，文件未变，**重交同一份大概率还是 70.67**。强项仍在：字节级取证、不插补、不静默修复、R11 可回退、29/30 核验（硬 22）全绿、样例与自检可复现。**不值得为"重交"本身花配额**；真要交，先把 P2-1/2/3 清掉（纯文档与报告重生成），但别指望这点改动抬分——4 次留给有真实功能增量的版本。

**stats（剩 3 次，最好分 70.33）**：功能代码同样未变（7 种检验精确复算、卡方上尾、单例组不崩、合同真镜像、task.md 真读），自检 103/103 且报告可逐字节复现，强项是"数字可复算"这份硬证据。**当前版本不值得直接重交**（同一版会同分）；先修 P1-1 + P2-1/2/3（<30 行，不动算法）才叫"先修再交"。修完若没有别的功能增量，也只建议与其他题攒着一起交或确定要冲时再动这 3 次。

**总建议**：两包本次都未查出需改算法的 P0/P1（stats 的 P1 是文档一行）；最小动作是清掉上述 P2/P3 并重生成 dc 自检报告，保持"只修有证据的缺陷"的纪律、不扩大改动。剩余配额（4+3）优先留给 mda/viz/ppt 等未审或有真实落差的包。
