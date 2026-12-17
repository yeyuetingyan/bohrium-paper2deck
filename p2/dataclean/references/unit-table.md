# 单位换算表（`scripts/clean_kit.py` 的 `UNITS` 与这里保持同步）

`value_std = (value × factor + offset − target_offset) / target_factor`。
基准单位：浓度 mol/L、质量浓度 g/L、体积 L、时间 s、温度 K、压力 Pa、质量 g、长度 m、比例 1。

**微符号**：`µ`(U+00B5) 与 `μ`(U+03BC) 由 `norm_unit_text()` 归一到同一个微符号 `µ`（NFKC 会把
U+00B5 变成 U+03BC，所以不能只做 NFKC）。`µg/mL` 与 `μg/mL`、`µM` 与 `μM` 命中同一条目。

## 1. 单单位

| 类别 | 单位 | factor | offset | 目标单位 |
|---|---|---|---|---|
| 浓度 | M / mM / µM(uM) / nM / pM / mmol/L | 1 / 1e-3 / 1e-6 / 1e-9 / 1e-12 / 1e-3 | 0 | mM |
| 质量浓度 | mg/mL、g/L、mg/dL、g/dL、µg/mL(ug/mL)、mg/L、µg/L(ug/L)、ng/mL、ng/L、pg/mL、pg/L | 1 / 1 / 1e-2 / 10 / 1e-3 / 1e-3 / 1e-6 / 1e-6 / 1e-9 / 1e-9 / 1e-12 | 0 | g/L |
| 体积 | L / dL / mL / µL(uL) / nL | 1 / 1e-1 / 1e-3 / 1e-6 / 1e-9 | 0 | mL |
| 时间 | s / min / h | 1 / 60 / 3600 | 0 | h（量级过小则保留原单位） |
| 温度 | K / °C(℃) | 1 / 1 | 0 / 273.15 | K |
| 压力 | Pa / kPa / MPa | 1 / 1e3 / 1e6 | 0 | kPa |
| 质量 | g / mg / µg(ug) / kg | 1 / 1e-3 / 1e-6 / 1e3 | 0 | g |
| 长度 | m / mm / µm(um) / nm | 1 / 1e-3 / 1e-6 / 1e-9 | 0 | mm |
| 比例 | % / ‰ / fraction | 0.01 / 0.001 / 1 | 0 | fraction |

> 注：`mg/L` 与 `µg/mL` 数值等价（同为 1e-3 g/L）；`ng/mL` 与 `µg/L` 等价（1e-6 g/L）。
> 常见等价写法（`mg/l`、`µg/ml`、`umol/L`、`ml` 等）在 `UNIT_ALIASES` 里登记。
> 长度 `µm` 与浓度 `µM` 是两回事：前者带小写 m，后者带大写 M。

## 2. 复合单位

形如 `A/B` 的复合单位按 `factor_A / factor_B` 处理，维度记为 `dim_A_per_dim_B`。
常用质量浓度（`mg/mL`、`g/L`、`mg/L`、`µg/mL`、`ng/mL` …）与 `mmol/L` 已作为**单单位**显式登记
（维度统一为 `mass_conc` / `concentration`），复合分支只是兜底。
`mA/cm2`（电流密度）在白名单内但不在换算表，原样保留不换算。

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
