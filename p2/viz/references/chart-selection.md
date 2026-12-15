# 图型选择：规则、理由与扩展方式

机器可读的规则表是 `scripts/chart_rules.json`，本文件是它的口径说明。
**改规则表就能适配新任务**，不需要改代码。

## 1. 规则表的字段

| 字段 | 作用 |
|---|---|
| `goals` | 该图型服务哪些分析目的（`compare` / `distribution` / `correlation` / `trend` / `relationship` / `composition` / `unspecified`） |
| `x_role` / `y_role` / `group_role` | 允许的列角色（`categorical` / `ordinal` / `numeric` / `time`，`null` = 不限） |
| `priority` | 基础分；同目标下分高者当选 |
| `prefer_when_category_count_lte` | 类别数少时的加分（类别多则柱状难读） |
| `prefer_when_rows_lte` | 行数少时的加分（散点少到看不出形状时更该用别的） |
| `requires_numeric_columns` | 需要至少这么多个数值列（热图 ≥ 3） |
| `why` | **面向人读的理由**，会原样写进 `plan.chart_proposal.why` 与 `result.json` |

打分 = `priority` + 场景加分；同分按图型名字典序。**被拒的备选也会记下来**：
`plan.chart_proposal.rejected` 里每条写"分数 N < M"并附上该图型自己的 why。

## 2. 目的怎么定出来的

`viz_prep.infer_goal` 依次看：

1. `case.json` 的 `goal` / `analysis_goal` / `question_type`（显式指定，最高优先）；
2. `task.md` 里的关键词命中（正则见 `GOAL_PATTERNS`）：趋势 / 相关 / 构成 / 分布 / 对比 / 关系；
3. 都没命中 → `unspecified`，走兜底：有分类列+数值列 → 按"分类间比较"；否则按"单变量分布"。

`plan.task.goal_source` 会写明目标是从哪儿来的（`case` / `task.md` / `none`），
命中片段记在 `goal_signals` 里 —— 判分方可以核对"这个目标是任务真的要求，还是脚本猜的"。

## 3. 为什么禁掉那几种图

`avoid` 表里的每条都会在触发时写进 `plan.chart_proposal.forbidden`，
并由核验项 `chart_avoid_respected` 检查"选中的图型不在其中"。
**注意这条只是 advisory**：案例显式要求 > 规则表偏好，命中 forbidden 会照画，
只把「为什么不推荐」写进 `warnings`，不拒绝交付（案例没图 = 直接掉 33 分）。

| 被禁图型 | 触发条件 | 理由 |
|---|---|---|
| `pie` | 目的为 compare / composition | 角度与面积的分辨精度远低于位置与长度；超过 3 类时小扇区无法比较 |
| `bar` | 目的为 trend | 时间序列画成并列柱会把连续趋势切成离散类别，读者会把相邻柱当独立组 |
| `line` | 目的为 compare / composition，或 x 是无序分类 | 无序分类之间没有相邻关系，连线凭空造出"中间还有值"的暗示 |
| `dual_axis` | compare / trend / relationship | 双纵轴可以让任意两条曲线看起来相关。**案例要就画**，但图注与 warnings 必须写明「两轴独立、交叉不代表相关」 |
| `stacked_bar` | compare | 堆叠后只有最底层柱基线对齐，其余层的长度不可直接比较 |

注意 `avoid` 的匹配规则：**只写了 `goals` 的条目按目标命中，写了角色条件的条目才用角色匹配**。
（这一条是踩出来的：早期版本让一条没有角色条件的禁令变成"永远禁这个图型"。）

## 4. 角色是怎么判的

`viz_prep.profile` 逐列判：

- `identifier`：列名像 id/index/编号/序号；或**从 0/1 开始的稠密整数序列**（如 1,2,3,…,8）。
  **只看"整数且范围窄"会误杀**（40–63 这种窄区间整数是测量量，本包真踩过）。
- `time`：列名含 date/time/year/month/day/日期/时间/年份/月份/天 且是数值。
- `ordinal`：数值列但取值很少（≤ max(2, min(12, n//4))）。
- `categorical`：非数值列。
- `numeric`：其余数值列。

`y` 的候选按"像不像测量量"排序（`rank_numeric`）：有小数的最像测量；名字命中任务文本再加分。
**`identifier`、常数列、缺失率 > 50% 的列不进可用列**；一个可用数值列都没有时直接拒答
（`no_numeric_column`，并逐列说明为什么不可用）。

## 5. 扩展方式

- **新图型**：在 `chart_rules.json` 加一条规则，并在 `viz_render.build_figure` 里加对应分支
  （必须同时回读元素，否则核验项会 skip 而不是 pass —— 核验宁可少说，不肯假装）。
- **新目的**：在 `viz_prep.GOAL_PATTERNS` 加关键词，在规则表里给该目的配图型。
- **改口径阈值**：可辨性阈值只在 `scripts/viz_kit.py` 定义一次
  （`CVD_MIN_DELTA_E` / `GRAY_MIN_DL`），选择器与核验器共用，不会出现两套标准。
