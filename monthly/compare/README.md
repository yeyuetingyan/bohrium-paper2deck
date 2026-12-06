# paper-multidoc-compare

把同一研究问题下的多篇论文做成**可逐格复核**的比较矩阵。

一句话：**一个单元格 = 一个值 + 一篇文档 + 一段原文；先体检，再比较，后合成。**

## 三步

```bash
python scripts/compare_prep.py --input /input --out /app/work      # 读工单+语料，切段编号
#   Agent 写 work/matrix.json
python scripts/compare_assemble.py --work /app/work --out /app/output
```

## 十项核验

硬伤（locked + rc2）：cells_present、docs_covered、ields_in_schema、cells_sourced、
quote_verbatim、
umbers_in_quote、comparability_tested、erdicts_valid、contract_fields_present
软伤（partial）：units_recorded

## 三类必抓的错

| 错误 | 会被哪项抓到 |
|---|---|
| 跨体系合成（光催化 vs 光电催化） | comparability_tested（体检维度）+ erdicts_valid（归因） |
| 单位不同却当成一样 | comparability_tested（units 维度）+ units_recorded |
| 某篇没报某条件却默认一致 | docs_covered + unreported 保留要求 |

## 目录

```
SKILL.md                     入口（frontmatter + 流程 + 十项核验 + 失败模式）
SUBMISSION.md                题面要求的提交说明
scripts/compare_kit.py       段落切分、数值抽取、引文定位、维度与归因词表
scripts/compare_prep.py      预处理
scripts/compare_assemble.py  核验 + 交付
examples/workorder.json      合成工单
examples/corpus/*.md         三篇合成论文
examples/matrix.json         矩阵样例（非固定案例答案）
tests/selftest.py            21 项断言
tests/selftest-report.json   最近一次自检
```

## 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
```
