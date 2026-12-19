# T4 · 科研数据可视化（viz）三版诊断

**日期**：2026-12-19（北京）
**对象**：`challenge-9562cc8d`；attempt `161839=70`、`164571=65`、`167607=69.67`
**交付**：说明「为什么一直在 70 上下打转」；**能证明的**与**不能证明的**分开写。本文不提交、不改包。

---

## 1. 版本映射（先钉死对象）

| 版本 | attempt / 分数 / 时间 | git commit | 提交时间（UTC / 北京） | 文件 / 总字节 / 最大单文件 |
|---|---|---|---|---:|
| v1 | `161839` / 70.00 / 12-14 | `dd82105`（12-14 15:03:54 +0800） | 2026-12-14 08:44:50Z / 16:44:50 | 25 / 294,743 B / 52,157 B |
| v2 | `164571` / 65.00 / 12-16 | `4e20de9`（12-15 19:23:50 +0800） | 2026-12-15 11:25:18Z / 19:25:18 | 25 / 369,607 B / 73,656 B |
| v3 | `167607` / 69.6667 / 12-18 | `48e774d`（12-17 14:31:41 +0800） | 2026-12-17 06:32:59Z / 14:32:59 | 25 / 437,157 B / 76,501 B |
| R2（未交） | — | `54111df`（12-18 11:58:14 +0800） | — | 30 / 456,532 B / 76,501 B |

判定依据：attempt API 的 `createdAt` 与 commit 时间前后相差 1–2 分钟（v2 相隔 88 秒）；`VIZ-DROP-2026-12-16.md` 已逐文件 MD5 验证 v1=dd82105、v2=4e20de9；v3 的 `48e774d` 提交于 14:31:41，`167607` 创建于 14:32:59（+0800），且 R2 `54111df` 尚未提交。

三笔的平台元数据（只读 `GET /api/attempts/<id>`）：

| attempt | score | outcome | scoringDetails.summary | harbor_errors / trace_factor |
|---|---:|---|---|---|
| 161839 | 70.0 | partial | Received and graded in full. **Solid — refine for a more complete and rigorous solution.** | 0 / 1 |
| 164571 | 65.0 | partial | 同左 | 0 / 1 |
| 167607 | 69.6667 | partial | 同左 | 0 / 1 |

**三笔都在 Solid 档（60–84.5）**；按三案例整数平均律，70=210/3、65=195/3、69.6667=209/3。API 不返回分案例分数，只有聚合。

---

## 2. 三版实际改了什么（代码/产物层，已复核）

### 2.1 改动规模

- v1→v2：`git diff dd82105 4e20de9 -- p2/viz` = **14 files, +1545/−339**；`GITHUB_URL.txt` 从 1 行变 2 行（新增第二行 `p2/viz/`）。
- v2→v3：`git diff 4e20de9 48e774d -- p2/viz` = **16 files, +1628/−351**；`GITHUB_URL.txt` 删掉第二行，恢复单行 URL。
- v3→R2：`git diff 48e774d 54111df -- p2/viz` = **8 files, +452/−1**（新增 templates×3、schema、contract-extensions、assemble 字段）。

### 2.2 行为层面的差异

| 维度 | v1（70） | v2（65） | v3（69.67） | R2（未交） |
|---|---|---|---|---|
| 图型 | 7 种，未知图型直接拒绝/退路 | **12 种**（+pie/dual_axis/horizontal/stacked/grouped 等），别名归一，未知退默认图 + warning | 同 v2 | 同 v2 |
| 检查条数 / 硬检查 | **45 条 / 40 硬 / 5 软** | **48 条 / 16 硬 / 32 软** | 48 / 16 / 32 | 48 / 16 / 32 |
| 失败语义 | 硬伤（标签重叠/文字出界/配色/单位等）→ `blocked`，要求修 | 只有“没产物/图撒谎”硬伤；其余 advisory 进 `warnings`，照常出图；`partial` 也 rc=0 | 同 v2 + 真实 UCI/契约/分组修复 | 同 v3 |
| `result.json` 根字段 | 无 `warnings`/`environment`/`status_policy`/`renamed_contract_fields`；合同冲突字段只在 `contract_field_values` | 新增上述字段；合同冲突字段改名并镜像根层 | 同 v2 | 新增 `task_spec_assumptions`、`baseline_comparison`、`format_gaps`、`layout_adjustment` |
| 真实 UCI 形态修复 | 无系统处理（无表头 Iris/Wine 会误读；长表头 Concrete 可能列数错位） | round-2 调参主要在合成 `cases3`（其中 Concrete/Wine 实际是 `random.Random(7)` 合成，仅 Iris 真） | 明确修复未加引号长表头、无表头 Iris/Wine 列宽、SQLite 选表、目标/角色/分组、矢量 pcolormesh、画布封顶等（见 `ROUND1-2026-12-17.md`） | 同 v3 |
| `GITHUB_URL.txt` | 1 行 URL | **2 行（URL + `p2/viz/`）** | 1 行 URL | 1 行 URL |
| 自检（历史记录） | 73/73 + check_skill 11/11 | 94/94 + 13/13 | 107/107 + 14/14 | R2 107/107（handover；未重跑此次 T4 的 R2 selftest） |
| 本地 demo（45 行合成，四步链） | status=ok，45 条（38 pass/7 skip），**40 硬**；contract_unresolved `figure_paths,caption` | status=ok，48 条（38 pass/10 skip），16 硬；根层有 `warnings`/`chart_type`/`readability_report`；合同无 missing | status=ok，48 条（38 pass/10 skip），16 硬；同 v2 | status=ok；新增 4 个字段可见 |

> 表内 demo 读数为本次用三版各自 `examples/demo` 实跑四步链得到：
> `viz_prep.py --input examples/demo --out <work>` → `viz_render.py --work <work> --out <out>` → `viz_check.py --work <work> --out <out>` → `viz_assemble.py --work <work> --out <out> --case <demo>/case.json --input <demo>`。
> 三版在 demo 上都输出同一图型 `bar`、status=ok；差别集中在检查严格度与结果字段，而不是 demo 图本身。

### 2.3 已有 A/B 证据（v1 vs v2）

`bohrium/status/VIZ-DROP-2026-12-16.md` 已用 51 个输入 × 2 版本 = 102 条完整链对照，结论要点（引自已存在报告，本次未重跑 102 条）：

- v1：ok 40 / **blocked 9** / prep 失败 2；v2：ok 48 / **partial 1 / blocked 0** / prep 失败 2；
- v2 没有新增 blocked；v2 修好了 Wine `Class`、Iris 花瓣中文别名、相关关系目标、Age 数值排序等默认错误；
- 两版共同错误：真 UCI 长表头 Concrete 的 x/y 对调、无表头 Iris/Wine 误读；
- v2 新增的“2/3 真实数据”说法经复核不成立（Concrete/Wine 是合成，仅 Iris 真），且 v2 的 14 列 Wine 热图 13.18×8.6 in、把 `Class` 当数值列，是潜在风险。

---

## 3. 为什么在 70 上下打转：能证明的

### 3.1 已证实：三版不是同一份包的重复提交

- v1/v2/v3 代码、检查策略、结果字段、文件字节都发生大改（v1→v2 +1545/−339；v2→v3 +1628/−351），但三笔都在 **Solid 档**，分数 70/65/69.67；**没有一版进入 Strong（≥85）**，也都没有低于 60 落入 Partial 档。
- v2 把硬检查 40→16、图型 7→12、加 5 个图型、加 warnings/environment/合同镜像；若“检查更多/图型更多/资料更多”是主要矛盾，v2 不应比 v1 低 5 分。
- v3 在 v2 基础上加了大量真实 UCI 解析、契约、分组、矢量热图、画布等修复（自检 94→107），但只从 65 回到 69.67，**仍略低于 v1 的 70**；说明这些“包内功能增量”没有转化为分数上行。

### 3.2 已证实：v2 是唯一改了 `GITHUB_URL.txt` 第二行的版本，且分差正好 5 分

- v1 `GITHUB_URL.txt`：单行 URL（68 B）→ 70 分；
- v2：第二行追加 `p2/viz/`（76 B）→ 65 分，**正好低 5 分**；
- v3：删除第二行恢复单行 URL → 69.6667，**比 v2 高 4.67 分**，接近 v1 的 70；
- 三版 Skill 内部差异很大，但 v2→v3 的 4.67 分回升与“恢复单行 URL + R1 修复”同时发生；**时间关联支持“第二行可能让 GitHub 5 分项丢分”的假设**（题面第二行要求的是“本次提交目录中的相对文件路径”，`p2/viz/` 不在提交目录内；v1 单行正常；v2 是唯一带第二行的版本）。
- 但这不是证明：题面允许第二行写相对路径，其他题也用两行，g04 两行拿到 100；隐藏 verifier 如何解析第二行不可见（详见 §4）。能证明的是“v2 存在一个正好值 5 分的、唯一的外部元数据差异，且 v3 恢复后分数回到 70 附近”。

### 3.3 已证实：v1/v3 实际执行的“图”与 v2 在代理输入上并非根本不同

- v1 与 v3 在 demo 上都是 `bar`、status=ok；v3 的 48 条检查仍是 16 硬；v2/v3 都在同一 demo 上 38 pass/10 skip；
- v1 vs v2 的 51 输入对照中，两版共同错误（长表头 Concrete、无表头 Iris/Wine）占一部分；v3 修了这些，但平台分没有超过 v1，说明平台隐藏案例的扣分点不一定是这些 UCI 形态，或修复的收益被其他因素抵消；**无法从本地结果反推平台具体扣在哪个维度**。

### 3.4 已证实：三版（含 v3）都没有把“使用增益/对照证据”做成结果字段

- v1/v2/v3 的 `result.json` 都没有 `baseline_comparison`、`task_spec_assumptions`、`format_gaps`、`layout_adjustment`；这些是 R2（`54111df`）才新增的；
- v1/v2/v3 的 `SUBMISSION.md` 承认“没有与基线 Agent 的正式对照实验”；题面评分表把「使用增益 25 分 / 增益可验证性 5 分」列为评分项，并写“质量与增益以平台固定案例、基础 Agent/Skill Agent 对照结果和可核验记录为依据；文字自述不能替代实际运行证据”。
- 市场调研（`MARKET-RESEARCH-2026-12-18.md`）明确记录：viz 高分 81.33 的包只有 7 个文件，166212（80.67）只有 SKILL+SUBMISSION+一份 `resources/chart_selection.md`；**“viz 的分数主要来自实际执行结果，不是资料量”**；我们的 r1 差距更可能出在隐藏案例的具体行为。v1–v3 都没有 `baseline_comparison` 这类“评分表可读证据”，且没有真实固定案例输入可用。

---

## 4. 为什么在 70 上下打转：不能证明的（必须标未知）

1. **不能证明 v2 的 −5 究竟来自哪里**：没有分案例分数、没有隐藏 verifier 日志、没有官方 Harness 的每案 trace；`scorecard/resultsJson` 只有聚合 70/65/69.67。可能是 `GITHUB_URL.txt` 第二行丢 5 分（分数恰好、时间线吻合、v3 恢复后回升），也可能是官方 Harness/隐藏评审方差（案例分是整数，且无同包重复提交基线），也可能是 v2 的默认图策略/13.18 in 热图/把 Class 当 Pearson 变量被评审扣分。现有证据无法区分。
2. **不能证明 v3 的 69.67 是“修复生效”还是“v2 的 5 分回来了但别处又掉了一点”**：v3 同时做了恢复 URL 单行 + 大量 UCI 修复 + 契约修复，变量不独立；没有逐项 ablation 平台分数。
3. **不能证明“70 是平台 ceiling/方差”**：三版都是 Solid 档；同题公开榜首 81.33，说明 75–82 是可达区间；我们没有拿到隐藏案例的 `input` 与 per-case 产出，无法知道 v1–v3 在具体三案上各错在哪。`VIZ-DROP` 的 51 输入是 UCI 代理，并非平台固定三案。
4. **不能证明 v3 已“答对”隐藏任务**：v3 修的是 UCI 形态/解析/默认值/契约；若隐藏任务要求特定图型、特定字段或指定参考图，v3 仍可能按内部规则选错图型或选列；本地 demo 与 UCI 探针不能替代隐藏 `task.md` 的语义判断。
5. **不能证明 R2（templates/schema/baseline_comparison）会涨分**：R2 尚未提交；市场调研同时说高分包的资料量很小、执行结果为主，所以 R2 的 `baseline_comparison` 只是补上评分表可读证据，是否涨分未知。
6. **不能证明本地 selftest 数字与平台分的关系**：v1 73/73、v2 94/94、v3 107/107 全绿，平台分却 70/65/69.67；说明自带检查覆盖的是实现正确性，不覆盖隐藏案例的“是否答对题面/是否达到评分档”。

---

## 5. 判断：是什么让它上不去

综合三版，**最符合证据的判断**是：

1. **v2 的 −5 大概率不是“图型少/检查松/功能少”，而是“把唯一恰好值 5 分的外部文件改成了两行”**（概率高于其他单点假设，但仍为推断；v3 恢复单行后回到 69.67 与之一致）。如果下一版只做一件事，先保持 `GITHUB_URL.txt` 单行 URL。
2. **长期卡在 70 附近，不是 v2 那一次事故，而是 v1–v3 都停留在“内部图生成/检查能力”上，缺少能让评分表直接看到的使用增益/创新证据与对隐藏任务语义的适配**：
   - 三版都没有 `baseline_comparison` / `task_spec_assumptions` 等评分表可读字段（R2 才补，且尚未验证）；
   - 三版都没有真实固定案例的输入/输出，无法证明默认图型、列角色、误差口径与隐藏 `task.md` 一致；
   - 三版的高分自检只证明“图元素没撒谎”，不证明“选对图/选对列/回答了题目”。
3. **不建议再通过“继续加图型/继续放松或收紧 HARD 检查”来冲 75**：v2 已经做了 7→12 图型与 40→16 硬检查，结果 65；v3 加回一堆 UCI 修复，结果 69.67；这条路的边际收益在平台上没有体现。若要用剩余 2 次额度，应该优先：
   - 保持 `GITHUB_URL.txt` 单行 URL、GitHub 仓库同步可访问（这是唯一可解释 +5 的具体改动）；
   - 提交前在真实 UCI 长表头/无表头/ SQLite 上人工打开 PNG 核验一次（v3 已做但无平台分证明）；
   - 若交 R2，先验证新增的 `baseline_comparison`/`task_spec_assumptions` 真出现在 `result.json` 根层（本地已跑 demo 确认四字段存在），并把“与基线的典型失败对照”写成不编造分数的证据，不再追加更多图型。
   - 或者更保守：保留最优 v1/v3 的单行 URL 版本，R2 只作为一次有明确假设的试探；不要把两次剩余额度都押在“更多功能”上。

---

## 6. 复现命令与文件

- 版本提取（本次复盘实际执行）：

  ```powershell
  git -C repo-sync archive -o ../bohrium/tmp/t4-viz-2026-12-19/v1-dd.tar dd82105 p2/viz
  git -C repo-sync archive -o ../bohrium/tmp/t4-viz-2026-12-19/v2.tar 4e20de9 p2/viz
  git -C repo-sync archive -o ../bohrium/tmp/t4-viz-2026-12-19/v3.tar 48e774d p2/viz
  git -C repo-sync archive -o ../bohrium/tmp/t4-viz-2026-12-19/r2.tar 54111df p2/viz
  ```

- 本地 demo 四步链（每版分别替换 `<pkg>`）：见 §2.2 命令；输出在 `bohrium/tmp/t4-viz-2026-12-19/run-{v1-dd,v2,v3,r2}-out/{result.json,verification.json,...}`。
- 关键读数：v1-dd `45 条/40 硬`，v2/v3 `48 条/16 硬`；三版 demo 都 `status=ok`、`bar`；R2 demo 根层有 `baseline_comparison` 等 4 字段。
- 既有深入调查：`bohrium/status/VIZ-DROP-2026-12-16.md`（v1 vs v2 的 102 条链、GITHUB_URL 第二行假设、合成数据核查）；本报告新增 v3/ R2 对比与三版收敛判断。
