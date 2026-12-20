# 方法选择规则（method-selection）

本文件说明 `scripts/auto_analyze.py` 如何从 `plan.json` 的体检结果和任务文本选择检验。
它只把可复核的统计惯例写成确定性规则，**不新增 `stats_assemble.py` 的硬门槛**；
手写 `analysis.json` 的路径与旧版完全兼容。

## 1. 组间比较

| 数据形态 | 前提检查 | 自动选择 | 效应量口径 | 区间/说明 |
|---|---|---|---|---|
| 2 组 | 每组 n>=5、缺失率<=10%、偏度提示未失败 | `welch_t` | Cohen's d（合并标准差） | 均值差 95% CI（Welch 自由度） |
| 2 组 | 任一前提未通过，但每组 n>=2 | `mann_whitney_u` | rank-biserial / r | 秩检验不给均值差区间（`ci_note`） |
| 3 组及以上 | 每组 n>=5、缺失率<=10%、偏度提示未失败、Brown-Forsythe p>=0.05 | `anova_oneway` | η² | 给效应量与口径说明 |
| 3 组及以上 | 方差不齐、偏度提示未通过、或 n/缺失不满足参数前提 | `kruskal_wallis` | ε²（rank epsilon squared） | 给效应量与口径说明 |
| 任一组 n<2，或缺失率>50% | — | `descriptive_only` | 无 | 明确说明无法可靠推断 |

- **Welch t 而不是 Student t**：默认两组比较不假设等方差；`student_t` 仍在受控词表中供手写分析使用，但自动路径优先 Welch。
- **方差不齐只拦等方差检验**：Brown-Forsythe 只在自动选择中影响 `anova_oneway`；`welch_t`、非参数检验不受限。
- **n<2 的组**：标准差未定义，自动降级为描述统计；不把 `sd` 当 0。
- 检验结果中的 `assumption_gate` 仍由 `stats_assemble.py` 独立计算并落盘；自动脚本不会绕过原有复算/门禁。

## 2. 相关分析（任务明确要求"相关/correlation"且没有分组比较）

- 目标列取 `plan.data.guessed_value_key`；预测列优先取：
  1. `case.json` 的 `pair_hint`（显式 x/y 列）；
  2. 任务中明确点名的另一数值列；
  3. 其余数值列中与目标列 `|r|` 最大者。
- 方法：
  - 任务明确要求 Spearman / 秩相关 → `spearman_rho`；
  - 任务明确要求 Pearson / 线性相关 → `pearson_r`；
  - 未指定时：两列偏度提示都未失败 → `pearson_r`，否则 `spearman_rho`。
- 同时输出 `correlation_scan`（目标列对所有其他数值列的相关系数、P 值、n、Fisher z 95% CI）；
  主分析取上面选出的预测列。相关结果只作统计关联描述，不作因果解释。
- 无分组且任务没有相关性要求 → `descriptive_only`，但 `plan.descriptives` 仍包含目标列的单变量总体描述（`all`）。

## 3. 多目标（例如 Wine 的 alcohol 与 flavanoids）

`plan.data.target_candidates` 中除主目标外的数值列，若任务文本提到且与主目标使用同一分组列，
自动脚本会逐个独立选择检验，写入 `analysis.secondary_tests`；
`stats_assemble.py` 再把每个目标的统计量、P 值、效应量、描述统计与独立复算记录追加到
`result.secondary_tests` 和 `analysis.md`。**每个目标独立检验，未做跨目标多重比较校正**（`secondary_note` 写明）。

## 4. 明确不做的事

- 不根据领域知识挑选"该测哪个指标"；只依据 case.json、task.md 和列结构。
- 不做正式 Shapiro-Wilk；`shapiro_like_ok` 是偏度提示（|skew|<1，n>=8）。
- 不做多重插补、Bootstrap、混合效应模型、事后两两检验或跨目标校正。
- 不把自动脚本的选择包装成"唯一正确"；它是可复核的确定性默认值，研究者可在手写 `analysis.json` 中覆盖。
