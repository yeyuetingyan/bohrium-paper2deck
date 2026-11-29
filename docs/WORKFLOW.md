# 端到端调用步骤

一次完整运行 = 一条命令链。下面用 shell 变量写，避免路径写死。

```bash
SKILL=<本 SKILL.md 所在目录>
PAPER=/input/paper.pdf       # 实际路径从 /input/case.json 读
W=/app/work
O=/app/output
CASE_ID=<case.json 的 case_id>
```

## 0. 读输入（不猜）

```bash
cat /input/case.json          # 论文路径、模板、页数上限、受众、时长、output_contract
cat /input/task.md            # 题面补充约束，与 case.json 冲突时以题面为准
ls /input                     # 找材料、模板、附加资源
```

`case.json` 里的领域标签**不能**当作论文内容的证据；只读实际文件。

## 1. 抽取（确定性）

```bash
python "$SKILL/scripts/extract_paper.py" "$PAPER" --out "$W/paper.json" --figdir "$W/figures"
```

看返回：`status`、`pages`、`figures` 数、`tables` 数、`warnings`。
`status=error, reason=encrypted_pdf` → 直接报 `failed`，不要伪造。

## 2. 骨架（确定性，强烈建议）

```bash
python "$SKILL/scripts/plan_assist.py" "$W/paper.json" --out "$W/plan.json" \
  --max-slides <页数上限> --json "$W/assist.json"
```

`assist.json.next_steps` 告诉你还差什么（补讲稿、补图页、合并次要页）。

## 3. 改写（唯一创作步骤）

读 `references/outline-patterns.md` 选骨架，按 `references/plan-schema.md` 改 `plan.json`：
把候选要点改成自己的说法、给每页写 `claim` 与 `notes`、确认每页 `evidence` 的页码。

## 4. 校验

```bash
python "$SKILL/scripts/validate_plan.py" "$W/plan.json" --paper "$W/paper.json"
```

`status=fail` 必须改完再走下一步。**提前失败比生成错版便宜。**

## 5. 出片

```bash
python "$SKILL/scripts/build_deck.py" "$W/plan.json" --out "$O/deck.pptx" \
  --evidence "$O/evidence.json" ${TEMPLATE:+--template "$TEMPLATE"}
```

## 6. 渲染

```bash
python "$SKILL/scripts/render_preview.py" "$O/deck.pptx" --out "$O/preview" --json "$O/render.json"
```

`status=no_renderer` → 在 `uncertainty` 里写明"未渲染"，不要假装有预览。

## 7. 自检

```bash
python "$SKILL/scripts/check_deck.py" "$O/deck.pptx" --plan "$W/plan.json" \
  --paper "$W/paper.json" --json "$O/check.json"
```

## 8. 证据复核

```bash
python "$SKILL/scripts/verify_evidence.py" "$W/plan.json" --paper "$W/paper.json" \
  --pdf "$PAPER" --json "$O/evidence_check.json"
```

## 9. 组装结果

```bash
python "$SKILL/scripts/make_result.py" --case-id "$CASE_ID" --deck "$O/deck.pptx" \
  --plan "$W/plan.json" --evidence "$O/evidence.json" --check "$O/check.json" \
  --render "$O/render.json" --pdf "$O/deck.pdf" --out "$O/result.json" \
  --status ok --evidence-check "$O/evidence_check.json"
```

## 产物清单

| 文件 | 谁生成 | 作用 | 缺了会怎样 |
|---|---|---|---|
| `$W/paper.json` | 步骤 1 | 唯一事实源（图、表、章节、页码） | 后续全部无依据 |
| `$W/plan.json` | 步骤 2–3 | 页计划：claim / 要点 / 讲稿 / 证据 | 无法出片 |
| `$O/deck.pptx` | 步骤 5 | 可编辑交付物 | 判 `failed` |
| `$O/evidence.json` | 步骤 5 | 页级证据映射（页脚来源） | 可核验性无从证明 |
| `$O/deck.pdf` / `$O/preview/*.png` | 步骤 6 | 渲染件 | `status` 降为 `partial` |
| `$O/check.json` | 步骤 7 | 溢出、缺讲稿、页码越界 | 问题带到交付 |
| `$O/evidence_check.json` | 步骤 8 | 重开 PDF 的引文断言 | 证据自述无法核 |
| `$O/result.json` | 步骤 9 | 结构化结果 + `case_id` + `uncertainty` | 平台无法回填字段 |

## 时间预算

| 步骤 | 建议耗时 | 说明 |
|---|---|---|
| 1 抽取 | 10–40 s | 图多的论文更慢 |
| 2 骨架 | 3–10 s | 纯确定性 |
| 3 改写 | 模型 1–2 次调用 | 这是主要 token 开销 |
| 4–8 | 共 20–60 s | 失败就回改 `plan.json`，不要反复重跑全链 |

一版可打开的 8 页优先于一份完美的 12 页：先落盘，再增量改进。
