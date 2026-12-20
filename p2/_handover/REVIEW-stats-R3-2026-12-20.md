# lead 复核 · stats 统计分析 R3（`challenge-c0e1e220`）· 2026-12-20 20:06

被审：`bohrium\status\stats-R3-2026-12-20.md` + 包 `bohrium\p2\stats`。复核人：lead（本机独立复跑 + 手算对照）。
**结论：通过** → 已由 lead 提交（见 §5）。证据：`bohrium\tmp\_lead-stats-verify\`；脚本 `bohrium\tmp\_verify_stats_r3.py`、`_verify_stats_r3b.py`。

---

## 1. 包体 / 自检（我自己跑）

```
包体（我算）：30 文件 / **598,312 B** / 最大单文件 `tests/selftest.py` **116,583 B**（上限 500 KB）
             扩展名 .json/.md/.py/.txt；无 NUL、无 __pycache__、无 .pyc、无符号链接
             与 repo-sync/p2/stats **30/30 SHA-256 相同，差异 0**（GitHub push `88d6c05`）
自检（我跑）：`tests/selftest.py --json ...` ⇒ **rc=0，{"total":125,"passed":125,"failed":0}**
```
与其报告**逐项一致**。

## 2. 行为（我用**自造夹具**跑 `run_case.py`，数字全是手算可验的）

### 夹具 A：两组 n=4（A=1..4，B=10..13；aux=2·val）

| 它给出的 | 我的手算 | 判定 |
|---|---|---|
| `test_selection`：两组、组内最小 n=4<5 ⇒ **`mann_whitney_u`**，附 Brown-Forsythe 方差齐性（F=0.0，p=1.0） | 两组小样本 → 非参数合理 | 合理（规则可追溯、写在 `references/method-selection.md`） |
| 表：A n=4 mean **2.5** sd **1.290994…**；B n=4 mean **11.5** sd **1.290994…** | 2.5 / 1.29099…；11.5 / 1.29099…（ddof=1） | ✅ 逐位相同 |
| U=**0**，`recompute.delta=0`，`tolerance=0.05` | 完全分离 ⇒ U=0 | ✅ |
| 结论里 **P=0.02857** | 双侧精确 p = 2/C(8,4) = 2/70 = **0.028571…** | ✅ 逐位相同 |
| 效应量 `rank_biserial=**0.7655**` | 按它文档的口径 `r = z/√n`（**含连续性校正**）：z = (0 − 8 + 0.5)/√12 = −2.1651，/√8 = **−0.7655** | ✅ 与其文档口径自洽（注：这不是教科书 rank-biserial=1.0 的定义，见 §4） |

### 夹具 B：无分组目标列 + `task.md` 提到"相关性"

| 项 | 读数 | 判定 |
|---|---|---|
| `descriptives.all` | n=6，mean **3.5**，sd **1.8708286933869707**，median 3.5，min 1，max 6，q1 2，q3 5 | ✅ 手算一致（ddof=1） |
| `correlation_scan` | **1 条**：`pearson_r` val↔aux，n=6，**r=1.0**，df=4，`p_method=t_distribution_exact`，CI 退化 → 如实注 `fisher_z_degenerate…不外推` | ✅ 我的夹具是严格线性（aux=2·val+3）⇒ r 必为 1.0 |
| `status` | ok | ✅ |

**额外发现（重要，值得记账）**：我先跑了一版**没有 `task.md`** 的同款夹具 ⇒ `correlation_scan` **0 条**。
⇒ 相关扫描是**任务文本驱动**的（`datasource.py:475 read_task_md` 从 input 根目录读 `task.md`/`TASK.md`/`task.txt`/`requirement.md` 等）。
**含义**：隐藏案例若没有 `task.md`（或措辞不含"相关性"），这条新增分支**不会触发**。

## 3. 未落地 / 不可证（转述它的边界，我认可）

```
· 自动选检验是规则化默认值：不做领域判断、不做跨目标多重比较校正
· 隐藏三案的 per-case 分数拿不到 ⇒ 不能证明一定涨分
· Wine 类多目标只做主目标 + secondary_tests（不是全量多目标建模）
```

## 4. 一条需要它自己解释的口径（**我的疑点已自洽解掉，但仍是"非教科书定义"**）

```
我最初按教科书定义算 rank-biserial：完全分离 ⇒ 1 − 2U/(n₁n₂) = 1.0，与它报的 0.7655 不符。
查它的文档 `references/effect-size-ci.md`：`r = z/√n`（z 为含并列校正的正态近似，小样本精确 p 时也按此口径）
⇒ 用连续性校正代入：z=(0−8+0.5)/√12=−2.1651，r=−2.1651/√8=−0.7655 ⇒ **与它报的一致**
判定：**不是算错，是口径非教科书**。风险：若隐藏评分方按教科书 rank-biserial 复算，可能对不上。
（不改，只记账；这是它文档里主动写明的口径，不是隐瞒。）
```

## 5. 提交记录（由 lead 执行）

```
attempt **#172890**  2026-12-20 20:05:58（CST）  challenge-c0e1e220
used=4 / limit=5 ⇒ 这一题还剩 **1** 笔
bundle 110,396,605 B / sha256 99d04870…（与其 dry-run 的 bundle 尺寸一致）
日志 bohrium\tmp\p2-trace\submit-stats-r3-2026-12-20.log
```
