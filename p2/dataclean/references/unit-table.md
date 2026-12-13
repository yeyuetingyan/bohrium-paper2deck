# 单位换算表（`scripts/clean_kit.py` 的 `UNITS` 与这里保持同步）

`value_std = (value × factor + offset − target_offset) / target_factor`。
基准单位：浓度 mol/L、质量浓度 g/L、时间 s、温度 K、压力 Pa、质量 g、长度 m、比例 1。

## 1. 单单位

| 类别 | 单位 | factor | offset | 目标单位 |
|---|---|---|---|---|
| 浓度 | M / mM / µM(uM) / nM / pM | 1 / 1e-3 / 1e-6 / 1e-9 / 1e-12 | 0 | mM |
| 质量浓度 | mg/mL、g/L、µg/mL(ug/mL) | 1 / 1 / 1e-3 | 0 | g/L |
| 时间 | s / min / h | 1 / 60 / 3600 | 0 | h（量级过小则保留原单位） |
| 温度 | K / °C(℃) | 1 / 1 | 0 / 273.15 | K |
| 压力 | Pa / kPa / MPa | 1 / 1e3 / 1e6 | 0 | kPa |
| 质量 | g / mg / µg(ug) / kg | 1 / 1e-3 / 1e-6 / 1e3 | 0 | g |
| 长度 | m / mm / µm(um) / nm | 1 / 1e-3 / 1e-6 / 1e-9 | 0 | mm |
| 比例 | % / fraction | 0.01 / 1 | 0 | fraction |

## 2. 复合单位

形如 `A/B` 的复合单位按 `factor_A / factor_B` 处理，维度记为 `dim_A_per_dim_B`。
已知可组合的例子：`mg/mL`（质量浓度）、`µg/mL`、`mA/cm2`（电流密度，白名单内但不换算）。

## 3. 换算后"量级离谱"的保护

若换算结果的绝对值落在 `1e-6` 之外或 `1e9` 之上，**不换算**，保留原单位并写入
`pending.json`（`kind=conversion_magnitude_outlier`）。

理由：`35 ns → 9.7e-9 h` 在数学上正确、在报告里没有意义；这种"勉强统一"会让下游误以为口径已经对齐。
要统一就用更合适的量级单位（在 `field-map.json` 的 `allowed_units` 里加 `ms/µs/ns` 后由人决定）。

## 4. 不在表内的单位怎么办

1. 查看题面材料是否给出换算关系 → 有则写进 `decisions.json` 的 `unit_overrides`（附 reason）
2. 没有 → 保留原样 + 进 `pending.json`（`kind=unknown_unit`）
3. **不要**自行假设（例如把 `wt%` 当 `%`、把 `a.u.` 当绝对值）

## 5. 扩表方法

在 `scripts/clean_kit.py` 的 `UNITS` 里加 `单位名: (维度, factor, offset)`，
同时在 `references/field-map.json` 的 `allowed_units` 里登记；两处缺一都会在核验阶段暴露
（`units_allowed` 或 `unit_dimension_mismatch`）。
