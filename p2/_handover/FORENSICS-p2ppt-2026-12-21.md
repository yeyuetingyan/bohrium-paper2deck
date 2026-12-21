# 论文转PPT（`ppt-c7b80f0d`）· 只读取证分析报告

**日期**：2026-12-21 15:18–15:35（北京）
**执行者**：子代理 `forensics-p2ppt`（只读取证分析员，非提交方）
**工作树**：`D:\肥鱼工作区\波尔比赛`　**交付包**：`bohrium\p2\p2ppt\`

## 0. 只读声明与取证方式

- **未修改任何交付包**（`bohrium\p2\p2ppt\` 全程零字节写入）；**未提交**（无 `playground submit`）；**未联网**、未调用任何玻尔平台写接口、**未花任何光子/额度**。
- **唯一写入**：本文件。**唯一实跑**：包内只读自检 `bohrium\p2\p2ppt\tests\selftest.py`（不花额度）。
- 全部命令带 `$env:PYTHONDONTWRITEBYTECODE='1'`；跑完复查 `__pycache__` 数 = **0**（`Get-ChildItem -Recurse -Directory -Filter '__pycache__' | Measure-Object` → 0）。
- 主要命令（工作区相对路径，先 `Set-Location 'D:\肥鱼工作区\波尔比赛'`）：

```powershell
D:\Python\python.exe -B bohrium\p2\p2ppt\tests\selftest.py            # 98/98, rc=0, 45.8s
Get-ChildItem -Force -Recurse -File bohrium\p2\p2ppt                 # 包体清点
git -C repo-sync log --oneline -- p2/p2ppt ; git -C repo-sync show --stat 54111df -- p2/p2ppt
# 只读解析本地 JSON（json / 结构 / 关键词扫描），未写任何脚本文件
```

---

## 1. 题面与评分口径

### 1.1 平台判分链路（外部 Harbor verifier，没有 per-维度分）

| 事实 | 读数原文 | 出处 |
|---|---|---|
| 评分后端 | `"strategy": "harbor_external_verifier"`、`"backend": "harbor"`、`"contract_status": "unknown"` | `bohrium\p2\_inputs\ppt-c7b80f0d\challenge.json:90-103` |
| 平台自己也没拿到本题提交合同 | `"formula_summary": "Scored by the external Harbor verifier. The platform has not received this challenge's submission contract; follow the challenge statement for what to submit."` | 同上 `:96` |
| 分档是分数的函数（无分项） | `_band_law`：`Partial credit 34.67–59.6667 / Solid 60.00–84.5 / Strong 85–100 / did not find 5` | `bohrium\p2\_eval\ledger.json:5` |
| 本题实测上限（一期） | `论文转PPT 的 Solid 档从 60 到 83 —— 而上限就是 83`（同一文档统计 Solid 1180 笔 60–83） | `bohrium\status\BAND-LAW-2026-12-16.md:29,41` |
| 榜单口径 | 榜单行显示该用户在该题的**最高分**，不是最近一次 | `ledger.json:4`（`_leaderboard_semantics`） |
| 平台侧只给聚合分 | 我们四笔的 `resultsJson` 只有 `harbor_errors/harbor_reward/harbor_score/harbor_status/score_percent/scored_by/trace_score/trace_score_engine` 八个键，**没有任何 per-case 分** | `bohrium\status\VIZ-DROP-2026-12-16.md:47`（同族的实测结论，本题同形，见 §4.1） |

> **⇒ 本题没有"逐维度分数"可读**。任何"某维度涨了几分"的判断都只能是**机制推断**，不是观测。

### 1.2 五维 + GitHub 附加（题面原文，满分 100 + 5）

| 维度 | 分值 | 评分点 | 考察内容（题面原文关键句，加粗为点名句） |
|---|---:|---|---|
| **实际效果** | 40 | 任务完成度 15 / 结果正确性 15 / 结果完整性 5 / 结果可核验性 5 | **「是否真正把一篇论文变成主线成立、页序可讲、可在目标模板中交付的学术 PPT，而不是把段落切块贴进页面。」**；**「页面上的数字、单位、方法名称、结论表述与论文是否一致，图表编号与正文引用是否对得上，是否存在把示意图当实验数据、把他人结果当本文结果。」**；**「论文主线必需页是否齐全，以及论文主线、页结构、图表引用、讲解逻辑、模板约束、导出渲染六类要素的覆盖程度。」**；**「每页内容能否回溯到论文的具体图、表、章节或页码，是否提供页级金标准、源文件与导出文件。」** |
| **使用增益** | 25 | 质量增益 15 / 效率增益 5 / 增益可验证性 5 | **「相同论文、相同模板、相同软件版本与页数上限下，加载成果后页级正确性、主线清晰度与版面合规是否稳定优于不加载的基础 Agent。」**；**「从拿到论文到形成可讲 PPT 的端到端耗时，以及人工修改页数是否下降。」**；**「是否通过同输入、同模板、同版本的公平对照证明质量或效率改善。」** |
| **创新增益** | 15 | 新增能力 5 / 方法改进 5 / 创新证据 5 | 「论文图表定位与页级引用、按模板占位符约束排版、讲解备注与页面内容分离生成」等基础方案不具备的能力；「是否带来实质改进，而非包装」；「相对已有方案（通用 PPT 生成工具、手工排版流程、其他课题产出）的边界与价值」 |
| **可靠体验** | 10 | 调用与易用性 3 / 运行稳定性 4 / 异常处理 3 | 「Agent 是否能被正确触发，用户是否能按说明用一篇论文跑出可打开、可编辑的 PPT」；「不同论文类型、不同模板和重复运行下，能否持续产出可打开、不崩版、可编辑的成果」；**「对图表无法提取、公式为图片、PDF 加密、模板占位符不足、字体缺失、页数超限等情况的识别与处置能力」** |
| **生态贡献** | 10 | 文档完整性 3 / 资源可复用性 4 / 分享推广价值 3 | 「使用说明、依赖、模板要求、示例、适用范围、限制和维护信息是否齐全」；资源（Skill 本体、模板、页级大纲模板、证据映射表、题集与金标准）能否被他人复用；是否沉淀可分享案例/方法/经验 |
| **GitHub 公开链接** | +5 | — | 「评审**无需登录**即可打开链接并找到本次提交的作品，得 5 分。缺交或经核实链接无效，本项得 0 分」 |

出处：`bohrium\p2\_inputs\ppt-c7b80f0d\task.md:37-51`；同表的长文书录另见 `bohrium\status\content-ppt-c7b80f0d.md:47`。

**三条承重原文**（`bohrium\status\P2PPT-CONTRACT-AND-RUBRIC-2026-12-16.md:68-70`，源自 `task.md:43-49`）：

1. 「评价是否真正把一篇论文变成主线成立、页序可讲、可在目标模板中交付的学术 PPT，而不是把段落切块贴进页面。」
2. 「质量与增益以平台固定案例、基础 Agent/Skill Agent 对照结果和可核验记录为依据；**文字自述不能替代实际运行证据**。」
3. 「本题作品的 GitHub 公开链接 …… 提交前请用未登录 GitHub 的浏览器窗口打开一次。」

### 1.3 运行合同与硬预算（题面 `# Runtime contract`，`task.md:94-104`）

| 项 | 原文要点 | 行 |
|---|---|---|
| 安装方式 | 评测方把 Skill 装到 `/skills/weekly-skill`，再用官方 DeepSeek Harness 跑每个固定原始案例 | `:95` |
| 输入 | `/input/case.json` 与 `task.md`；「PDF 解析收到的是真 PDF，没有预先提取好的答案层」「Read actual files instead of assuming source content from labels」 | `:97` |
| 产物 | 工作区 `/app/work`；最终产物 `/app/output`，含 `result.json`，**必须带全部 `output_contract` 字段 + `case_id`**，含 `status/sources/uncertainty/变更记录`；可编辑 Office/幻灯片产物**应配真实渲染的 PDF/PNG 预览** | `:97` |
| 禁止 | 编造缺失的软件状态或科学数据；不得编造基准分数 | `:40,99` |
| 执行预算 | **64 次模型请求 · 900 秒 · 每次回复 16384 token（含推理）** | `:42,99` |
| 用例 | 3 个案例，每个条件重复 3 次；服务故障另行挂起 | `:43,99` |
| 资源上限 | ≤50 个 UTF-8 文本文件 · 单文件 ≤500KB · 总计 ≤2MB · 无符号链接 | `:45,99` |
| 提交包内容 | 只收文本类文件；**不得含 pdf/docx/pptx 等二进制**；不得写账号凭证或 API Key | `task.md:90` |
| 根路径文件 | `GITHUB_URL.txt` 第一行写链接 | `task.md:80` |

⚠️ 本项目已核实过一条易错项：`p2ppt` 包里**没有 pptx/pdf 是对的**（那 4 个二进制文件是**运行期**产物，题面要求的是"Skill 资源"只收文本）——`P2PPT-CONTRACT-AND-RUBRIC-2026-12-16.md:18-23`。

### 1.4 我们包自己声明的 rubric 映射与硬/软门

- **自声明映射**：`bohrium\p2\p2ppt\references\scoring-map.md`（51 行），逐维度写「哪个产物/字段作证」，并注明「没有做过的检查不列」「GitHub 5 分不计入本包」「平台白板对照不假装有」。
- **硬门（降 `partial`/`failed` 的）**：`make_result.py:438-450` — 只有 `status=fail & severity=hard` 的 compliance 项，或主产物缺失（无 deck / 无 evidence_map）才降档；soft 只记 `compliance_checks`+`exceptions`，`status` 仍 `ok`。
- 硬门清单（实测代码位置）：`plan:notes_present`（`validate_plan.py:266-268`，默认 severity=hard）、`deck:notes_present`（`check_deck.py:263-267`）、`deck:text_fits_its_box`（`check_deck.py:243-250`，真字体度量时 hard）、`evidence` 五道（`evidence_check.py`）、`coverage:requirements_landed`（`make_result.py:407-414`）、`deck:figure_embedded`（`make_result.py:278-284`）、`render:pdf_exported` / `render:native_export`（`make_result.py:246-262`）、`workorder:items_resolved`（`make_result.py:330-338`）、`deck:starting_deck_page_mismatch`（`:309-316`）。
- 默认 severity 规则：`C.verdict()`「A check is hard unless severity says soft」（`common.py:526-536`）；`validate_plan.py:54` 与 `check_deck.py:148` 的 `add()` 默认 `severity="hard"`。

---

## 2. 我们现包的形状（实跑读数）

| 项 | 读数 | 取证 |
|---|---|---|
| 文件数 / 总字节 / 最大单文件 | **29 / 520,235 B / 77,296 B（`tests\selftest.py`）** | `Get-ChildItem -Force -Recurse -File bohrium\p2\p2ppt` 汇总 |
| 包体预检（本地 ↔ repo-sync 逐文件 MD5） | 一致，`0 diff`；无二进制 / 无 `__pycache__` / 无软链 / 全 UTF-8 文本 | `T3-SUBMISSION-PLAN-2026-12-19.md:37` |
| 自检 | **98/98 checks passed，rc=0，45.8s**（本报告作者本次实跑，`python -B tests/selftest.py`）；包内自报 `(package: 29 files, 508.0 KB, biggest 75.5 KB)` | 本次命令输出；`P7-RECHECK-2026-12-19.md:49`（作者此前读数 98/98 / 35.6s） |
| `__pycache__` | 跑完 = **0** | `Get-ChildItem -Recurse -Directory -Filter '__pycache__' \| Measure-Object` → 0 |
| `SKILL.md` 工作流步骤数 | Workflow 有 **8 个编号小节**：`0 零配置自检 / 1 读现场 / 2 抽取论文面 / 3 写计划 / 4 计划闸门 / 5 证据闸门 / 5b 覆盖闸门 / 6 构建+体检+导出+结果`；`run_all.py` 一条命令跑 **9 步** | `p2ppt\SKILL.md:30,41,56,78,93,105,128,150`；`README.md:51-52` |
| Validation 表 | 14 条（编号 1–14） | `SKILL.md:226-241` |
| Failure modes 表 | 24 行 | `SKILL.md:245-266` |
| 输出物清单 | `result.json` 根层 + `compliance_checks` + `exceptions` + `change_log`；另有 `coverage_report.json`（R2 新增） | `SKILL.md:270-288` |
| 脚本数 | 14（无独立结果核验器、无 JSON Schema 文件） | `README.md:69-70`；全包 grep `verify_output|schema_version` 命中 0 |
| 包根 | `GITHUB_URL.txt`(70 B) / `README.md` / `SKILL.md` / `SUBMISSION.md` / `examples/` / `references/` / `scripts/` / `templates/` / `tests/` | 文件清单 |

---

## 3. `170495`（75.0）那一版改了什么，以及"为什么没涨够"

### 3.1 分数账与版本边界（已核实，不推翻）

| attempt | 分数 | 版本 | 出处 |
|---|---:|---|---|
| `164066` | 58.6667 | 一期后返修前 | `ledger.json:107`；`BAND-LAW:58` |
| `166234` | 64.6667 | — | `ledger.json:108` |
| `167611` | **71.0**（+6.33） | **R1 = repo `48e774d`** | `ledger.json:109`；`ROUND1-2026-12-17.md:16`（bundle 110,106,597） |
| **`170495`** | **75.0**（+4.0，二期最好） | **R2 = repo `54111df` + P7 `569a230`** | `ledger.json:105,110`；`SUBMIT-R2-2026-12-19.md:14`（bundle 110,239,610 / sha `67f0a9a6…`） |
| 榜面 76.3333 | 来自**第一期** `123211`（11-29，period 外） | 榜取每题最高 ⇒ 榜面显示 76.33 | `ledger.json:4,104`；`P2-DAY0-RUNBOOK.md:20` |

### 3.2 精确改动（git diffstat，`repo-sync` 只读）

```
54111df  p2 R2: … coverage gate (p2ppt) …        （= R2，含 P7 前）
  p2/p2ppt/scripts/coverage_gate.py              | 811 ++++++++++  (新文件)
  p2/p2ppt/scripts/run_all.py                    |  42 ++
  p2/p2ppt/templates/result-slides.template.json | 128 ++++        (新文件)
  p2/p2ppt/tests/selftest.py                     |  77 ++
  p2/p2ppt/{README.md,SKILL.md,SUBMISSION.md,examples/expected_outputs.md,references/scoring-map.md}
  9 files changed, 1106 insertions(+), 16 deletions(-)

569a230  p2ppt: P7 missing coverage inputs -> unknown/soft, result root coverage report
  p2/p2ppt/scripts/coverage_gate.py              |  60 +++-
  p2/p2ppt/scripts/make_result.py                |  86 +++-
  p2/p2ppt/scripts/run_all.py                    |  17 +-
  p2/p2ppt/templates/result-slides.template.json |   5 +-
  p2/p2ppt/tests/selftest.py                     |  96 +++
  p2/p2ppt/{README.md,SKILL.md,SUBMISSION.md}
  8 files changed, 278 insertions(+), 33 deletions(-)
```

对照 `167611`（R1，`48e774d`）：R1 改的是 **`build_deck.py +615` / `common.py +258` / `plan_assist.py +693`（新）/ `workorder_run.py +612`（新）/ `run_all.py +141` / `make_result.py +158`** —— 即"**真的换了一条生成 deck 的路**"（起始稿件就地编辑、工单执行、模板自动发现、确定性骨架）；`ROUND1-2026-12-17.md:70-74` 与 `RETRO-2026-12-19.md:37` 记录了同一份改动清单。

### 3.3 逐条命中判断（R2 + P7 的 4 组改动）

| # | 改动项 | 命中的 rubric 维度（我们自己的说法） | **实际是"平台产物变化"还是"本地更强"** | 判断依据 |
|---|---|---|---|---|
| R2-a | `scripts\coverage_gate.py`（811 行）+ `run_all.py` 接入 | 结果完整性 5 / 结果可核验性 5；创新增益「新增能力」 | **半真命中**：它新增了 `out/coverage_report.json` 一个**新的平台侧产物**，并把 `coverage_report` 写进 `result.json` **根层**（`make_result.py:368-436, 533`）。但**它一个字都改不到 deck/PDF** —— 评审第一眼看的是幻灯片本体 | `T3-SUBMISSION-PLAN:113`；`P7-RECHECK:11-37` |
| R2-b | `templates\result-slides.template.json`（128 行） | 生态贡献「资源可复用性 4」 | **本地更强**：全包 grep 只命中 `README.md:71` 与 `SUBMISSION.md:89`（都是说明文字），**没有任何脚本读它** —— 它不产生任何运行期字节 | grep `result-slides` 全包 3 命中 |
| R2-c | P7：未核/缺 map → `unknown/soft`、不降档（`coverage_gate.py:340-352`） | 可靠体验「运行稳定性 4 / 异常处理 3」 | **降风险，不是加分点**：它把"未核"从 hard 变 soft，只影响**我们自己**在输入缺失时的降档行为，不改变正常案例的开箱产物 | `P7-RECHECK:13-20` |
| R2-d | `tests\selftest.py +173`、文档同步 | — | **本地更强**（自检条数不算平台产物；`RETRO-2026-12-19.md:60` 已明写「自检数量增加没有防止掉分」） | 同上 |

**为什么 +4.0 而不是 +5～6**（三条假设，按可信度排序）：

1. **【高】** 这一轮的增量里，**只有 `coverage_report.json` 是新的真实产物**，其余是文档模板 + 自检；而 71.0→75.0 的正向改动**恰恰没有触碰幻灯片本体**。R1（+6.33）第一次真正改变了 deck 的生成路径，R2 只加了台账 ⇒ **边际收益递减符合"两类有效改动"（题面点名缺口 / 假失败边界）里"挂钩子"的那一半**。依据：R1 与 R2 的 diffstat 对比（§3.2）。
2. **【中】** 覆盖闸门带来的 `coverage_report` 只填了「结果完整性/可核验性」的那 5+5 分里的一小块；**40 分的「实际效果」与 25 分的「使用增益」完全没被这一轮碰到** —— 那 65 分是"看 deck 本体 + 看对照"的，不是看 JSON 台账的。依据：`task.md:43-44` 的评分点措辞。
3. **【中】** 同批判分噪声 ±1～2（本工作区 19 轮实测），+4.0 里有多少是真实收益无法区分。依据：`ledger.json:39,142`（"同一基线±小改动落点 73.3–74.7，≈±1 的判分噪声"）。

---

## 4. 榜上高分的公开信号（只读本地已有抓取件）

### 4.1 能拿到的字段：**没有分维分**

`bohrium\tmp\armbuild\peers\ppt-c7b80f0d-attempts.json`（本工作区抓取，50 条）里，**50/50 条的 `scorecard` 只含 4 个键**：

```
harbor_replay_executed / harbor_reward / harbor_score / trace_score
```

例（83 分那笔，`bohrium\tmp\armbuild\peers\attempt-73247.json`）：

```json
"resultsJson":   {"harbor_errors":0,"harbor_reward":0.83,"harbor_score":83.0,"harbor_status":"scored",
                  "score_percent":83.0,"scored_by":"playground-worker/harbor-lbg","trace_score":null,"trace_score_engine":null}
"scorecard":     {"harbor_replay_executed":1,"harbor_reward":0.83,"harbor_score":83.0,"trace_score":null}
"scoringDetails":{"gradable":true,"harbor_reward":0.83,"playground_score":83.0,"source":"harbor_worker",
                  "summary":"Received and graded in full. Solid — refine for a more complete and rigorous solution.",
                  "total_score":83.0,"trace_factor":1.0}
```

⇒ **`harbor_reward × 100 = score`，没有 bonus 字段，没有 per-case 分，也没有任何 rubric 维度分**。这与同族 `VIZ-DROP-2026-12-16.md:47,85` 的实测结论一致。

### 4.2 前 50 榜 + 包清单分析（`ppt-c7b80f0d-manifest-analysis.json`）

- **抓取截止时间**：该文件里最新 `createdAt = 2026-11-28T13:39:08+00:00` ⇒ **全部是第一期数据**，二期一笔都不在里面。这条限定了所有推断的适用范围。
- 榜首：`73247 = 83.0`（`SciMaster` / 作者「老鼠」）与 `74078 = 83.0`（`Codex` / `gpt-6.1-sol` / 作者 tatt）；≥80 仅 5 笔。
- 我们自己的旧笔也在表中：`117052 = 75.3333`（`DeepSeek Harness`/`deepseek-v4.1-flash`/`夜月听宴`，`createdAt 2026-11-28T00:19:57Z`，`scoringState.state=final`）。
- **`method` 字段**：49/50 条是 `"Playground CLI submission"`，1 条是 `"Organizer integration verification"` ⇒ **本题没有公开配方**（与 `MARKET-RESEARCH-2026-12-18.md:391-392` 的结论一致）。
- 三笔高分包的清单（`manifest-73247.json` / `-74078.json` / `-86395.json`）：

| attempt | 分 | harness/model | 文件数 | 交付的 artifact 名（原样） | 特征标签 |
|---|---:|---|---:|---|---|
| `73247` | 83 | SciMaster | 17 | `outputs/{METHOD.md,README.md,SKILL.md,examples/{README.md,case.json,paper.txt},scripts/{compliance_slides.py,coverage_gate.py,evidence.py,inventory.py,pptx_gen.py,result_slides.py,run_case.sh},templates/{deck.example.json,result-slides.template.json},tests/{selftest-report.json,selftest.py}}` | `skill=T readme=T method=T selftest=T examples=T templates=T scripts=T run_sh=T references=F github=F` |
| `74078` | 83 | Codex/gpt-6.1-sol | **5** | `outputs/submission/{SKILL.md,example-source.txt,example.json,interface.md,scripts/build_deck.py}` | `skill=T readme=F method=F selftest=F examples=F templates=F scripts=F github=F`；`wall_time_s=1689.4` |
| `86395` | 80 | dsh/deepseek-flash | **8** | `outputs/{GITHUB_URL.txt,SKILL.md,references/{result-contract.md,rubric-map.md,slide-blueprint.md},scripts/{assetkit.py,deckgen.py,ooxml_kit.py}}` | `skill=T readme=F references=T github=T run_sh=F` |

- ≥79.33 的 9 条里，特征占比：`skill 78%` / `readme 56%` / `scripts 56%` / `github 56%` / `examples 33%` / `templates 22%` / `selftest 11%`；artifact 数分布 `[0,0,5,7,8,14,17,25,30]`（两条 `n_artifacts=0` 是 bundle 读不到）。
  ⇒ **"文件多"不是高分条件**：17 文件 83 分、5 文件也 83 分、8 文件 80 分。与 `MARKET-RESEARCH-2026-12-18.md:136` 的读法一致（也见 `:64`「p2ppt 的 top 反而文件更少」）。
- 值得注意的是：`73247`（83）有 **`coverage_gate.py`** 与 **`templates/result-slides.template.json`** —— 名字与我们 R2 加的两个一模一样；`86395`（80）有 **`references/rubric-map.md`**（对应我们 `references/scoring-map.md`）。**这说明 R2 的选型方向有公开先例支撑**，但也说明"有这些文件"本身不是 83 与 75 的分界线（别人 83 的那笔同时还有 `compliance_slides.py`/`inventory.py`/`pptx_gen.py`/`result_slides.py` —— **全是"真改 deck"的脚本**）。

### 4.3 公开讨论里被点名的做法/事实

| 帖 | 时间 | 与本题有关的原文要点 |
|---|---|---|
| topic **212**（`bohrium\tmp\p2-trace\discuss-feed-2026-12-18-latest.json`，3 回复，tags `quota/support/organizer`） | 2026-12-16 | 「ppt-c7b80f0d 5 次有效出分已用满：152101=66.33、152492=5、152631=5、152979=5、153066=67.33。其中 152492/152631/152979 三次「5 分」同为 **`native_skill_loaded=false`** 的评测故障」 |
| topic **64**（`bohrium\status\feed.json`，tags `bohr-product/period3/evaluation_error`） | 2026-11-17 | 平台故障清单里把 PPT 三题（含 `ppt-c7b80f0d`）列为受害题 |
| topic **99/103/70/…** | 11–12 月 | 队列/重评类申诉，**无本题内容** |

**从 topic 212 能确证的两条机制**（原文措辞，非推断）：
1. 评分链路里存在 **`native_skill_loaded`** 这一项：**Skill 没被加载 ⇒ 只拿 GitHub 的 5 分**（其余 0）。⇒ ① `SKILL.md` 的 YAML frontmatter 必须能被平台当作原生 Skill 装载；② **"评测链路没跑起来"与"内容被扣分"是两码事**（这解释了历史上 5 分的笔）。
2. 该帖引用手册《Diagnose a Submission Without a Score》说明"评测前故障会释放配额坑位"——与 `ledger.json:3` 记的平台 429 原文「格式不匹配或评测异常未出分不扣次数」同义。

### 4.4 本题公开讨论的正文抓不到（证据缺失，明写）

`bohrium\tmp\armbuild\peers\ppt-c7b80f0d-topics.json` 有 96 个 topic 条目，但**逐条 `body` 全为空**（`nonempty body: 0`）；`bohrium\status\discuss-1126.json` 的 88 条里 `论文转PPT/c7b80f0d` 命中 **0**。⇒ **没有"公开讨论里被点名的具体做法"可引**，只能引 topic 212 的机制事实。

---

## 5. 改动候选清单（3–5 条，按"可被平台判到"排序）

> 判据采用本工作区 19 轮实测得出的规律（`NEXT-TASK.md:310`：「唯一被平台反复证明有效的两类：① 补『题面/rubric 点名的缺口』；② 【边界/输入健壮】」）与 `RETRO-2026-12-19.md:69-77` 的三格检查（产物变化 / 方向正确 / 不误伤旧版）。
> **以下均为候选与设计，不含任何已落地的改动**（本报告是只读取证）。

### C1（最高优先）· 保证"每一页都有承载信息的讲稿备注"，并把不存在的备注这一硬门变成"永不假失败"

- **① 命中维度**：实际效果·结果完整性 5（题面点名的**六类要素之一「讲解逻辑」**）；创新增益「讲解备注与页面内容分离生成」（`task.md:45` 明确把这项写成创新点）；可靠体验·运行稳定性 4（消除一条会误触发 `partial` 的硬门）。
- **② 改哪里（现有代码原文）**：
  - `bohrium\p2\p2ppt\scripts\validate_plan.py:266-268`
    ```python
    add("notes_present", not notes_missing,
        "every content slide has speaker notes" if not notes_missing
        else f"slides without notes: {notes_missing}")
    ```
    默认 `severity="hard"`（`validate_plan.py:54`）⇒ 计划里少一条 notes 就让 `run_all.py:178-189` 把 pipeline 降 `partial`。
  - `bohrium\p2\p2ppt\scripts\check_deck.py:263-267`（同样的 hard，`check_deck.py:148` 默认 hard）：
    ```python
    content = [s for s in per_slide[1:]] if len(per_slide) > 1 else per_slide
    no_notes = [s["slide"] for s in content if not s["has_notes"]]
    add("notes_present", not no_notes, ...)
    ```
  - `bohrium\p2\p2ppt\scripts\build_deck.py:1581-1584`（**只有计划给了才写**）：
    ```python
    notes = C.norm(layout.get("notes"))
    if notes:
        slide.notes_slide.notes_text_frame.text = notes
        track["notes_chars"] = round(C.cjk_len(notes), 1)
    ```
  - `bohrium\p2\p2ppt\scripts\plan_assist.py:253-260`（骨架备注是**固定套话**，"起不到提示作用"，正是题面点名的失败模式之一）：
    ```python
    def notes_for(role, label=""):
        """Draft notes: transition + emphasis + likely question; no digits, no echo."""
        role_word = {...}.get(role, "内容")
        extra = ("，页面上的定位标记给出了它的出处" if label else "")
        return ("过渡：这一页承接上一拍，落到论文的%s。强调：只陈述原文能支撑的内容%s；"
                "若被追问，先翻回论文对应页核对，不补充论文未报告的实验或数值。" % (role_word, extra))
    ```
- **③ 为什么这会改变平台能读到的产物（而不是只让本地自检更漂亮）**：改的是 **pptx 里的 notes 文本**（`presentation.pptx` → `notes_slide.notes_text_frame.text`）与 `result.json.notes_review`（`make_result.py:512-523` 的 `slides_with_notes` / `max_overlap_with_slide_text`）。具体做法：
  1. 在 `build_deck.py` 的 `if notes:` 前加兜底：当计划未给 notes 时，**用本页真实证据生成一条承载信息的备注**——「过渡：<上一页 claim 的落点，≤12 字>；强调：<本页 claim 里最易被追问的词>；补充证据：`<locator>（p.<page>）`，追问时翻回该处核对条件」。locator 与 page 取自 `layout` 本条 evidence（`build_deck.py:1251-1258` 已在算 `labels`），**不复制页面文字**。
  2. `plan_assist.notes_for` 用同一套"引用真实 locator + 页码 + 过渡"的模板替换固定套话（`plan_assist.py:286-360` 的三处调用点都在 `make_*_slide` 里，它们已经持有 `label`/`page`）。
  3. 两处 hard 门**保持 hard 不动**（正常路径必然通过，异常路径仍点名），另加一条 selftest 断言：注入"计划删掉某页 notes"后，deck 里该页仍有备注、`notes_present` 仍 pass、且 `notes_do_not_repeat_slide_text` 重叠率 ≤0.45。
- **④ 风险**：`check_deck.py:268-273` 的 `notes_not_repeating_slide`（阈值 0.45，hard）**可能被兜底备注踩到**——兜底文案必须只用"过渡/强调/locator+页码"，**不摘引已出现在页面上的句子/图注**（页面证据卡已经印了图注与引文）。缓解：selftest 里对兜底路径实测重叠率；若超阈，退化为只写 locator+页码+过渡。会不会伤 75.0 的成绩面：**不会**——只在"计划没给 notes"的页加文本，正常样例（9 页全部有 notes，`examples\sample_deck_plan.json` 实测）产物不变。会不会新增硬门：**不会**，反而消掉一条假失败。
- **⑤ 置信度**：**中高**。机制（hard 门 + 空备注）由代码逐行确证；"隐藏案例的计划会漏 notes"是推断（模型在 64 请求/900 秒下写计划，漏一页备注很现实），**未观测**。

### C2 · 给 `result.json` 补 `gain_evidence`（同输入/同模板/同版本的实测对照 + 端到端耗时）

- **① 命中维度**：**使用增益 25 分**——「增益可验证性 5」（`task.md:44` 第三条：**「是否通过同输入、同模板、同版本的公平对照证明质量或效率改善」**）+「效率增益 5」（**「从拿到论文到形成可讲 PPT 的端到端耗时」**）。这两项在本包**零字段**。
- **② 改哪里**：
  - 依据（本工作区的跨题结论，此前一直没落到 p2ppt）：`bohrium\status\MARKET-RESEARCH-2026-12-18.md:145` 原文
    > 「**`baseline_comparison` 结构化证据**：评分表专门有"使用增益—增益可验证性（5 分）"；把现有本地对照整理成 `result.json.baseline_comparison`（每项：典型失败、本 Skill 处理、证据路径；不虚构分数），比只在 README 里讲更可评。」
  - 现状（全包 grep 命中 0）：`result.json` 的根键只有 `case_id/status/generated_by/mainline/editable_source/export_artifact/evidence_map/coverage_report/content_map/notes_review/compliance_checks/exceptions/change_log/rerun/workorder/uncertainty/files/contract_report`（`make_result.py:525-547, 601-610`）；`run_all.py:39-43` 的每一步记录只写 `step/cmd/rc/stdout_tail/stderr_tail`，**没有秒数**；`SUBMISSION.md:204-208` 明写「**没有做平台对照，因此不写对照数字**」。
  - 建议落地：新增 `scripts\baseline_compare.py`（只读、确定性），用**同一份** `paper_model.json` + 同一 `deck_plan.json` + 同一模板，跑一条"基础 Agent 式"的对照路径（把每页 claim/bullets 原文段落按序贴进同一个模板、不挂证据、不嵌图、备注=页面文字），量同样的指标；再让 `run_all.py` 用 `time.perf_counter()` 记每步秒数、`make_result.py` 把两者写进根层：
    ```json
    "gain_evidence": {
      "same_input": true, "same_template": "<template sha256>", "same_build_parameters": "build_parameters.json",
      "quality": {"skill": {"overflowing_boxes":0,"figure_embedded_pages":"4/5","locators_visible":"18/18",
                            "notes_max_overlap":0.083,"hard_gates":{"citation_exists":"pass","number_provenance":"pass",
                            "unit_integrity":"pass","schematic_not_shown_as_data":"pass"}},
                  "baseline": {"overflowing_boxes":7,"figure_embedded_pages":"0/5","locators_visible":"0/18",
                               "notes_max_overlap":0.71,"phantom_citations":["图9","表3"]},
                  "evidence_files": ["out/check.json","out/evidence_report.json","out/baseline/check.json"]},
      "efficiency": {"steps":9,"one_command":"run_all.py","wall_time_s":{"paper_extract":0.4,"render_deck":8.3,"total":14.1},
                     "human_edits_required":["只审 deck_plan.json 与 plan_check.json 的 fail 项"]},
      "no_fabricated_scores": true
    }
    ```
  - 所有数字**必须来自本次真实运行**（对照路径的产物与哈希进 `out/baseline/`），**不写任何基准分数**（题面 `:40,99` 禁编造基准分）。
- **③ 为什么这会改变平台能读到的产物**：① `result.json` 根层多一个结构化块（评分器/评审可直接读）；② `out/baseline/` 多一份可复核的对照产物（真实文件 + sha256）；③ `pipeline.json` 多出每步耗时。这三样都是运行期字节，不是文档。
  **先例（相关≠因果，但同题族对照）**：`viz` R2 正是加了 `baseline_comparison`/`task_spec_assumptions`/`format_gaps`/`layout_adjustment` 四个根层字段（`MARKET-RESEARCH:177`），那一笔从 `167607=69.67` 涨到 `170496=75.33`（+5.33，`ledger.json:50`）。
- **④ 风险**：① 多跑一条对照链，**进 900 秒硬预算**（本地最长的一步是 `render_deck` 8.29s，`bohrium\tmp\keep_c7.txt`）；对照路径可只做"构建 + 溢出/重叠测量"，不渲染 PDF，约 +1～3 秒。② 有被评审当成"自吹"的可能 ⇒ 措辞必须写成**可复算的测量**并给 `evidence_files`，并保留"平台白板对照由平台生成，本包不假装有"这句（`references\scoring-map.md:50-51`）。③ 不新增任何 hard 门。
- **⑤ 置信度**：**中**。机理直指 15+5+5 分里的一整块，且同题族有先例；但"加了字段就涨分"在本题**没有任何观测支撑**（本题公开数据里没有分维、没有二期包对照）。

### C3 · 模板 / 起始稿件 / 图目录的"递归 + 命名兜底"发现（边界健壮）

- **① 命中维度**：实际效果·任务完成度 15（**「可在目标模板中交付」**）；可靠体验·异常处理 3（题面点名的「模板占位符不足 / 字体缺失」同类输入异常）。属"② 输入健壮"类。
- **② 改哪里**：
  - `bohrium\p2\p2ppt\scripts\common.py:88-106`（发现面是**平的**）：
    ```python
    DEFAULT_TEMPLATE_PATHS = ("/input/target-template.pptx", "/input/template.pptx", "/input/target_template.pptx")
    DEFAULT_STARTING_PATHS = ("/input/starting-deck.pptx", "/input/starting_deck.pptx", "/input/starting.pptx", "/input/base-deck.pptx")
    _LOCAL_TEMPLATE_NAMES = ("target-template.pptx", "template.pptx")
    _LOCAL_STARTING_NAMES = ("starting-deck.pptx", "starting_deck.pptx", "starting.pptx")
    DEFAULT_WORKORDER_PATHS = ("/input/artifacts/slide-workorder.json", "/input/slide-workorder.json", "/input/workorder.json")
    ```
  - `bohrium\p2\p2ppt\scripts\run_all.py:282-283`（**图目录只有显式传才用**）：
    ```python
    if args.figure_dir:
        cmd += ["--figure-dir", args.figure_dir]
    ```
  - 后果链（都在代码里可确证）：模板找不到 ⇒ `build_deck` 走内置 16:9，`template_used=false`（`build_deck.py:1602-1605`）⇒ `make_result.py:555-557` 写 `uncertainty`「no template was supplied or it was unusable」——**而模板其实被提供了，只是没找到**（假陈述）；图目录没传 ⇒ `find_source_image(None,...)` 返回 `none`（`build_deck.py:230-235`，有 PDF 裁图时退回 `pdf_crop`）⇒ 一个都贴不上时 `make_result.py:278-284` 的 `deck:figure_embedded` **hard → `partial`**。
  - 建议落地：① 在 `resolve_first` 之后加一层**有界递归**（`/input` 与 case 目录下深度 ≤2，glob `*.pptx`），命名打分：含 `template/target/master/blank/母版` 优先、**排除** `starting/base/deck-sample`；② 同样递归发现 `figures/`（`fig1.png`/`图1.png` 两类命名已在 `find_source_image` 里支持，`build_deck.py:240-264`）并自动填 `--figure-dir`；③ `build.json` 记 `template_source=recursive:<path>`，找不到仍如实写 `template_missing`。
- **③ 为什么这会改变平台产物**：模板从"没套用"变成"套用了"（pptx 的主题/版式/母版血缘真实改变，`check_deck.py:339-370` 的 `template_theme_preserved`/`template_layouts_preserved` 从 `not_applicable/pass` 变 `pass`）；图从"图未提供"变成**页面上真的嵌了原图**（`build_deck.py:1279-1333` 的整页大图版式 + 图注 + `来源：图N · p.X` 页脚）——这些都是判分第一眼能看到的字节变化，且 `template_used/template_source` 与 `image_lookup[].how` 都会跟着变。
- **④ 风险**：**选错文件**（把别人的起始稿件当模板、把作者自备样张当模板）。缓解：(a) 只在"命名候选与 `/input` 默认位全部落空"时才启用递归；(b) 评分排序 + 排除名单；(c) 打开后校验有 `slide_layouts` 且 ≥1 个；仍不确定时**按现口径如实降 `not_applicable`**，不假装套用。会不会伤现成绩：正常案例（本地夹具 `/input/figures` + `target-template.pptx`）路径不变 ⇒ 基线产物逐字节不变。会不会新增硬门：**不会**（发现层，不改 status 规则）。
- **⑤ 置信度**：**中**。"模板在非默认路径 / 素材在子目录"是**未观测的假设**；但这条改动是"多了几条发现路径"，不改既有语义，下行风险小。

### C4 · `deck:figure_embedded` 的 hard 判据收窄：只在"确有素材却没嵌"时硬，真裁不出图时记为 soft + uncertainty

- **① 命中维度**：可靠体验·运行稳定性 4 / 异常处理 3（题面点名「**图表无法提取**」）；结果正确性 15（不因提取失败而把整册判成"没做完"）。属"② 假失败边界"类。
- **② 改哪里**：`bohrium\p2\p2ppt\scripts\make_result.py:264-284`（原文）：
  ```python
  # ---- figure coverage: 图/表定位点没嵌上图，是**真实的洞**，不是"没查到"。
  fig_holes = []
  if build:
      for it in build.get("image_lookup") or []:
          if it.get("kind") not in ("figure", "table"): continue
          if it.get("image"): continue
          if it.get("how") == "native_table" or it.get("shown"): continue
          fig_holes.append(it)
  if fig_holes:
      compliance.append({"check": "deck:figure_embedded", "status": "fail", "severity": "hard", ...})
  ```
  真裁不出图的可确证来源：`paper_extract.py:521-545` 的 `crop_status ∈ {page_out_of_range, caption_bbox_missing, no_graphic_region, region_too_small}`；矢量/扫描 PDF、图注认不出、图表在别页时都会落在这里，并且 `paper_extract.py:554-560` 已在 `warnings` 写明 `figure_crop_incomplete`。`find_source_image` 也会返回 `how ∈ {not_found, none, section_none}`（`build_deck.py:217-284`）。
  ⇒ 建议：把 `fig_holes` 按 **`how`/`crop_status` 分档**——`how ∈ {exact_label, canonical_num, caption_slug, pdf_crop}` 而没嵌上 ⇒ 保持 hard（这是"我们该嵌却没嵌"）；`how ∈ {not_found, none}` 且 `crop_status ∈ {no_graphic_region, caption_bbox_missing, page_out_of_range, region_too_small}` ⇒ 记 **soft** + 在 `uncertainty` 写「图/表原图无法从 PDF 提取（<status>），页面已如实标『图未提供』，编号/图注/页码仍保留」。
- **③ 为什么这会改变平台产物**：`result.json` 的 `status` 在"图裁不出"的案例上从 `partial` 回到 `ok`（评审判'交付残缺'的几率下降），`compliance_checks` 的 severity 与 `uncertainty` 文本随之改变。**页面内容不变**（仍写「图未提供，仅保留编号与图注」，`build_deck.py:1515-1523`），所以不损失诚实性。
- **④ 风险**：**反向**——若某案例本该嵌图而我们没嵌，软判会让"图缺失"逃过降档。缓解：分档只看 `how`（是否真的存在候选素材）与 `crop_status`（是否有可裁区域），并把两类都逐条点名进 `compliance_checks`，只是 severity 不同；同时保留 `deck:figure_embedded` 在"有素材未嵌"时的 hard。会不会伤 75.0 的成绩面：正常样例 4 张图全嵌（`bohrium\tmp\keep_c7.txt`："C7-CLEAN 图 4 张全嵌；表1 无素材 -> 1 条 exception"）⇒ 硬判路径不变；只在"真裁不出"的案例上变软。
- **⑤ 置信度**：**中**。机制确证；但"隐藏案例会不会真裁不出图"未观测——这是"少掉一次冤枉 `partial`"的保险，不是已知能加分。

### C5 · 加一个"只读输出目录"的独立结果核验器（`scripts\verify_output.py` → `out\verification.json`）

- **① 命中维度**：实际效果·**结果可核验性 5**（「是否提供页级金标准、源文件与导出文件」）；生态贡献·资源可复用性 4（他人可独立复核）；与平台固定对照的"可核验记录"同向（`task.md:49`）。
- **② 改哪里**：本包现在**没有**这种入口——14 个脚本全部需要 plan/paper_model 等中间件（`README.md:69-70`）；对照本工作区的跨题建议 `MARKET-RESEARCH-2026-12-18.md:144` 原文：
  > 「**独立结果核验器**：很多 top 包有独立于主流程的 `check_result.py` / `verify.py` / `verify_figures.py` / `verify_stats.py` …建议各包统一暴露 `scripts/verify_output.py`（只读 `result.json` + 输出文件，逐项 PASS/FAIL，不依赖内存状态），这在"可核验性/可复现性"维度是直接加分项。」
  建议：新增 `scripts\verify_output.py`，入参只有 `--out <out dir>`：读 `result.json` / `evidence_map.json` / `coverage_report.json` / `presentation.pptx` / `presentation.pdf`，逐项复核（契约字段非空、`editable_source.sha256` 与文件一致、每条 evidence 的 locator 出现在对应页文本或 notes 里、PDF 页数 = pptx 页数、字体嵌入、溢出计数、备注覆盖率、`layout_fingerprint` 可复算），输出 `out/verification.json`（逐项 `pass/fail/unknown` + 复算值 + 文件 sha256），并让 `make_result.py` 把它镜像到根层 `independent_verification`；`run_all.py` 末尾自动调用（rc 独立，不改 status 规则）。
- **③ 为什么这会改变平台产物**：多一个**运行期产物** `verification.json` + `result.json` 根层字段；它是评审"不依赖作者自述、拿着输出目录就能复算"的直接入口（正是题面「文字自述不能替代实际运行证据」的对应物）。
- **④ 风险**：① 必须**只读**（不得重写产物、不得改 status，避免新增硬门）；② PDF 复核依赖渲染器，缺 PDF 时该组记 `unknown` 而非 `fail`；③ 与现有 `check_deck`/`evidence_check` 有重叠，要避免出现"两套口径互相打架"（做法：复用同一批阈值常量，声明 `metric_source`）。
- **⑤ 置信度**：**中低**。方向对（同题族 top 普遍有 `verify`/`check` 脚本），但**没有观测证明能加 5 分**；且它与 C1/C2 抢同一轮的时间预算，建议**只在 C1/C2 做完后**再考虑。

#### 也考虑过、本轮不建议做的（写明理由）

- **模板 placeholder 残留扫描 / JSON Schema / `plan.schema.json`**：同族 `ppt2`/`ppt` R2 已做并被"部分采纳"，但本题 top 里 `references 33%`、`templates 22%`（§4.2），收益不明；且有新增 hard 门的历史教训（`RETRO:54` 的 `ppt` R1 掉 3.33）。
- **每页页脚都写「来源：…」**（`build_deck.py:1545-1553` 现在只给**图页**写 `来源：图N · p.X`，非图页回落到 `deck.footer`/`deck.title`）：**优先级低**——非图页的可回溯性已由"证据定位"卡片（locator + `(p.X)` + 引文，`build_deck.py:1460-1502`）与要点上的 `〔图2〕/〔§引言〕` 标记承担，且 `check_deck.py:296-300` 的 `locator_visible_on_slide` 已在实测"每个定位都印在页上"。加页脚属于"本地更漂亮"，边际收益小、还会与 `workorder` 的 `set_footer`（`common.py:563-567`）抢同一个框。

---

## 6. 我验不了什么（明写边界）

1. **没有逐维度分数**：本题（与同族各题）平台只给 `harbor_reward×100` 一个总数；§5 里每一条"命中哪个维度"都是**按题面评分点的措辞做的映射**，不是观测到的分数变化。
2. **没有隐藏案例的任何信息**：3 个固定案例的论文语言（中文/英文）、是否给模板、模板/图目录的**实际路径与命名**、是否给起始稿件/工单、页数上限，全部未知。C1/C3/C4 的"是否真的被踩到"因此**只能推断**。
3. **没跑过平台容器**：所有读数来自本机（Windows + WPS COM 真渲染）。平台是官方 DeepSeek Harness 装到 `/skills/weekly-skill` 的容器环境，**是否有 Office 渲染器、是否有 PyMuPDF/python-pptx、900 秒是否够用**我都没有复现；若容器缺渲染器，`render:native_export` 会 hard → `partial`（`make_result.py:258-262`），这条我**验不了**。
4. **对标数据是第一期**：§4.2 的 50 条 peer 抓取最新到 `2026-11-28`，二期一笔都不含；`73247` 的 83 分与我们的 75 分**不在同一个案例集/时期**，不能直接平移。
5. **高分包的"做法"读不到细节**：只有 `manifest`（文件名/格式/`expected_outputs`），**没有包内容**；`74078`（83，5 文件）的 `build_deck.py`、`86395`（80）的 `deadgen/ooxml_kit` 究竟做了什么，本地无副本可读 ⇒「5 文件也能 83」只能当"不要堆文件"的反证，不能当配方。
6. **公开讨论正文为零**：`ppt-c7b80f0d-topics.json` 96 条 `body` 全空（§4.4），本题**没有可引用的公开做法**；只有 topic 212 给的 `native_skill_loaded=false ⇒ 5 分` 这一条机制事实（它是**别人的** 5 分笔，不是我们的）。
7. **`170495=75.0` 的 +4.0 无法拆解**：无 per-case 分、无 verifier 日志；§3.3 的三条解释是**机制推断**，其中第 1 条（"只加了台账没动 deck"）依据最强（diffstat 可核），第 3 条（判分噪声 ±1～2）依据是工作区 19 轮的统计，**不是本题实验**。
8. **本报告没有验证任何候选的正确性**：C1–C5 全部**未改一行代码、未跑 before/after**；它们的效果、时间预算与回归风险都需要下一轮真正落地后按 `RETRO-2026-12-19.md:71-77` 的三格检查（产物变化 / 方向正确 / 旧版 ok 样例零降级）+ 包内 `tests\selftest.py` 逐条实测。
