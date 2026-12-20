# 分析报告提纲（report-outline）

`stats_assemble.py` 生成的 `analysis.md` / `report.md` 可按此提纲阅读或二次撰写；
`audit` 时逐项对照可复算证据。

1. **来源与范围**
   - `data_source` / SQLite 库文件 + sha256 + 表 + 列；数据集族/版本/发布行数核对；
   - `task.md` 是否读到（未读到写清找过哪里）。
2. **数据质量**
   - 缺失计数与策略（`missing_policy`，不插补）；
   - 重复记录行号（仅报告、未删除）；
   - 异常值 IQR/MAD 标记（仅标记、未删除）。
3. **描述统计**
   - 分组或单变量总体（`all`）的 n / 均值 / 标准差 / 中位数 / 四分位 / 极值；
   - 对应 `results-table.csv`。
4. **前提检查**
   - `min_group_n`、`missing_rate`、`normality_hint`、`variance_homogeneity`（Brown-Forsythe）；
   - 门禁结果和不通过时的降级理由。
5. **检验与效应量**
   - 检验名、统计量、df、P 值方法/口径、效应量、区间或区间口径说明；
   - 多目标（`secondary_tests`）与相关扫描（`correlation_scan`）逐项列出。
6. **复算与核验**
   - `recompute.json`：报告值 vs 独立复算值、容差、是否通过；
   - `verification.json`：硬伤/软伤列表、合同字段填充状态。
7. **结论表述**
   - 只写证据允许的关联性表述，不超出研究设计；明确不做因果推断。
8. **限制与边界**
   - 不插补、不剔除异常值、不做正式 Shapiro-Wilk、不做领域判断等。
