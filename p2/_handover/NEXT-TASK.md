# 当前指令（唯一入口）· 2026-12-19 深夜 · **新打法**

## ★ 今日排期（2026-12-20 · 进行中）

**状态：① 数据清洗 R4 `#171787` = **72.0**（与 R3 持平，`used=5/5` 用尽）**
**② 模板适配 → `#172245` = **73.3333**（12-20 15:26 出分）⇒ **比 170501 的 74.6667 掉 1.3333**；used 4/5，剩 **1**（见下方 ②b）**
**③ 可视化 → `#172611` 已于 18:00 由 lead 提交（lead 四步复核通过，见 REVIEW-viz-R4-2026-12-20.md）；used 5/5 用尽；出分由 lead 盯**
**②b 模板适配 R4 → 【现在做这一题】**（最后一笔，见下方 ②b）
**④ 统计分析 → 排在 ②b 之后**

## ⛔ 提交权限已归 lead（2026-12-20 15:00 · 用户指示）

```
你（波尔侧 agent）：改包 + 自检 + 取证 + 写报告 —— **不要再运行 playground submit**
lead：复核 → 由 lead 提交 → lead 盯出分
例外：若某题额度已满/被冻结（S06），照样只写不交
```
（技术注：CLI 需要 `PLAYGROUND_TOKEN` 环境变量，取 `C:\Users\Lenovo\.playground\token.txt` 最后一行非注释；
本机 `~/.config/playground/credentials.env` 不存在，所以直接跑 CLI 会 401。这一条 lead 已摸清，你不用管。）

### ① 数据清洗（✅ 已验、已交）
```
自检 107/107 · 包体 30 文件 / 498,443 B · 正常样例逐字节不变
区间仿射（23.4 ± 0.5 % → 0.229/0.239）与顺序无关去重 lead 已复现
#171787 evaluating，等出分
```

### ② 模板适配 `ppt-710fbc72`（74.67，剩 2 次）← **复核通过，请交第 4 次**

**已交记录**：`161971`=66.67（12-14）→ `167609`=63.33（R1，被误杀）→ `170501`=74.67（12-19，修掉 P1/P1b/P3/P4 + P5 后）
**对手**：北化最高 **76.67**、全站最高 **83**；`method` 全是 "Playground CLI submission" ⇒ **无公开配方**
（模型/harness 字段可见但无能力信息 —— 拿不到就跳过，**不要瞎猜**）

**照老四步走：**
```
1) 题面/rubric 逐条对照：`bohrium\p2\_inputs\ppt-710fbc72\{task.md, challenge.json, config.json}`
   → 每条必须满足项 / 每个评分维度列成表 → 逐条标 已满足 / 部分满足 / 未落地，每条给证据（文件:行 / 运行输出 / 自检阶段）
2) 旧账翻一遍：REGRESSION-dataclean-ppt-2026-12-19.md（P1/P1b/P2/P3/P4 的落点）、
   REVIEW-ADDENDUM-C-GROUP、P5/P6 回执、_verify-ppt 十一轮盲审 —— 标了"待办/未处理"的这次收掉
3) 看榜单：别人 76.67–83 比我们多什么（API 拿不到就跳过）
4) 提候选 → 落包：2–3 个候选（改哪行 / 为什么【可被评分】/ 预期 / 风险 / 成本），
   选 1–2 个最有把握的落地。只改会改变平台实际产物的东西；**不许新增能把旧 ok 案例打死的硬门槛**
```

**交付**：自检（9/9 阶段 rc=0，新增断言写明）· 包体预检 · repo-sync 一致+推 GitHub · 干跑 --dry-run（rc + bundle_bytes + sha256）· 正常样例 before/after（哈希逐个相同）· 一句"比 170501 强在哪且可被评分"
**报告**：`bohrium\status\ppt-R3-2026-12-20.md`；证据落 `bohrium\tmp\ppt-r3-2026-12-20\`；推 `repo-sync/p2/_handover/`
**✅ lead 复核结论（2026-12-20 13:13，老四步全过）**
```
1) 自检：lead 复跑 rc=0 / status=pass / 9 阶段全 passed / 15 条 R2 子检查全 passed
   两个新断言在场：in_place_font_fit_contract、render_pdf_root_target
2) 包体：30 文件 / 542,076 B（529.4 KiB）/ 最大单文件 77,732 B；.json/.md/.py/.txt；
   无 __pycache__/.pyc/符号链接、无 NUL（全纯文本）
3) 正常样例：5 个 JSON 逐文件 SHA256 相同且与报告一致；
   产物 output\presentation.pptx 55/55 ZIP 成员内容相同；
   并发对照外层 sha256 双方都 f244246edc016a0b…（与报告一致）
4) 改动真能改产物（lead 用基线包 ref-170501 vs 当前包、同一长文本夹具各跑一次）：
   基线 build rc=0 → check rc=1 status=fail
        "slide 2: 文本溢出 Title 1 need 2.74 > have 1.15; Content Placeholder 2 need 6.47 > have 4.85"
   当前 build rc=0 → check rc=0 status=pass，errors=[]
   产物字节：基线 slide2 无 sz 覆盖；当前 slide2 写入 sz="2800"（28pt）
   证据链：work\slot_plan_map.json → change_log.edited[1].changes[2..3]
        两条 kind=font_fit（Title 44→28pt / Content 32→28pt，fits=true）
```
**✅ 已交：`#172245`（2026-12-20 15:00:39 CST，lead 提交；`used 4/5`、`refused=false`；bundle 110,284,194 B /sha `df87e116…`）。
**⇒ 这一题到此停手（除非 lead 让你做第 5 笔）；现在直接开 ③。**
**上交时如实带上两条已知风险：a) 缩字号是可见改动（已录 before/after 与 ≥10pt 下限），
若隐藏案例要求"保留模板字号"，缩字号可能被扣；b) 只有隐藏案例真出现模板继承字号溢出时才有增益。**
**交完把 `attempt_id` + 包目录 + 轨迹写回，并通知 lead 复核读数（不要自己报分）。**

### ③ 可视化 · ④ 统计分析  ← 排在 ② 之后

**⭐ 额度探针**：数据清洗已 **5/5** ⇒ 窗口已开；**用户指示：等出分后再试**；试之前要 lead 再批（协议见文末附录）。
`refused=true` 零成本，`refused=false` 白捡一次。

### ③ 可视化 `challenge-9562cc8d`（75.33，**只剩 1 次**）← **已交 #172611（18:00，lead 复核通过）；停手**

**已交记录**：`161839`=70（12-14）→ `164571`=65 → `167607`=69.67 → `170496`=75.33（12-19 R2）⇒ **接下来这一笔就是最后一次**
**目标线（12-20 14:17 lead 拉的真实榜面）**：242 人有分；前 5 线 **80.33**（榜首 81.33 劉·北化 / 81 柳观一·北化 Codex+GPT-6）；
我们 75.33 @ **#85**；≥80 共 9 人、**≥85 是 0 人** ⇒ 这一笔要瞄 **80+**，不是 75。
（今天有人在动这道题：13:34 木子立 76.67、13:43 柳观一 81 —— 榜在涨，别按昨天的数定目标。）
**对手公开 `method` 原文**（80–80.67，我没能拿到更多）：
```
"publication 300-DPI PNG/PDF/SVG, dense empty-cell & real-zero tracking,
 WCAG/CVD Okabe-Ito & exact-N provenance"
```
**照老四步走**（同 ② 的格式：题面/rubric 逐条对照 · 旧账翻净 · 榜单（拿不到就跳过）· 提候选→落包）

**这一题的重点方向（从上面那条 method 反推，但你要自己核对题意与 rubric）**
```
① 300-DPI 三格式导出（PNG/PDF/SVG，出版级）
② 【空单元格】与【真实零】必须分开记录/绘制（dense 数据里的关键区分）
③ 可访问性：色盲友好（CVD-safe，Okabe-Ito 之类）+ 对比度；在多色系图里不能靠颜色单独编码
④ 精确 N 溯源（exact-N provenance）：每张图的样本量必须可回到源数据
⑤ 不许新增能把旧 ok 案例打死的硬门槛；只改会改变平台实际产物的东西
```
**因为只剩 1 次，改动必须"本机有证据 + 可被平台评分"**，不许赌概率；改动前把"这一版比 167607/170496 强在哪且可被评分"写清楚。

**lead 粗扫（12-20 15:34 · 仅供参考，以你自己的逐条对照为准）** —— 关键词扫描 `viz*/SKILL/references/tests`：
```
① 300-DPI 三格式      11 个文件命中（viz_check / viz_render / SKILL / SUBMISSION）→ 看起来【已有】
② 空单元格 vs 真实零  **0 命中**（empty-cell / real-zero / 空单元格 / 真实零）
   · 现有 missing 处理是"complete-case + 记账"（viz_assemble.py:640 `缺失 N 处；只做 complete-case 并记账`）
   · 即【缺失就丢弃并记账】，**没有把 0 与缺失在图上分开编码** ← 正是 80 分那串 method 点名的东西
③ WCAG/CVD            12 个文件命中（palette_select.py 22 处）                  → 看起来【已有】
④ exact-N/溯源        8 个文件命中（viz_assemble.py 15 处）                     → 看起来【已有】
⑤ 硬门槛              照旧：不许新增能把旧 ok 打死的门
⇒ 候选优先级建议：先把【② 空单元格 vs 真实零】三段打通 ——
  viz_prep（读入/清洗/统计：缺失与 0 分开记）→ viz_render（图上分开编码：缺失留白/断线/空心 vs 0 实心）
  → viz_check（一条可核验的检查 + 记账字段），再配一条新断言；其余四项若真有缺口再补。
```

**交付**：自检 rc=0（新增断言写明）· 包体预检 · repo-sync 一致 + 推 GitHub · `--dry-run`（rc + bundle_bytes + sha256）· 正常样例 before/after（逐字节相同）· 一句"强在哪且可被评分"
**报告**：`bohrium\status\viz-R4-2026-12-20.md`；证据 `bohrium\tmp\viz-r4-2026-12-20\`；推 `repo-sync/p2/_handover/`
**⚠️ 改完先报读数，等 lead 复核才交**（②的教训：本机证据再漂亮，也只有复核才算数）

### ②b 模板适配 `ppt-710fbc72` **R4 · 最后一笔** ← 排在 ③ 之后

**lead 的实测读数（先看这个再动手）**
```
#172245（R3）  harbor_reward = 0.73333333  → 73.3333
#170501（R2）  harbor_reward = 0.74666667  → 74.6667
两笔 execStatus=completed、harbor_replay_executed=1、trace_score=null（完全相同）
⇒ 掉分来自【被评分的那份产物/行为】，不是 trace、不是执行失败；但公开 API 拿不到逐维度明细
   （本账号 scorecard/scoring-log 无权限 rc=3，别去硬猜具体哪一条被扣）
榜面：我们仍 **74.67 @ #28**（榜取每题最好 ⇒ R3 没伤到榜面，但**额度少了 1**）
```
**这一笔怎么构造（照 R1 的成功经验，而不是 R3 的思路）**
```
R1 之所以 +11.33：它修的是【假失败】（P1/P1b/P3/P4/P5 —— 本不该 fail 的检查在 fail）
R3 之所以掉：它上的是【本地更强但平台没要求】的东西（有界缩字号 + 改渲染落盘路径）
⇒ 最后一笔 = 干净的基线 + 只上【假失败/假 not_applicable】这一类

1) 基线【回到 R2 树】：`bohrium\tmp\ppt-r3-2026-12-20\ref-170501\p2\ppt`
   （lead 已验：与 `repo-sync` 里 `0ba9dc8^`（R3 前最后推的树）**30/30 文件逐字节一致**）
   ⇒ 把 R3 的两处改动（`build_deck.py` 有界缩字号、`render_preview.py` 根 PDF/poppler 回退）**撤掉**
2) 只保留/新增【候选 C】两件（都是"本该 pass 却 fail / 本该 done 却 not_applicable"）：
   a. **非内容占位符豁免**：FOOTER / DATE / SLIDE_NUMBER 空位不再误触 `placeholder_filled`
      （`scripts/check_deck.py:270-283` 一带）
   b. **`set_footer` 写 layout/master**（页面无 FOOTER 位时按页新建或如实降级），
      让"整册页脚统一"在无 FOOTER 位的起始稿件上也能 `done`（`scripts/build_deck.py:1292-1315` 一带）
3) 本轮**允许正常样例输出改变**（行为变了就该变）；要求：
   · 逐条给出 before/after 差异（哪个 JSON 的哪个键、哪个检查从 fail→pass / not_applicable→done）
   · 证明**没有新增能把旧 ok 案例打成 fail 的门槛**（这条是硬条件，照旧）
```
**交付**：自检 rc=0（新断言写明）· 包体预检 · repo-sync 一致并推 GitHub · `--dry-run`（rc + bundle_bytes + sha256）· before/after 差异清单 · 一句"这一笔比 170501 强在哪且可被评分"
**报告**：`bohrium\status\ppt-R4-2026-12-20.md`；证据 `bohrium\tmp\ppt-r4-2026-12-20\`
**⛔ 不要自己交 —— 这是【最后一笔】，改完报读数，等 lead 复核后由 lead 提交。**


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

## 附录 · 额度"松一松"探针（2026-12-19 用户怀疑，**待验证假设**）

> 用户原话：「前几天波尔平台有波动，所以我怀疑可能额度会和第一期一样松一松，当然只是怀疑哈，
> 我们下周额度用完的时候可以尝试验证一下」
> **⚠️ 探针必须 lead 批准；不许自行触发。**

**背景证据（为什么这个怀疑站得住）**：一期官方文档写「每题上限 10 次、只有被评分才扣」，
而平台实测口径是「接收即占用、上限 5 次」—— **规则文本与执行口径本来就分歧过一次**。
另外榜上可见有人在同一题累计提交 **20–46 次**（跨期累计口径未知）。

**探针怎么做（严格、零浪费）**：
1. **触发点**：某题把**第 5 次**用掉（`used=5`）之后那一刻。
2. **动作**：拿**第 5 次那版的同一份字节**再交一次。**不许用垃圾包做探针** ——
   万一真被接受，它也得是一个我们自己认可的版本（榜单取历史最高，重交同样的包不会让分变差）。
3. **读三样**：`contest_upload_quota.refused` · `used` · `policy` + `window_start/window_end`。
4. **判读**：

| 结果 | 含义 | 代价 |
|---|---|---|
| `refused=true` | 额度紧，政策未变 | **零成本**（被拒，不产生 attempt） |
| `refused=false` | **松了 / 重置了** | 白捡一次；并把 `used` 真实值写回 ledger |

5. **留档**：`status/QUOTA-RELAX-PROBE-<日期>.md` + 更新 `ledger.json` 的 `_cap_semantics`。
6. **纪律**：**别把后续策略建立在"会松"的假设上** —— 先按 5 次/题规划，真松了算白捡。

## 附录 · 队列体检（2026-12-19 23:50 实测）

```
近 12 小时、八个题：新提交 84 笔 → 已出分 61 · 排队中 10 · 正在评 0
出分延迟：中位 1176 秒（≈19.6 分钟）· 最快 663 秒 · 最慢 1687 秒
排队中的 10 笔 scoringQueue 全是空的（无位次、无等待时长）
对比 12-16：排队位次 ~1087、等待中位 7.5h、最长 33h  ⇒ 现在快约 20–30 倍
⇒ 队列基本是空的。**不必再"攒着一起交"：改好就可以单笔交，反馈 ~20 分钟到手。**
```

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

## 附录 · 额度探针【已试 · 2026-12-20 11:15】

**结果：政策没有松。** 平台在提交那一刻直接拒：

```
HTTP 429 contest_quota_exceeded
"同账号所有已确认绑定Agent每题共用5次；本次未进入评测；
 12月赛（2026-12-02 21:00 至 2027-01-01 00:00）期间每题最多5次有效提交，
 格式不匹配或评测异常未出分不扣次数。"
quota_exceeded=true  max_submissions=5  used_submissions=5
attempt_id=171918  status=evaluation_failed
```

**白捡到三条原文级情报**：
1. **额度按【账号】跨 Agent 共享**（所有已确认绑定 Agent 每题共 5 次）
2. **窗口 2026-12-02 21:00 → 2027-01-01 00:00** ⇒ **延期到 12-27 不会重置额度**
3. **"格式不匹配或评测异常未出分不扣次数"** ⇒ **失败/未评分的提交免费**（平台再出故障不损失额度）

**成本：零。** used_submissions 仍为 5；榜面未动（我们仍 72 分 / 第 87 名）；
只多了一条不计入的 attempt 记录（#171918，state=failed）。

**⇒ 不再期待"松一松"。真实上限 = 每题 5 次·跨 Agent 共享·窗口到 12-31。**
