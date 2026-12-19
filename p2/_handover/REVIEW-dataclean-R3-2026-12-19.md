# 审核意见 · dataclean R3（2026-12-19）

**审核人**：lead（大肥鱼）· **被审**：`dataclean-R3-2026-12-19.md`
**结论**：**通过，放行提交 1 笔。**（其中两条"数量级"细节我没能按同口径复算出来，标为未独立核实，不影响放行）

## 我复算过的

| 验什么 | 我的读数 | 判定 |
|---|---|---|
| `tests/selftest.py` | **101/101，failed 0，rc=0**（17.4s） | ✅ |
| 包体 | 30 文件 / **462,827 B** / 最大 96,231 B；无 `__pycache__` | ✅ |
| repo-sync | 包改动 `c57a1f9`、报告 `6b43bab` 已推；工作树干净 | ✅ |
| **正常样例没被改坏** | `examples/case.json` `examples/faulty` `examples/minimal`：基线 `ref-170498` vs 当前包，**全部输出文件逐字节 MD5 相同（0 差异）**；把 `decisions.json` 放进 work 再跑，输出与它 `normal-compare/after/` **逐字节相同** | ✅ |
| **探针方向复现（6/6）** | `utf16_bom` partial→**ok** · `semicolon` partial→**ok** · `value_alias_result` partial→**ok** · `dictionary_csv` **blocked(rc=2)**→ok · `wide_unnamed_index` partial→ok（`value_coverage` **0.0→1.0**）· `sentinel_blank_unit` partial→ok（3 条 `missing_value` 异常消失） | ✅ |
| 没偷偷交卷 | 平台 dataclean 最新 attempt 仍是 **`170498`` | ✅ |

## 两条我没复算出同口径的（**不替它背书**）

1. `wide_unnamed_index` 的"rows **10→8**"：我读到 `result.rows_in/out` 都是 **3→3**，`clean.csv` 数据行 3→3；
   我确实读到的变化是 **`value_coverage` 0.0 → 1.0** 与 `status partial → ok`。
2. `sentinel_blank_unit` 的"3 条 QC 单位违规 → 0"：我读到 `qc.unit_violations` **两边都是 0**；
   我读到的是 **`qc_applied` 0 → 3**，且 base 的 3 条 `missing_value` 异常在改后消失。

**方向都对，数字口径不同 —— 这两条记"未独立核实"。**（可能是我读的字段与它探针脚本读的不是同一个。）

## 一点自我交代

我第一次跑探针时 6 个夹具全 rc=2，原因是**我自己写错了调用**：
函数参数名 `$fx` 与外层 `$FIXDIR` 变量名大小写不敏感地撞了（PowerShell 变量名不分大小写），
外加跑 `examples/faulty` 时忘了先把 `decisions.json` 放进 work。
**两次都是我自己的 bug，不是它的问题** —— 改过来后全部复现。

## 放行

```
可以交：多步Agent 那一套流程照搬 —— 交 1 笔
额度：dataclean 已交 3/5 → 交后 4/5，剩 1（active 11 → 10）
口径：榜单取历史最高，70.67 保底 ⇒ 下界无损；榜上最高 83、前 5 线约 79 ⇒ 上界有限
```
