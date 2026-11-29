# 端到端调用流程

一次完整使用分三步，前后两步都是确定性脚本。以评测环境为例（输入 `/input/case.json`，工作区 `/app/work`，产物 `/app/output`）：

## 0. 前置检查

```bash
python --version                     # ≥ 3.9，脚本只用标准库
python -c "import fitz; print(fitz.__doc__)"   # 仅当材料含 PDF 时需要 PyMuPDF
ls /input                            # case.json / task.md / 材料文件
```

`task.md` 优先于 `case.json`：两者冲突时以题面为准。

## 1. 抽取事实账（不调用模型）

```bash
python scripts/method_prep.py --case /input/case.json --out /app/work
```

产出（都在 `/app/work`）：

| 文件 | 用途 |
|---|---|
| `prep.json` | 状态、材料清单、统计（段落数、候选参数数、冲突数） |
| `facts.md` | 每条事实一行：编号、来源文件、行号、原文 |
| `steps_candidates.md` | 从代码与日志里机器识别的步骤候选 |
| `param_candidates.tsv` | 配置/日志里出现的参数候选（含来源行号） |
| `conflicts.json` | 同名参数取值不一致的记录 |

读 `prep.json` 的 `status`：不是 `ok` 系列就先看第 4 节的退出码表，**不要**对同一份材料反复重试。

## 2. Agent 写作（六份交付物写回 `/app/work`）

按 `SKILL.md` 的写作协议，把 `facts.md` 与各候选清单组织成：

- `methods.md` —— 六个固定小节
- `params.tsv` —— 表头 `name value unit source`，`source` 写「文件:行号」
- `elements.json` —— 六类要素的 `found/count/section/evidence`
- `gaps.json` —— 缺口与冲突，`severity` 分 high/medium/low
- `repro.json` —— 版本、环境、种子、命令、检查点、数据文件
- `source_map.json` —— 每段一条，引文逐字取自材料

模板见 `templates/`：`chapter-skeleton.md`、`param-table.md`、`gap-list.md`、`repro-checklist.md`。

## 3. 核验与导出（不调用模型）

```bash
python scripts/method_assemble.py --case /input/case.json --work /app/work --out /app/output
```

也可以显式指定六份交付物的路径（`--methods/--params/--elements/--gaps/--repro/--source-map`），把它们放在别处时用这组开关。

`/app/output` 得到：`methods.md`、`params.tsv`、`elements.json`、`gaps.json`、`repro.json`、`source_map.json`（回写）、`consistency.json`、`check.json`、`review.md`、`diff.md`、`result.json`。

**先看 `check.json` 的 `status`：**

- `ok` —— 无 high、无 medium，可以交；
- `partial` —— 有 high，正文仍在但有问题，看 `review.md` 决定补材料还是改写法；
- `failed` —— 正文为空或没写出来（退出码 2）。

## 4. 退出码

| 退出码 | 含义 | 处置 |
|---|---|---|
| 0 | 正常（`check.json` 的 status 可能是 ok / partial） | 按 status 决定下一步 |
| 1 | 参数或环境问题（路径错、缺依赖） | 修命令，可重试 |
| 2 | 材料没得写（`prep.json.reason` 给出具体原因） | **补齐材料再跑，别重试** |

## 5. 回头看

- `review.md` 是给人读的：缺口、冲突、待确认项都在里面，可直接贴给作者。
- `diff.md` 记录本轮相对上一轮的改动，便于复评。
- 想复核自检：`python tests/selftest.py`，它会现场重跑一遍并写 `tests/selftest-report.json`。
