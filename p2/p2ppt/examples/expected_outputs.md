# 示例产物说明（**示例，不是正式案例结果**）

`examples/` 里放的是**示意**输入与**示意**产物描述。正式案例由平台在运行时提供，
本包不预置任何正式答案（题面要求："不能用预制答案代替实际运行"）。

| 文件 | 是什么 | 是不是正式结果 |
|---|---|---|
| `sample_paper_zh.txt` | 自备的中文论文样例：6 页栏、11 个章节、图 1–4（**图 1 是示意图**）、表 1（3 行数据）、含数值与单位 | 不是 |
| `sample_deck_plan.json` | 上面那篇论文的页计划（9 页）：四拍主线 + 页级主张 + 逐条证据 | 不是 |
| `example_case.json` | `case.json` 的示意输入：页数、受众、模板名、`output_contract` | 不是 |

## 一次真实运行会产生什么（用样例跑出来的形态）

```text
work/paper_model.json     论文面：11–12 章节（文本 11 / PDF 路径 12）/ 图1–4 / 表1(4 行) / 28 句 / 32 数字
work/plan_check.json      22 条结构检查
out/evidence_map.json     9 页 / 18 条要点 / 18 条证据，定位覆盖 S1..S10、图1–4、表1
out/evidence_report.json  引用 3 处、数字 24 个，五道 hard 闸门全 pass
out/coverage_report.json  13 条要求（8 条主线点 + 5 个必需角色）全部 pass，无硬/软缺口
out/presentation.pptx     9 页可编辑演示
out/check.json            44 个文本框，0 溢出，最大备注重叠 0.083，最小字号 10pt
out/preview/slide-01..09.png
out/presentation.pdf      真实渲染器导出的 9 页 PDF
out/render.json           字体嵌入实测（全部嵌入）
out/rerun.json            6 条命令 + 3 个输入哈希 + 4 个产物哈希 + layout_fingerprint
out/result.json           status=ok，41 条 compliance_checks，exceptions=[]，change_log 非空
```

> 上面这些数字是**用 `examples/sample_paper_zh.txt` 跑出来的形态**，
> 换一篇论文就会变。**不要**把它们当成正式案例的得分或结果抄进材料里。
> 想看它们从哪来：`python tests/selftest.py --keep`，
> 临时目录里保留全部中间产物。

## 怎么换成自己的案例

```bash
# 1) 抽取你自己的论文（PDF 或文本）
python scripts/paper_extract.py /input/paper.pdf --out work/paper_model.json

# 2) 照着 plan-schema.md 写 deck_plan.json（章节 id/图号从上面那份 JSON 里抄）
#    可选：python scripts/plan_assist.py work/paper_model.json --case /input/case.json \
#              --out work/deck_plan.json       # 先出确定性骨架，再人工改写
#    模板/起始稿件/workorder 都可自动发现；下面显式写 --template 只是最直白的用法
python scripts/run_all.py --plan work/deck_plan.json --paper /input/paper.pdf \
    --case /input/case.json --template /input/template.pptx \
    --work work --out out
```

补充样例素材时**只加文本文件**：本包不得出现 `pdf/pptx/png` 等二进制
（题面原文：提交 pdf、docx、pptx 等二进制文档按提交包不合法处理）。
需要模板或 PDF 时，用 `tests/selftest.py` 里的 `make_template()` / `make_paper_pdf()` 现场合成。
