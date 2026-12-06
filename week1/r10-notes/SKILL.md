---
name: paper-notes
description: 把论文 PDF 变成与原文结构对齐、每条可回查的结构化笔记，并按案例的输出合同逐条作答（论文卡片、章节笔记、研究问题、数据、前提条件、含数值的关键发现、局限、术语表、检索索引）。当任务要求"文献总结""结构化笔记""论文卡片""章节摘要""知识点提取""证据链接""可检索笔记"，或要求为后续写作/综述准备可复用笔记时使用。
---

# PaperNotes：与原文结构对齐、按合同作答的可回查笔记

读一篇论文写笔记，难的不是压缩，而是四件事：**对得上**（骨架跟着论文自己的章节走）、**留得住**（研究问题、数据、方法条件、发现、局限都在）、**找得回**（每条能指到页码与块号）、**用得上**（能检索、能比较、能接着写）。本 Skill 只做这四件事，不做领域判断，也不替读者下结论。

## 两条硬规矩（先读这一节）

1. **状态由校验决定，不由乐观决定。** 输出里有**两个独立状态**：
   - `notes_status`：笔记建没建起来（`ok` / `partial` / `failed`）；
   - `case_status`：输出合同答没答完（`complete` / `incomplete` / `blocked` / `failed`）。
   骨架一律先记 `incomplete`；答不出来的字段写 `missing_information` 并记 `blocked`。**不允许**"笔记建好了"就写"案例完成"，也不允许把没核验过的答案写成事实。
2. **第一次动作是逐条读 `output_contract`。** `/input/case.json` 的 `output_contract` 列出这个案例要交的字段名。字段名以案例为准，不要用自己的命名去猜它的语义；合同里有而笔记里没有的，必须**显式声明缺失**，不能填 `null` 就算交差。

## 何时触发

- 输入是论文 PDF，要求生成摘要、笔记、卡片、章节总结、知识点清单；
- 要求"每条结论有出处""能回到原文核对""笔记可检索"；
- 评测环境给出 `/input/case.json`（可能含 `paper_path`、`max_pages`、`output_contract`）。

## 输入

- `/input/case.json`：字段名不固定，`paper_path` / `pdf` / `input.paper` 均可；`max_pages` 限页数；`output_contract` 是需要回填的字段名（dict 或 list 均支持，值可为 `{"type": ...}` 或 `{"question": ...}`）。
- 同目录 `task.md`：以题面为准。
- 找不到 `case.json` 时，脚本在 `/input` 下取第一个 `.pdf`。

不依据 `case.json` 的领域标签推断内容；只读实际文件。

## Workflow（照顺序执行，不要跳步）

```bash
SKILL=/skills/weekly-skill            # 或本目录
OUT=/app/output
```

1. **读合同**：打开 `/input/case.json`，把 `output_contract` 的 key 逐条抄下来（这是交付清单），并看 `task.md` 有没有额外要求。
2. **建笔记**：
   ```bash
   python "$SKILL/scripts/build_notes.py" --case /input/case.json --out "$OUT"
   ```
   产出 `notes.md` / `notes.json` / `anchors.json` / `concepts.json` / `index.json` / `check.json` / `result.json`。
3. **看自检**：读 `check.json`，确认 `anchor_valid == anchor_checked`、`field_coverage` 里哪几类为 false、`scanned_pages` 是否为空。这几项决定后面哪些字段能答、哪些必须声明缺失。
4. **按合同作答**：合同里属于"结构类"的字段（题名/作者/年份/章节/字段/计数/术语）已由第 2 步的确定性规则填好；**属于判断题的字段（summary、conclusion、critique、compare 等）必须自己读 `notes.md` 写出来**，写进 `answers.json`：
   ```json
   {"answers": [{"key": "summary", "value": "……", "page": 2, "quote": "原文逐字片段"}]}
   ```
   每条答案三件事缺一不可：`value`（你的答案）、`page`（来源页）、`quote`（该页的**原文逐字片段**）。表格题再给 `table: {"row": 2, "column": "BLEU"}`。
5. **核验并落盘**：
   ```bash
   python "$SKILL/scripts/answer_notes.py" --case /input/case.json --work "$OUT" \
          --answers "$OUT/answers.json" --out "$OUT"
   ```
   它会逐条核验并重写 `result.json`（合同字段**同时**出现在 `answers[]` 与结果根上），另写 `verification.json`。
6. **没时间逐条作答时**用确定性骨架救急：`--auto`（只填结构类字段，其余记 `missing_information` + `blocked`，退出码 2）。**这是兜底，不是完成态。**
7. **自查**：`python "$SKILL/tests/selftest.py"`，23 项断言应全过（含 6 个必抓反例）。

## Validation（7 项，脚本实际执行并逐条写 pass/fail）

| 检查 | 判据 | 不通过的后果 |
|---|---|---|
| `required_fields_present` | 合同每个 key 都有非空答案 | `case_status=blocked`，退出码 2 |
| `contract_coverage` | 已答 key 覆盖合同全集 | 状态降级为 `incomplete` |
| `page_range` | 每条 `page` 落在 `1..check.pages` | 硬失败 |
| `quote_verbatim` | `quote` 去空白小写后能在该页原文找到（允许相邻页续接，记 `quote_on_neighbour_page`） | 硬失败（= 引用是编的） |
| `number_traceable` | 答案里的每个数字都能在来源页找到（多值答案逐条回各自页核） | 硬失败（= 数字是编的） |
| `table_cell_consistency` | 表格答案的 `row`/`column`/`value` 三者一致，`column` 出现在引用里 | 硬失败 |
| `missing_declared` | 未答字段都带 `missing_information` 原因 | 状态记 `blocked` |

`case_status` 只在这 7 项里**没有硬失败**时才可能写 `complete`。

## Failure modes（症状 → 动作）

| 症状 | 动作 |
|---|---|
| `check.json` 的 `scanned_pages` 非空 | 那几页没有文字层：`notes_status=partial`，在 `uncertainty` 点名页码，**不要用想象补内容** |
| `field_coverage.findings=false` | 论文确实没给数值结论：该字段写 `missing_information: object_not_in_material`，不要从别处借数字 |
| 合同 key 不认识（如 `key_takeaways`） | 先按语义归类；归不进去就留空并写 `missing_information` + `hint`，**不要猜字段含义硬填** |
| 引用核验失败（`quote_not_verbatim`） | 回 `notes.md` 复制原文句子，别自己改写再当引用 |
| 数字核验失败 | 该数字不在来源页：删掉它或换成原文里真实存在的数字 |
| 加密 PDF / 空文本 | `notes_status=failed`，`case_status=failed`，退出码 2，说明需 OCR 或换文件 |
| 论文无标题 | 单节结构 `structure=false`，不编造章节名 |
| 超长论文被 `max_pages` 截断 | `warnings` 记录截断页，`uncertainty` 写明"仅前 N 页" |
| 双栏错序 | 解析层按栏序重排；仍有疑问时用 `check.json` 的块序复核 |

## 输出（写到 `/app/output/`）

```
output/
├── notes.md          人读版：论文卡片 / 结构树 / 章节笔记 / 关键发现 / 条件 / 局限 / 术语
├── notes.json        机器可读：sections[] 与 fields{}，每条含 anchor
├── anchors.json      全部笔记的锚点（page / block / quote / hash），供逐条回查
├── concepts.json     术语与缩写（首次出现位置 + 频次）
├── index.json        倒排索引（词 → 块号），供后续检索
├── check.json        解析自检：锚点命中、字段覆盖、结构识别、扫描页
├── answers.json      Agent 写的合同答案（第 4 步产出，可留档）
├── verification.json 7 项核验的逐条结果
└── result.json       case_id / notes_status / case_status / primary_result / document_structure
                      / answers / verification / evidence / uncertainty / artifacts，并镜像全部合同字段
```

`result.json` 的合同字段**在根上镜像一份**（`result["summary"]` 等），同时在 `answers[]` 里保留 `page`/`quote`/`verified`，评委按任一种方式取值都拿得到。

## 规则（笔记质量要点）

1. **章节只来自论文本身**：标题层级取自版式与编号（`3.2.1` 为三级）；公式行、项目符号行、句号结尾的正文首句、摘要里的单个加粗词都不算标题；题名/作者区不建章节、不产笔记。
2. **笔记是原文摘录，不是转写**：每条都是句中逐字文本 + 页码 + 块号；`anchor_check` 逐条验证 quote 能在对应块中命中（连字 ﬁ/ﬂ、软连字符、不间断空格已归一）。版式断块切出的半句碎片（小写起头、或没有句末标点）不进笔记。
3. **五类字段各有线索词**：研究问题（we propose / 本文研究…）、数据（dataset / 语料库…）、前提与条件（assume / 批大小 / 预算 / 假设…）、发现（数值 + 比较词）、局限（limitation / future work / 局限…）。线索词中英双语，命中与否写入 `check.json.field_coverage`。
4. **参考文献与致谢不产笔记**：记入 `check.json` 的 `skipped`，避免文献表污染笔记。
5. **数值不认引用编号**：抽数值前先去掉 `[13]` 这类引用标记，避免把文献序号当成实验指标；表格题注句不当作发现。
6. **无标题论文不硬造结构**：全文没有可识别标题时，输出单一节并标记 `structure=false`，在 `uncertainty` 写明。
7. **诚实边界**：扫描件（无文字层）直接 `status=failed` 并提示需 OCR；加密 PDF `status=failed`；页数截断记入 `warnings`。

## 证据与回查

每条笔记形如：

```json
{"text": "Our model achieves 28.4 BLEU ...", "role": "result",
 "anchor": {"page": 1, "block": "p1b25", "quote": "Our model achieves 28.4 BLEU ...", "hash": "9f2c..."}}
```

回查方式：按 `page` 打开 PDF，用 `quote` 检索；`block` 是该页第几个正文块，`hash` 是块文本前 16 位 SHA-256，可用于判断笔记是否被改动过。

## 脚本参数

| 脚本 | 参数 | 说明 |
|---|---|---|
| `scripts/build_notes.py` | `--case` / `--pdf` / `--out` / `--max-pages`（默认 80） | 一次调用完成解析、切章、抽字段、建锚点、写索引与自检 |
| `scripts/answer_notes.py` | `--case` / `--work` / `--answers` / `--auto` / `--out` | 按合同作答 + 7 项核验 + 重写 `result.json` |
| `tests/selftest.py` | `--json` | 现场自检，23 项断言 |

## 预算与边界

平台给每次案例 64 次模型请求、900 秒、单响应 16384 tokens。笔记本身由脚本确定性产出，**不消耗模型请求**；只有第 4 步"按合同作答"的判断题才需要模型，通常 1–3 次调用即可。时间紧时先跑第 2 步保存 `notes.md`，再补 `answers.json`。

## 最小示例

仓库不放二进制样例（平台预检只接受 UTF-8 文本），演示论文现场生成：

```bash
python examples/make_sample_pdf.py /tmp/sample.pdf
python scripts/build_notes.py --pdf /tmp/sample.pdf --out /tmp/demo
python scripts/answer_notes.py --work /tmp/demo --auto --out /tmp/demo
```

示意输出见 `examples/expected_shape.json`（**示例数据，不是正式案例结果**）。

## 限制

- 笔记条目是**原文句子的摘录**，不做同义改写；需要浓缩时由上层 Agent 在引用这些条目的前提下自行概括；
- 角色标签（目的/方法/结果/局限）按线索词给出，是候选而非判定，`notes.md` 已注明需复核；
- 数学公式只按文本保留，公式内的记号不解释；
- 表格与图的正文不进入笔记，只记录题注（`notes.json.captions`）；
- 章节切分依赖版式标题；纯排版无标题的旧扫描论文只能给出单节结构。
