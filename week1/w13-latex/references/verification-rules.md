# 核验口径：16 项检查与降级路径

`answer_contract.py` 在第 5b 环执行这些检查，逐条写入 `verification.json`：

```json
{"schema": "texkit-verify/1.0", "case_id": "...", "compile_status": "ok", "case_status": "complete",
 "checks": [{"name": "...", "ok": true, "hard": true, "detail": "..."}],
 "hard_failed": [], "soft_failed": [], "missing_information": []}
```

## 一、16 项检查

| # | check | 判据 | 硬项 |
|---|---|---|---|
| 1 | `case_readable` | `case.json` 存在、可解析、非空 | ✔ |
| 2 | `sampling_recorded` | `sampling.json` 的 schema 是 `tex-sampling/1.0`、`unrecorded` 为空、`use_counts` 有值（**每一类都写了"用了没 + 理由"**） | ✔ |
| 3 | `skeleton_from_material` | `skeleton.json` 状态 `ok`、有 TODO、骨架里**没有材料之外的新数字** | |
| 4 | `revised_delivered` | 交付稿存在且形态正确（含 `\documentclass`/`\begin{document}`），不是文件名 | ✔ |
| 5 | `compile_reproducible` | 有引擎时编译真的跑过并有轮次记录；无引擎时如实 `not_attempted` | ✔ |
| 6 | `errors_diagnosed` | 静态核验里每条问题都在 `diagnosis.json` 有对应条目 | ✔ |
| 7 | `errors_addressed` | 每条高危问题都有处理状态（`fixed`/`accepted`/`needs_confirm`/`ignored`/`resolved`/`declared`） | ✔ |
| 8 | `changes_traceable` | 每条改动能在交付稿里找到 `after` 片段 | |
| 9 | `changes_cover_fixes` | 判为 `fixed` 的问题都有对应改动条目 | |
| 10 | `source_map_verbatim` | 来源映射里的引文能在材料里逐字找到（`ANCHOR_KINDS` 类的条目不要求引文） | ✔ |
| 11 | `numbers_in_material` | 交付物里的数字都能在材料或编译日志里找到 | |
| 12 | `checklist_complete` | 模板必填项逐条出现在 `checklist.items`（含 `missing[]`） | |
| 13 | `check_clean` | `check.json` 没有未解释的问题（unresolved 必须写明理由） | |
| 14 | `contract_coverage` | 合同字段全覆盖（按别名归一后仍缺字段即失败） | ✔ |
| 15 | `required_fields_present` | `output_contract` 里 `required: true` 的字段都在 `result.json` 里 | ✔ |
| 16 | `missing_declared` | 未覆盖的字段都写进 `missing_information` 并在 `uncertainty` 里说明 | |

硬项（1/2/4/5/6/7/10/14/15）全过 → `case_status = complete`；有软项缺口 → `incomplete`；
材料不可用或问答题没作答 → `blocked`；交付物一件都没有 → `failed`。

## 二、四种状态

| 状态 | 触发 |
|---|---|
| `complete` | 硬项全过 |
| `incomplete` | 硬项全过但软项有缺口 |
| `blocked` | `case_readable` 失败（材料不可用），或问答题没有答案 |
| `failed` | 第 5a 环未产出任何交付物 |

`compile_status` 与 `case_status` 是两个独立状态：编译失败但材料齐全、诊断与改动都交齐时，
`case_status` 仍可以是 `complete`（如实报告编译失败），不要用一个状态掩盖另一个。

## 三、退出码

| 码 | 含义 |
|---|---|
| 0 | 正常（`case_status` 可为 `complete`/`incomplete`） |
| 2 | 材料不可用、交付稿缺失或缺采样（`blocked`/`failed`） |

## 四、降级路径（均退出码 2 或显式标注）

1. **无 case**：`--case` 指向的文件不存在/为空 → `hard_failed=["case_readable"]`，不产出合同字段。
2. **无材料**：`tex_prep.py` 报 `no_tex` → 不写 `revised`，`case_status=blocked`。
3. **无采样**：`make_skeleton.py` 报 `no_sampling`；`answer_contract.py` 的 `sampling_recorded` 变红 →
   先补跑第 1–2 环，不要手写骨架。
4. **无主文件**：`reason=no_main_file` → 检查材料里是否有 `\documentclass`。
5. **无引擎**：`compile.status="not_attempted"`，第 5 项豁免轮次要求，但不得出现 PDF。
6. **交付稿缺失**：第 5a 环找不到 `revised.tex` → 退出码 2，不落半成品 `result.json`。
7. **产物目录不存在**：`out_dir_missing` → 退出码 2。

## 五、口径纪律

- 检查只报**事实**：`changes_traceable` 报"第 7 条改动的 after 片段在交付稿里找不到"，
  不报"作者可能写错了"。
- 允许 `ok=true` 带 `detail`（例如"覆盖 7/7，其中 2 条为结构类字段，来源为材料"）。
- **任何一项都不许静默通过**：判不了就写 `missing_information`，并在 `uncertainty` 里说明原因。
- 采样也一样：某一类材料里确实没有时，写"材料里没有这类来源"进 `unrecorded` 或该类理由位，
  这也算登记过；**留空才是不合格**。
