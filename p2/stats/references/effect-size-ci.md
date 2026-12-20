# 效应量与区间口径（effect-size-ci）

`stats_assemble.py` 用 `work/data.json` 独立复算统计量、P 值、效应量与区间，并在
`recompute.json` / `result.json.recompute` 落盘。不同检验的区间口径不同，不能把
"有数字"当作"口径正确"（`effect_size_name_matches_test` 会点名口径不匹配）。

| 检验 | 效应量 | 定义 / 方向 | 区间 |
|---|---|---|---|
| `welch_t` | Cohen's d（合并标准差） | d = (mean_a - mean_b) / s_pooled，s_pooled 为两组样本方差按自由度合并 | 均值差 mean_a - mean_b 的 95% CI（Welch 自由度 t 分位点） |
| `student_t` | Cohen's d（合并标准差） | 同上，但标准误按等方差合并、df = n_a+n_b-2 | 均值差 95% CI（Student 自由度） |
| `mann_whitney_u` | rank-biserial / r | r = z / sqrt(n)，z 为含并列校正的正态近似（小样本精确 p 时 r 仍按该定义给出） | 秩检验没有均值差区间；给效应量或 `ci_note` |
| `anova_oneway` | η² | SS_between / (SS_between + SS_within) | 多组均值差的同时区间，不是两组均值差区间；给效应量或口径说明 |
| `kruskal_wallis` | ε² | (H - k + 1) / (n - k)，并列校正后的 H | 无均值差区间；给效应量或 `ci_note` |
| `chi_square` | Cramér's V | sqrt(χ² / (n · min(r-1, c-1))) | 列联表关联无均值差区间；给效应量或口径说明 |
| `pearson_r` | Pearson r | 样本相关系数 | Fisher z 变换：z = atanh(r)，SE=1/sqrt(n-3)，反变换得 95% CI |
| `spearman_rho` | Spearman ρ | 对秩后的 Pearson r | 同样用 Fisher z 变换近似区间（n 为有效配对数） |

补充：
- `statsmath.mean_diff_ci` 只对 t 检验/均值差给出区间；其他检验的 `ci_reported` 不会把
  Cohen's d 区间硬套到 ANOVA/卡方上。
- 相关区间在 `auto_analyze.py` 的 `_fisher_ci` 中计算；n<=3 或 |r|≈1 时返回退化区间并写明
  `method=fisher_z_degenerate`，不外推。
- 效应量缺失/退化时 `effect_size.value=null` 并带说明，不编造数值；非参数检验的 `ci_note`
  与匹配效应量使其仍满足 `effect_size_present` / `ci_present`。
- 精确复算：`statkit.recompute_statistic` 对 8 种推断检验统一返回统计量、P 值、效应量/CI（如适用）
  与 `columns_used`；不能复算时由 `stats_assemble.py` 判硬伤，不静默放行。
