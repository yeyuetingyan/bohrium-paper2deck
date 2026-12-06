# 基线对照口径：什么时候能说"改得更好"

生态与增益那几栏考的不是"跑通了"，而是**有没有可复核的对照**。这份文档先把口径登记下来，
再跑对照；事后按登记的口径算，不允许为了让结果好看而改判据。

## 一、三硬约束

| 约束 | 要求 | 违反的后果 |
|---|---|---|
| 同工程 | 两臂从**同一份** LaTeX 工程出发（`examples/make_sample_project.py --out <dir>` 生成） | 不是对照，是两次不同任务 |
| 同引擎 | 同一引擎与轮次上限（本机 MiKTeX，默认 `pdflatex --max-passes` 同值） | 编译结论不可比 |
| 同判据 | 两臂都跑 `tex_assemble.py` + `answer_contract.py`，取同一批指标 | 拿不可比的数字下结论 |

## 二、两臂

| 臂 | 交付内容 |
|---|---|
| A 本 Skill | `examples/example_revised.tex` + 完整诊断 / 改动清单 / 来源映射 / 复现计划 |
| B 朴素基线 | 直接把**原始工程主文件**当修订稿，诊断与改动为空（"没改"的做法） |

B 不是"随便凑的对手"：它就是**不做核验、只把原稿交上去**时会发生的事。

## 三、指标（取自产物，不取自述）

| 指标 | 来源 | 方向 |
|---|---|---|
| `errors_diagnosed` | `diagnosis.items` 条数 | 越高越好 |
| `changes_traceable` | `changes.jsonl` 逐条改动数 | 越高越好 |
| `source_map_items` | `source_map.items` 条数 | 越高越好 |
| `checklist_present` | `checklist.items` 中 `present=true` 的条数 | 越高越好 |
| `passes` | `compile.json.passes` 轮次数 | 越高越好（说明经历了 bibtex 多轮闭环） |
| `issues_high` | `check.json.metrics.issues_high` | 越低越好 |
| 编译结论 | `compile.json.status` | `ok` 优于 `failed` |

## 四、判定

- **增益成立**：A 编译 `ok` 而 B `failed`；或两臂都 `ok` 且至少 2 项主指标严格更高；
- **打平**：编译结论相同且主指标没有严格更高的项；
- **判负**：任一"越低越好"的指标变差。

判负也要写进报告——只报赢的对照不算对照。

## 五、复算

```bash
python bench/run_matrix.py --json bench/result.json            # 需要本机 LaTeX
python scripts/compare_baseline.py bench/runs/A bench/runs/B --truth examples/example_case.json
```

`compare_baseline.py` 没有 `--truth` 时**拒绝**自证增益（退出码 1，理由写明"未提供 --truth"）。

## 六、记录

- 每轮结果写 `bench/results.md`：案例、两臂指标、判定、以及这一轮改了什么；
- 单轮产物留在 `bench/runs/{A,B}/`（只保留文本产物；含 `_build/` 的编译中间物不进仓库）。
