# 当前指令（唯一入口）· 2026-12-19 深夜 · **新打法**

**用户（2026-12-19 23:34）定的三条方向，优先于之前的任何排序：**

```
① 优先打【分数最低的题】—— 不看"离前 5 差几分"，先看"我们分最低"
② 全算力覆盖 —— 所有低分题都要推，不要省力气、不要只挑一道慢慢磨
③ 高分选手 / GitHub 上公开的经验，对低分题【是有效的】—— 要系统采过来逐条对照
```

**时间**：截止 **2026-12-27 00:00**。**硬约束**：🚫 不许自行提交（改完报读数，lead 复核后由 lead 或按 lead 指令交）；
S06 冻结 · G04 封存 · token 不落盘 · 包体预检 · 无 `__pycache__`。

---

## 1. 优先级（按我们的榜面分从低到高）

| 顺位 | 题 | 我们的榜面 | 次 | 对手最高 | 公开配方 |
|---|---|---:|---:|---:|---|
| **1** | 数据清洗 `challenge-a0e888fa` | **70.67** | 1 | 83 | ✅ **有**（见 §2） |
| **2** | 模板适配 `ppt-710fbc72` | **74.67** | 2 | 83 | ❌ 无（要从题面/rubric 自己挖） |
| **3** | 可视化 `challenge-9562cc8d` | **75.33** | 1 | 81.33 | ✅ **有**（见 §2） |
| **4** | 统计分析 `challenge-c0e1e220` | **75** | 2 | 80 | ❌ 无 |
| 5 | 学术PPT `ppt-6ad93034` | 76 | 1 | 83 | ❌ 无 |
| 6 | G01 系列图 `challenge-c6011c12` | 76.25 | 1 | 84.5 | ❌ 无 |
| 7 | 论文转PPT `ppt-c7b80f0d` | 76.33 | 1 | 83 | ❌ 无 |
| 8 | 多步Agent `agent-6aefb2fd` | **83** | 1 | 84 | — （已第 2 名，最后再碰） |

**注**：数据清洗 `171294`（R3 版）**已交、在排队**，出分前不要再动它的包体
（本地改动不影响已上传的那份，但**先看它的分再决定下一版改什么**，免得白改）。

---

## 2. 我采到的高分选手公开配方（**原文照抄，来自平台公开 `method` 字段**）

### 2.1 数据清洗（对手 83 / 82.67 / 80 / 78.67 反复用同一串）

```
"v6.0.0: UTF-16 post-decode audit, zero-unit sentinel guard, order-invariant dedup,
 interval/pm affine safety, 57L SKILL"
```
另一份 79.67：
```
"v4.0.0: deterministic stdlib scientific cleaner with case-sensitive unit-column
 Decimal SI conversion, 5-state missing separation, leading-zero ID preservation,
 and non-blocking QC audit."
```
另一份 79：
```
"Round 2 …: streamlined SKILL.md, targeted edge-case guardrails, 100% unit tests pass,
 commit-locked GitHub."
```

**逐条对照我们（请在报告里补一张表，每条写"我们做了没 / 证据 / 差在哪"）：**

| 对手能力项 | 我们 | 备注 |
|---|---|---|
| UTF-16 post-decode audit | R3 **已做**（`_decode` + 解码后审计） | X1/X2 |
| zero-unit sentinel guard | R3 **已做**（`clean_qc` 空单位不再判违规） | X5 |
| **order-invariant dedup** | ？ | 我们的重复只见候选；**"顺序无关"这点要自己验：同一批数据打乱行序，重复判定与产物是否一致** |
| **interval/pm affine safety** | ？ | 我们把 ±/区间留 pending 不取中值；**"affine"指单位换算时对区间/± 做正确变换（不是简单按点值缩放）** —— 查我们的单位换算对区间值做了什么 |
| **5-state missing separation** | ？ | 缺失分五态（缺失/哨兵/无效/待裁决/真实零…），查我们的 `value_status` 有几种、与对手差在哪 |
| case-sensitive unit-column Decimal SI conversion | ？ | 大小写敏感 + Decimal 精确换算，查我们用 float 还是 Decimal |
| leading-zero ID preservation | R3 探针 `leading_zero_id` **已 ok** | — |
| non-blocking QC audit | R3 方向一致（QC 不阻断） | — |
| **57L SKILL** | ⚠️ 我们的 `SKILL.md` 约 **22 KB** | **只作观察，不许直接砍**：先做对照实验（同改动、两版 SKILL）再定 |

### 2.2 可视化（对手 80–80.67）

```
"publication 300-DPI PNG/PDF/SVG, dense empty-cell & real-zero tracking,
 WCAG/CVD Okabe-Ito & exact-N provenance"
```
**对照项**：① 是否产出 **300-DPI 的 PNG/PDF/SVG** 三种出版级格式；② **空单元格 vs 真实零**是否分开记；
③ 配色是否过 **WCAG/CVD（Okabe-Ito 色板）**；④ 每个统计量是否带 **exact-N 溯源**。

### 2.3 没有公开配方的四道（要靠自己挖）
`模板适配` · `统计分析` · `学术PPT` · `G01` · `论文转PPT` —— 对手 `method` 全是
"Playground CLI submission"，没有泄露。**这几道按老办法：题面/rubric 逐条对照 + 自己的探针矩阵。**

---

## 3. 每题都要走的四步（一步都不能跳）

```
① 采经验：把 §2 配方（或自己挖的对手线索）逐条对照当前包 → "我们有/我们没有/差在哪"表
② 找缺口：题面 challenge-*.md 的每个评分维度、每条必须满足项 → 逐条标已满足/部分/未落地
③ 改：只改【会改变平台实际产出】的东西（产物文件/字段/状态/数值）；
     每包限 2–3 处有证据的改动；**不许新增能把旧 ok 案例打死的硬门槛**（这类我们栽过三次）
④ 报读数：自检 rc=0（附新增断言名）· 包体预检 · repo-sync 一致+推 GitHub ·
     干跑 --dry-run（rc + bundle_bytes + sha256）· 正常样例前后逐字节相同 · 一句"比上一版强在哪"
```

**交付**：每题一份 `bohrium\status\<题>-R4-2026-12-19.md`（或按顺位命名 R3/R4），
证据落 `bohrium\tmp\<题>-r4-2026-12-19\`，推 `repo-sync/p2/_handover/`。

**并行**：用户要"全算力覆盖"—— **可以同时推进多道题**（各自独立推进、各自留三块证据），
但**每题改完立刻报读数**，不要攒到最后一起报、更不要自己交。

---

## 4. 我（lead）会怎么验

| 验什么 | 怎么验 |
|---|---|
| 自检 | 我自己重跑 `tests/selftest.py` / `scripts/selftest.py` |
| 包体 | 我自己数文件/字节/查 `__pycache__` |
| 正常样例没被改坏 | 我跑基线副本 vs 新版，**核心产物哈希必须逐个相同** |
| 改动真能改产物 | 我按你说的触发条件**自己构造夹具跑 before/after** |
| 配方对照表 | 我抽几条，按你给的证据复算 |
| 有没有偷交 | 我拉平台 12 月 attempt 列表 |
| 结论口径 | 有没有把"防边界事故"写成"提分"；没验证的有没有老实标「未验证」 |
