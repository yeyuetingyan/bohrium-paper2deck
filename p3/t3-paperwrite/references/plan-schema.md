# plan.json schema (writing plan)

`work/plan.json` 是 Agent 读完材料后写的写作计划；`pw_draft.py` 把它解析为 `draft.json` 与 `manuscript.md`。

```json
{
  "title": "Manuscript title",
  "sections": [
    {
      "heading": "Results",
      "level": 1,
      "paragraphs": [
        {
          "paragraph_id": "P1",
          "text": "Editable paragraph text with citation marker [S1, p. 2].",
          "claims": [
            {
              "claim_id": "C1",
              "text": "Factual claim sentence used for verification.",
              "evidence_ids": ["M1"],
              "citations": [{"key": "S1", "page": 2, "quote": "verbatim quote from source if available"}],
              "numbers": ["25%", "n = 40", "p = 0.01"]
            }
          ]
        }
      ]
    }
  ]
}
```

## 字段规则

- `sections[].heading`：来自 `case.json.sections/outline/section_template` 或 `plan_template.json`；保持学科要求的章节顺序。
- `paragraphs[].text`：真正写进 `manuscript.md` 的段落文本；不写空泛占位，不加入材料外事实。
- `claims[]`：每个事实性论断一条，供 `pw_check.py` 核验；描述性/过渡句可不列为 claim，但不得借“过渡”塞入新事实或数字。
- `evidence_ids`：`materials.json` 中实际存在的材料 `id`；缺失页/缺数据的材料也保留其 id，让检查记录 `not_verified`，不要从计划里消失。
- `citations`：`{key, page, quote?}`；`key` 必须存在于 `materials.json.citations`；`page` 用材料提供的真实页码，没有页码就留空（检查会标 `citation_page_missing`）。`quote` 只能是实际读到的原文，不能编造。
- `numbers`：把段落/claim 中出现的数字、单位、样本量、p 值显式列出；`pw_draft.py` 也会从文本自动抽数字 token。检查要求每个 token 在 `evidence` 或引文文本中真实出现。
- `verified`：**不要手写**；只有 `pw_check.py` 通过 `verified_flags_match_checks` 后才由结果表达。不要在计划里预填 `true` 冒险。

## 模板生成与检查

没有 `work/plan.json` 时，`pw_draft.py` 会复制 `plan_template.json` 并输出 `partial` 草稿（空段落）；这是安全占位，不是完整稿件。写好计划后重跑：

```bash
python scripts/pw_draft.py --work /app/work
python scripts/pw_check.py --work /app/work
python scripts/pw_assemble.py --input /input --work /app/work --out /app/output
```
