# 数据字典（本题的「现场材料」之一，格式故意用 markdown 表格）

本文件由组织方随汇总表一起提供。`scripts/clean_spec.py` 会按候选键（`dictionary` /
`data_dictionary` / `codebook` …）从 `/input/case.json` 找到它，并按列名同义词
（`metric` / `指标`、`allowed_units` / `允许单位`、`qc_min` / `下限` …）解析。

## 指标表

| metric | allowed_units | qc_min | qc_max | description |
|---|---|---|---|---|
| PCE | % | 0 | 100 | 光电转换效率（power conversion efficiency） |
| Voc | V, mV | 0 | 2.0 | 开路电压（open-circuit voltage） |
| Jsc | mA/cm2 | 0 | 60 | 短路电流密度（short-circuit current density） |
| PLQY | fraction | 0 | 1 | 光致发光量子产率（photoluminescence quantum yield） |
| Cs concentration | µM, M | 0 | 1000 | 前驱液 Cs 浓度 |
| trap density | cm-3, cm^-3 | 0 | 1e18 | 缺陷态密度 |

## 字段语义

| field | 语义 |
|---|---|
| material | 材料体系（本表统一为 CsPbI3） |
| metric | 指标名，必须在上表里 |
| value | 该指标在原文表格中的**转写值**（不做任何统计推断） |
| unit | 原文表头声明的单位 |
| condition | 测试条件（光照/温度） |
| batch | 该行来自哪一次汇总（EXP-A/B/C） |
| source | 汇总表编号 |
| page | 汇总表页码 |
| notes | 转写备注 |

## 缺失哨兵

本数据集的缺失哨兵：`-999`、`-9999`、`n.d.`、`N/A`、`NA`、`#N/A`、空串、`null`。
**识别为缺失后不得填补**（不得用均值/中位数/插值/上游文献补）。
