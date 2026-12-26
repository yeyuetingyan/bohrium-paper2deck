# litwatch RUNBOOK

## 1. 输入 → 输出

| 输入 | 解析 | 产物 |
|---|---|---|
| `/input/task.md`、`case.json` | 任务与 case_id | `work/library.json` |
| `subscription.json`（或 case 内字段） | 窗口/查询/来源/去重/提醒规则 | `work/subscription.json` |
| JSON/JSONL/CSV/TSV 记录 | Crossref/Europe PMC/通用字段别名 | `work/records.json` |
| `prior_snapshot.json` / `snapshot_prev.json` | 上次窗口、已投递提醒键、版本哈希 | `work/snapshot_prev.json` |

| 输出 | 内容 |
|---|---|
| `result.json` | `case_id/status/summary/closed_loop/new_items/newly_indexed/updates/retractions/corrections/alerts/suppressed/delivery_record/snapshot_next/replay/checks/scoring_contract/trace/contract`；`output_contract` 声明的字段全部镜像，未解析项在 `contract.unresolved` |
| `new_items.json` | 窗口内新增清单 |
| `updates.json` | 更新/预印本转正式发表/撤稿/更正/延迟索引 |
| `alerts.json` | 提醒、抑制原因、投递记录 |
| `snapshot_next.json` | 下一窗口快照（含版本哈希与已投递提醒键） |
| `report.md` / `replay.md` / `trace.jsonl` | 人读报告、回放记录、执行轨迹 |
| `replay_verification.json` | 回放校验结果（由 `lw_replay.py` 写） |

## 2. 资源表

| 资源 | 路径 | 用途 | 修改约定 |
|---|---|---|---|
| 单入口 | `scripts/run_all.py` | 零参数默认官方布局；prep→scan→check→assemble→replay 一条命令，自读/自愈/自齐字段，stdout 3 行，失败容错 | 官方日常入口 |
| 命令入口 | `scripts/lw_prep.py` | 盘点与解析 | 不改输入文件 |
| 命令入口 | `scripts/lw_scan.py` | 去重/版本链/增量/提醒 | 产出 `delta.json` |
| 独立检查 | `scripts/lw_check.py` | 14 项硬检查 | 只读产物 |
| 组装 | `scripts/lw_assemble.py` | 输出 8 件交付 | 只用本地产物 |
| 回放 | `scripts/lw_replay.py` | 哈希+确定性重跑 | 临时目录 |
| 公共库 | `scripts/lw_common.py` | 解析/归一化/哈希 | 纯标准库 |
| 评分契约 | `scripts/rubric_contract.py` | 17 个中文评分字段 | 不硬编码结果 |
| 轨迹 | `scripts/trace_log.py` | JSONL `work/trace.jsonl` | 只追加 |
| 基准 | `scripts/gain_compare.py` | 本地对照基准 | 不声称平台分 |
| 测试 | `tests/selftest.py` | 两窗夹具 + 负向注入 + 变异 + 包体 | 独占临时目录 |
| 示例 | `examples/minimal/` | 示例输入/输出（**示例数据，非官方题面**） | 不放进 `/input` |
| 模板 | `templates/` | 订阅模板、去重键规则表、快照样本（**示例/合成数据**） | 可复制修改，不冒充正式案例 |
| 文档 | `SKILL.md`、`EVIDENCE-GAIN.md`、`SUBMISSION.md`、`README.md`、`STATUS.md` | 使用/证据/提交状态 | 与脚本同步 |

## 3. 本地复现

容器内 Skill 安装在 `/skills/weekly-skill` 时，官方入口是一条零参数命令：`python /skills/weekly-skill/scripts/run_all.py`（默认 `/input`、`/app/work`、`/app/output`；内部顺序 prep→scan→check→assemble→replay，stdout 固定 3 行，rc=0 表示已产出含 partial）。也兼容显式 `--input/--work/--out`。若安装点不同先 `ls /skills/weekly-skill/scripts` 确认。包内本地复现：

```bash
python scripts/run_all.py --input examples/minimal/input --work /tmp/lw/work --out /tmp/lw/out
# 排障时分步执行：
python scripts/lw_prep.py --input examples/minimal/input --work /tmp/lw/work
python scripts/lw_scan.py --work /tmp/lw/work
python scripts/lw_check.py --work /tmp/lw/work
python scripts/lw_assemble.py --input examples/minimal/input --work /tmp/lw/work --out /tmp/lw/out
python scripts/lw_replay.py --input examples/minimal/input --work /tmp/lw/work --out /tmp/lw/out
python tests/selftest.py
```

## 4. 检查清单（14 项硬检查）

1. `subscription_config` 订阅字段完整、窗口合法
2. `window_continuous` 窗口连续/首次/带说明的 gap/overlap
3. `records_traceable` 每个版本可追到来源文件哈希与源记录
4. `metadata_accuracy` 字段归一化正确，缺失只标记不补造
5. `dedupe_merge` 身份键唯一、重复合并、related_doi 合并
6. `delta_window_valid` 新增均在窗口内，延迟/窗外不混入新增
7. `version_chain` 版本哈希唯一、有序、来源完整
8. `alerts_suppression` 提醒类型/上限/抑制/幂等/投递
9. `snapshot_contract` 下一快照结构与已投递键
10. `replay_record_complete` 命令、输入哈希、查询/窗口/去重/提醒规则
11. `missing_conflict_flagged` 缺失/冲突/失败/恢复记录齐全
12. `closed_loop_complete` 六步闭环标签逐字齐全
13. `scoring_contract_fields` 17 个中文评分字段齐全、值可复算、定位存在
14. `trace_chain_complete` 每步有产物与定位；恢复记录完整

## 5. 资源与限制

- 纯 Python 标准库；≤50 文件、单文件 ≤500KB、总 ≤2MB、纯 UTF-8 文本、无二进制/符号链接/`__pycache__`。
- `/input` 只读；产物只写 `/app/work`、`/app/output`。
- 不联网；不接口实时数据库；不声称全域新颖性、实时覆盖或引用次数。
- 缺数据保留为缺口（`missing_metadata/missing_date/failures/conflicts`），不补造。
- 运行 `tests/selftest.py` 后包目录不得出现 `__pycache__`（用 `python -B` / `PYTHONDONTWRITEBYTECODE=1`）。
