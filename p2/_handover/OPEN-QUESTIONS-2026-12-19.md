# 开放问题核实日志（截止时间 / 额度窗口）

**日期**：2026-12-19（北京）
**性质**：只读核实；不提交、不花费额度。

## 1. 新截止时间

- **用户已明确告知**：原窗口 `2026-12-20 24:00` 延长一周（口头信息）。
- **平台回执可核实字段**：最近提交（`submit-ppt2-2026-12-17.log`、`submit-mda-2026-12-17-v2.log`）的 `contest_upload_quota.window_end = 2026-12-31T16:00:00Z`（北京时间 `2026-12-31 24:00`），`window_start = 2026-12-02T13:00:00Z`。这是平台额度窗口字段，不等于官方赛程公告。
- **本次尝试的官方来源检索**：
  - `GET https://play.bohrium.com/api/announcements?limit=100`（2026-12-19）：返回的公告中没有北京化工大学分站赛第二期截止时间/延长说明；
  - `GET https://play.bohrium.com/api/challenges/challenge-a0e888fa`：`roundEndAt/roundStartAt/roundId` 均为 `null`；
  - 站点页 `https://play.bohrium.com/station/buct/p2` 为 SPA 外壳，未直接暴露公告正文；
  - 公开 web 搜索未找到北京化工大学分站赛第二期截止延长的官方公告。
- **结论**：**官方公告未检索到**；目前可引用的仅 (a) 用户口头“延长一周”，(b) 平台回执 `window_end=2026-12-31T16:00:00Z`。按交接要求**不以推测替代公告**；在向组织方/平台确认前，不把任何新日期写成“官方截止”。

## 2. 额度窗口是否跨 1 月重置

- 平台回执字段：`policy = contest-rounds-v5-20261203-bohr-dec-5`，`limit=5`，`window_start=2026-12-02T13:00:00Z`，`window_end=2026-12-31T16:00:00Z`；当前 `used` 按平台已接收提交累计（12 月已交次数与 `bohrium/p2/_eval/ledger.json` 一致）。
- 是否存在“1 月重新给 5 次/题”的规则，平台回执/公告中**没有**字段或说明；无法从本地数据推出；**未向组织方确认**。
- **结论**：**未确认，不能假设会重置**；继续按当前 `ledger.json` 的 remaining 计（active 合计 19）；若将来看到 1 月窗口变化，必须以平台回执/组织方答复为准再改账本。
