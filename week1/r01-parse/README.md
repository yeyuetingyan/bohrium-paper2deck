# paper-parse — 科研 PDF 解析与按合同作答

把科研 PDF 解析成**能指回原文**的结构化结果（正文顺序、章节树、表格行列、题注、公式编号、参考文献），
再按 `case.json` 的 `output_contract` 逐条作答并逐条核验：每条答案都带页码与逐字引用，答不出来的显式声明缺失。

Skill 本体是 `SKILL.md`（Agent 读它决定怎么调用）；本文件是给人看的使用说明与维护信息。

## 快速开始

```bash
pip install -r requirements.txt           # 只有 pymupdf
python scripts/run_parse.py --case /input/case.json --out /app/output
```

一条命令 = 解析 → 按合同作答 → 7 项核验 → 写 `result.json`。判断类字段需要 Agent 先写
`answers.json`（放 `/app/output` 或 `--answers` 指定），重跑同一条命令即自动带上。

只解析、或只作答：

```bash
python scripts/parse_document.py --case /input/case.json --out /app/output
python scripts/answer_case.py  --case /input/case.json --work /app/output
```

## 目录

| 路径 | 作用 |
|---|---|
| `SKILL.md` | Skill 定义：一条命令、产物、核验项、失败模式 |
| `scripts/run_parse.py` | 一条命令的驱动（解析 → 作答 → 核验，打印一行 JSON 摘要） |
| `scripts/parse_document.py` | PDF → `document.md` / `blocks.json` / `check.json`（版面顺序、页眉页脚剔除、跨页接续） |
| `scripts/answer_case.py` | 合同 → `answers` + `result.json` + `verification.json`（结构类规则填，判断类由 Agent 填） |
| `scripts/paperkit.py` | 公共内核：页/栏/块模型、表格行列、引用逐字核验、结果发射 |
| `examples/example_case.json` | 最小案例：`paper_path` / `max_pages` / `output_contract` |
| `examples/make_sample_pdf.py` | 生成样例 PDF（离线自测用） |
| `requirements.txt` | 依赖（`pymupdf`） |
| `GITHUB_URL.txt` | 公开仓库链接 |

## 输入 / 输出

**输入**：`case.json`（`paper_path`、`max_pages`、`language`、`output_contract`）+ PDF 文件。

**输出**：`result.json`（主交付，合同字段在根上镜像）、`verification.json`（7 项核验）、
`document.md`、`blocks.json`、`check.json`、按需的 `figures/`。

## 两个状态

- `parse_status`：`ok` / `partial`（有扫描页或读不出的页）/ `failed`；
- `case_status`：`complete` / `incomplete` / `blocked`（缺必填答案，退出码 2）/ `failed`。

两者都由核验决定：`case_status=complete` 仅仅当 7 项核验的硬项全部通过。

## 限制

- 不做 OCR：纯扫描页记入 `scanned_pages` 并返回 `partial`，不猜测补字。
- 图表与公式只做结构识别（位置、编号、上下标字符），不解释科学含义。
- 判断类答案的质量取决于调用方 Agent；核验只保证"有依据、可回溯"，不保证"答对了题意"。

## 维护

- 版本：`paperkit/answer/1.0`（2026-12-02）
- 改动记录：新增 `run_parse.py` 一条命令驱动；`answer_case.py` 输出 7 项核验与双状态；结构类字段带页码与逐字引用。
- 自测：`python examples/make_sample_pdf.py /tmp/s.pdf && python scripts/run_parse.py --case examples/example_case.json --out /tmp/o --pdf /tmp/s.pdf`
  → `{"parse_status":"ok","case_status":"complete","checks_passed":7,"checks_total":7}`
