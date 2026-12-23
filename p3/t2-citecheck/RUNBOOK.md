# RUNBOOK · citation-fact-audit（使用与方法说明）

## 1. 它做什么

对一份稿件逐条核验 **引用是否支持结论、事实来源是否可靠、证据定位是否落得到原文**，
输出可抽样复核的审查单（问题清单 + 逐字引文 + 严重度 + 可执行建议）与机读核验结果。

## 2. 完整调用步骤（三步；第 1、3 步是纯脚本，第 2 步是 Agent 出审查单）

```bash
# 第 1 步 · 确定性预处理（拆稿 → 带引用的候选主张 → 引用-文献表解析 → plan.json / manuscript.json）
python scripts/audit_prep.py --input /input --out /app/work

# 第 2 步 · Agent 读 work/plan.json，写 work/audit.json
#   （findings[] 的 category / severity / location{section,para_id} / quote /
#     citation_record{kind,ref_number,support_level} / detail / suggestion / evidence；
#     加上 unresolved[] · coverage · notes —— 受控词表见 SKILL.md）

# 第 3 步 · 确定性校验与装配（逐条真跑 11 项 Validation = 9 硬 + 2 软，硬伤即 blocked + rc=2）
python scripts/audit_assemble.py --work /app/work --out /app/output
```

## 3. 输入 / 输出解释

| 位置 | 内容 |
|---|---|
| 输入 | `/input/case.json`（含 `output_contract`）· `/input/task.md` · `/input/materials/manuscript.md`（可内嵌文献表）· 可选 `materials/references.md` |
| `work/plan.json` | 稿件结构（节 / 段 / 句）、带引用的候选主张 `CL001…`、引用-文献表解析（含 `cited_but_missing_in_bib` / `in_bib_but_never_cited`）、受控词表 |
| `work/audit.json` | **Agent 产出的审查单**（唯一由 Agent 写的文件） |
| `output/result.json` | 合同字段在根上；含 `status`（ok / partial / blocked）与汇总 |
| `output/findings.md` · `findings.csv` | 人读的问题清单 |
| `output/citation-audit.json` · `report.md` | 引用核验明细 + 报告 |
| `output/verification.json` | 11 项 Validation（9 硬 + 2 软）的逐条落盘（硬/软、判据、通过与否） |

## 4. 关键方法

- 每条发现必须**指到原文**：`location{section, para_id}` + 逐字 `quote`，脚本回该段逐字核验
- 引用类结论必须**能解析**：`resolved`（编号在文献表内 + 支持级别）或 `unresolved` + 原因
- 建议必须**可执行**：含动作动词（补充 / 改写 / 降级 / 删除 / 标注 / 核对）；空泛套话判失败
- 判断不了就 `no_judgement` + 理由，进待复核；**不许冒称**"已联网核实""已完成全文审查"
- 两个状态怎么读：`ok` 十一项全过 · `partial` 无硬伤但有软伤 · `blocked`（rc2）有硬伤不要交

## 5. 适用场景 / 限制

- 适用：有参考文献表的稿件/材料；投稿前自查、审稿定位、要求可抽样复核的审查单
- 不适用：润色、查重、原始数据重分析；需要联网核实文献真实性/撤稿状态（写进 `uncertainties`）
- 支持级别是逐条阅读判断；脚本只核验其**结构**（编号存在、级别合法），不判断判断本身对错

## 6. 失败处理（症状 → 动作）

| 症状 | 动作 |
|---|---|
| `reason=no_manuscript`（rc2） | 缺 `materials/manuscript.md` |
| `findings_located` 失败 | `para_id` 必须来自 `plan.json` 里真实存在的段 |
| `quotes_verbatim` 失败 | 引文从稿件该段复制；跨段引用拆成两条 |
| `citations_valid` 失败 | 引用类发现写 `resolved` + 文献表编号，或 `unresolved` + 原因 |
| `suggestions_executable` 失败 | 改成"改哪一句 / 补什么证据 / 把哪个结论降级" |

## 7. 自查

```bash
python tests/selftest.py --json tests/selftest-report.json   # 24 项断言（含 10 组故意做错的审查单 + 2 条降级路径）
python demos/fail_demo.py                                    # 失败演示
```

## 8. 资源表

| 资源 | 版本 / 依赖 | 路径 | 来源 | 使用条件 |
|---|---|---|---|---|
| Python | ≥3.8，**仅标准库** | 运行时自带 | 平台容器 | 无第三方包 |
| `scripts/audit_prep.py` | 本包 | 包内 | 自研 | `--input --out` 显式传路径 |
| `scripts/audit_assemble.py` | 本包 | 包内 | 自研 | `--work --out` |
| `scripts/auditkit.py` | 本包 | 包内 | 自研（被 prep/assemble 导入） | 无需单独调用 |
| `tests/selftest.py` | 本包 | 包内 | 自研 | 自检用；不依赖作者个人目录 |
| `demos/fail_demo.py` | 本包 | 包内 | 自研 | 失败演示 |
