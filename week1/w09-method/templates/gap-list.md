# 缺口与冲突清单模板（`gaps.json`）

一份好清单的标准：作者读完**不需要再问你任何问题**就能改稿。

```json
{
  "schema": "method-gaps/1.0",
  "gaps": [
    {
      "gap_id": "g-001",
      "element": "datasets",
      "severity": "medium",
      "question": "LongDocQA v2.1 的清洗脚本没有提供，清洗后 98,000 篇是如何得到的？",
      "action": "作者补清洗脚本路径或删掉「清洗后 98,000 篇」这一句",
      "conflict": false
    },
    {
      "gap_id": "g-002",
      "element": "parameters",
      "severity": "high",
      "question": "batch_size 在 configs/sparse.yaml:13 是 32，在 train.log:6 是 64，正文该用哪个？",
      "action": "以实际运行的那次（日志）为准；请确认对照实验是否也在 64 下进行",
      "conflict": true
    }
  ]
}
```

## 字段口径

| 字段 | 要求 |
|---|---|
| `gap_id` | `g-001` 递增，正文与 `review.md` 引用同一编号 |
| `element` | 六类之一：`steps` / `settings` / `parameters` / `datasets` / `baselines` / `repro` |
| `severity` | `high` = 影响结论或复现；`medium` = 影响完整性；`low` = 表述待确认 |
| `question` | 一句话问清，**带具体位置**（文件:行号或章节） |
| `action` | 作者要么补材料、要么删句、要么改口径 —— 必须可执行 |
| `conflict` | 同名参数取值不一致时为 `true`，且 `severity` 必须是 `high` |

## 严重度怎么定

- **high**：数值对不上、参数冲突、缺复现命令、缺种子/版本 —— 这类会让别人复现失败；
- **medium**：缺一类要素、划分口径不全、基线版本未记录 —— 这类会让审稿人追问；
- **low**：措辞待确认、材料里有一句没有条件限定的话 —— 这类不阻塞投稿。

## 别做的事

- 别把"我不知道"写成 gap —— gap 要带**具体问题**。
- 别把 high 降成 low 让 `check.json` 变绿 —— 判据按 `severity` 计，降级等于自欺。
- 别在 `gaps.json` 里写正文已经写好的内容之外的新事实 —— gap 只记录"缺什么"，不记录"我猜什么"。
