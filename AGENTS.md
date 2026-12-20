# 工作区约定（AGENTS.md）

本文件约束在本工作区（**`D:\肥鱼工作区\波尔比赛`**）内运行的 agent。核心原则：**玻尔光子是真实计费资产，按次消耗，不可撤销。**

## 🏆 我们在打哪个赛（2026-12-16 用户重申，优先于一切旧记录）

**分站赛 · 第二期**（北京化工大学分站），窗口 **2026-12-14 00:00 – 12-20 24:00**，
成绩 **12-21 – 12-25** 公布。站点 `https://play.bohrium.com/station/buct/p2`。

> ⚠️ **不是 12 月赛**。关于 12 月赛的奖池（优秀作品奖按件评、挑战达标奖）**对我们无效**。

**奖池**：最终榜单由平台方抓取北京化工大学的账号排序。

| 档位 | 奖励 |
|---|---:|
| 总榜 前 2 名 | 1000 |
| 总榜 前 10 名 | 500 |
| 总榜 前 30 名 | 100 |
| **单题 前 5 名** | 额外 100（共十道单题，独立奖池） |

**目标不变**：十题铺满，**每题瞄 75、冲 85**。
用户原话：「以目前你能抓到的二期的分数榜单为标准要求自己是很合理的，因为在这里『求其上者得其中』。」
⇒ **不许因为「某题实测天花板只有 83」就给目标降档。**

详见 `bohrium\status\P2-PRIZEPOOL-2026-12-16.md` 与 `P2-GOAL-2026-12-13.md`。

## 📁 目录约定（2026-12-14 用户要求，硬规则）

**所有玻尔竞赛相关文件一律放进 `D:\肥鱼工作区\波尔比赛`，以后产生的新文件也放这里。**

| 内容 | 位置（相对本工作区） |
|---|---|
| 竞赛工作树（包、题库、脚本、状态） | `bohrium\` |
| 二期四个包 + 盲验工作区 | `bohrium\p2\` |
| 状态与报告 | `bohrium\status\` |
| 临时/中间产物 | `bohrium\tmp\`（**别堆在根目录**） |
| 已推 GitHub 的仓库工作副本 | `repo-sync\`（远端 `yeyuetingyan/bohrium-paper2deck`） |
| 辅助工具脚本 | `tools\` |

**历次盲验的工作区**（都在 `bohrium\p2\` 下，命名 `_verify-<包>`）：

| 目录 | 用途 |
|---|---|
| `_verify-dc` | dataclean 包三轮独立验收（含负向注入 `neg_*` 与变异测试子目录） |
| `_verify-stats-r1` / `-r2` / `-r3` | stats 包三轮独立验收（含 `mut*` 变异测试） |
| `_verify-ppt` | PPT 包十一轮盲审（`package\` 是被审副本，`verify\` 是原始输出） |
| `_verify-viz` | viz 包盲审 |

> 这四个（原 `D:\肥鱼工作区\verify`、`verify2`、`verify3`、`verify-dc`）已于 2026-12-14
> 并入此处。它们是**验收工作区**（副本 + 注入用例 + 变异测试），不是交付物；
> 报告在 `bohrium\status\`。


- 旧的 `D:\波尔工作区` **已不存在**；旧的 `D:\肥鱼工作区\bohr` 已于 2026-12-14 并入本工作区后删除。
- 会话的工作目录是 `D:\肥鱼工作区`（上层），**但竞赛产物一律落到上面这张表里的位置**，不要落在 `D:\肥鱼工作区` 根目录。
- 平台作业里的 `/app`、`/input`、`/output` 是容器内路径，与本机路径无关；本机对应物放在 `bohrium\p2\` 下。

### 改名后的收尾（2026-12-14 已做）

- 代码与配置里的旧路径已批量改到新路径（117 个 `.py/.mjs/.js/.ps1` 文件，
  脚本 `bohrium\tmp\_fix_old_paths.py` 可复跑，干跑/`--apply` 两态）。
- **有意不改**：`repo-sync\`（已发布内容的副本，dataclean/stats 按它的字节交过平台、
  viz 按它推过 GitHub —— 为让本地脚本跑通去改它，会让仓库产物与平台记录的 sha 对不上）；
  以及历代记录与散文（`.md/.txt/.jsonl/.log`，里面的旧路径是**历史事实**，改了就是篡改）。
- repo-sync 里的旧路径若将来挡住某条脚本，**改脚本侧**，不要改仓库侧。

### 本机两条环境坑（接手的人会踩）

1. **pwsh 传含中文的绝对路径参数会乱码** —— 会话的工作目录本身是中文路径
   （`D:\肥鱼工作区` 与 `D:\肥鱼工作区\波尔比赛`），直接拼进命令行的绝对路径
   可能被编码破坏，表现为"文件明明在却报不存在"。稳妥做法：先
   `Set-Location` 到工作树，再用**相对路径**调脚本。
2. **Python 一律用 `D:\Python\python.exe`**，并且设 `PYTHONDONTWRITEBYTECODE=1`
   —— 包目录里出现 `__pycache__` 会让平台预检整单失败。



## 账号与计费事实

- 账号：玻尔 user 4762787，组织 4755535（即操作者本人账号，机构登录 BUCT）。
- 当前余额（2026-11-25 20:30 快照）：光子 **113,871**；现金余额 **0.00 CNY**。
- 余额会变，引用前现查：`bohr billing photon -o json`（免费接口）。
- CLI：`bohr` 2.9.56，**无需登录即可用**。PATH 位于 `C:\Users\Lenovo\AppData\Roaming\npm`。
- 凭据隔离：agent 一律使用 CLI profile **`dsh`**（专用 AK，id 112473）。桌面客户端的 AK（id 110738，`shrimp-agent-sandbox`）不归 agent 使用，不要读取 `document-credentials.json`。
- 若 shell 报"找不到 bohr"，直接用绝对路径：`C:\Users\Lenovo\AppData\Roaming\npm\bohr.cmd`（PowerShell 里用 `cmd /c` 包一层，或改调 `bohr.exe`）。
- 调用前确认 active profile：`bohr profile list -o json` 应显示 `active: dsh`；不确定时显式加 `--profile dsh`。

## 计费单价（`bohr billing pricing`）

| 能力 | 命令 | 单价 |
|---|---|---|
| 论文检索（普通） | `bohr paper search <q>` | 5 光子 / 次 |
| 论文检索（加强） | `bohr paper search <q> --type 1` | 10 光子 / 次 |
| PDF 解析 | `bohr pdf parse` | 5 光子 / 页 |
| 科学百科 | `bohr wiki` | 前 1000 次免费，之后 1–2 光子 / 次 |
| LKM 查询 | `bohr lkm search` 等 | 前 1000 次免费，之后 5 光子 / 次 |
| AI 小导师 | `bohr agents mentor` | 200 光子 / 次 |
| 机时（job / node / sandbox） | `bohr job` 等 | 走现金余额，**当前为 0，必然失败** |
| SciMaster 论文智能体 | `bohr agents scimaster` | **另行计费，不扣光子** |

免费接口：`bohr billing *`、`bohr version`、`bohr auth status`、`bohr config list`、`bohr doctor`。

## 硬性规则

1. **可计费调用前先报价**：说明将执行什么、预计花多少光子。单次 ≥50 光子或一批 ≥5 次调用，先取得用户明确同意。
2. **不要执行 `bohr job` / `bohr node` / `bohr sandbox`**：现金余额为 0，只会失败；若用户要求跑算力，先让其充值。
3. **不要把 SciMaster 当作"用光子"的通道**：它不走光子池，走单独计费。要用光子就调检索、解析、百科、LKM 这几类。
4. **不要泄露密钥**：不执行 `bohr auth token`，不把 AK 写入任何文件、日志、提交信息或命令回显；需要传参时用环境变量。
5. **先小样本**：批量前先 `--size 3` 试一条，确认结果形态与计费符合预期再放量。
6. **失败不重试超过 1 次**：401 走 `bohr auth status` 排查；429 停止并报告，不要连打。
7. **产物落盘**：检索结果、解析文本等写入本工作区 `bohrium/` 目录，不要散落在根目录。

## Playground 提交纪律（2026-12-15 起）

- CLI：`C:\Users\Lenovo\AppData\Roaming\npm\playground.cmd`（0.1.61），token 在
  `C:\Users\Lenovo\.playground\token.txt`（最后一行非注释）。
- 提交命令：`playground submit --challenge-id <id> --outputs <包目录> --trace <轨迹jsonl>
  --model deepseek-v4.1-flash --harness "DeepSeek Harness"`。
- **上限 5 次施于「被评分次数」**，不是提交次数（`status\QUOTA-CAP-PROBE-2026-12-15.md`）。
- **交前过三关**：本地全量自检 `rc=0` → 贴近真实结构的夹具跑通 → 包体预检
  （≤50 文件 / ≤500KB 单文件 / ≤2MB / 纯文本 / 无 `__pycache__`）。任何一关不过，不交。
- **重交前必须问**「这一版比出分那版强在哪，且是可被评分的强」。
- 提交前先看 `bohrium\status\SUBMIT-HOLDS.md`（哪些题被冻结不许交）。

## 常用命令

```powershell
bohr billing photon -o json                 # 查光子余额（免费）
bohr billing pricing --resource paper -o json
bohr paper search "perovskite stability" --size 10 --year-from 2022
bohr pdf parse <file>                       # 5 光子/页
```

## 已知异常（待用户核对）

2026-11-25 19:20–19:36 期间，余额由 **114,291** 降至 **114,133**（-158 光子），但 24 小时流水里只有 1 条记录：19:28:35、5 光子、"OpenAPI-论文引擎-关键词搜索"。即**流水与余额口径不一致**，存在无法归因的消耗。

处理方式：发现余额在无调用情况下持续下降时，立即停止可计费操作并向用户报告，不要自行"补跑"或猜测原因；把时间点和余额记下来交给用户在网页账单核对。

## 交付纪律：每轮必须自己开子代理盲验（2026-12-20 用户要求）

**背景**：平台的光子只能在玻尔侧花；我们这边的算力另一套。所以**每一轮交付都要在玻尔侧把算力用起来**，
同时给"作者自检"再加一层独立约束。

**硬规则（每一轮改包都必须做到）**

1. 改包与自检完成后，**另开一个子代理**（独立会话）做盲验。它**不许**接受作者的口径与结论：
   - 从零跑一遍自检（rc + 断言数）、自己数一遍包体（文件数 / 总字节 / 最大单文件 / `__pycache__`）
   - **自己造夹具**（禁止复用作者的功能夹具）跑"改动前 vs 改动后"，用产物字节/JSON 差异说话
   - 至少 1 次**负向注入 / 变异**：把关键台账或产物改坏，确认检查**指名抓到**，且**不新增硬门**
2. 盲验报告**由子代理自己写**、单独落盘：`bohrium\status\BLIND-<题目简称>-<日期>.md`。
   必须逐条写：我复现了什么 · 我**没**复现出什么 · 我造了什么夹具 · 我注入了什么 · **我验不了什么**。
3. **禁止**只写"与作者一致"；**对不上就是最有价值的产出**，必须明写。
4. 交付时同时给两份：作者报告 + 盲验报告。**三层结构 = 作者自检 → 子代理盲验 → lead 复核**；
   **提交权只在 lead**（见本文件"Playground 提交纪律"与 `bohrium\status\NEXT-TASK.md` 的提交权限节）。
