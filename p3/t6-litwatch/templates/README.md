# templates/（示例模板与规则）

本目录提供可直接复制修改的模板与规则，**全部为示例/合成数据，不是官方题目材料，也不是正式案例结果**。

- `subscription.template.json`：订阅配置模板（主题、查询式、窗口/时区、来源、去重、提醒策略）；
- `dedupe_keys.md`：去重键优先级、归一化与合并/冲突规则表；
- `snapshot.sample.json`：上一快照/下一快照结构样本（含版本哈希与已投递提醒键）。

使用：按 `task.md` 与 `case.json` 填写真实值后写入 `/app/work/subscription.json`；不要修改 `/input` 原始材料。
