# lead 复核 · viz R4（`challenge-9562cc8d`）· 2026-12-20 18:00

被审对象：`bohrium\status\viz-R4-2026-12-20.md`（它自己写的报告）+ 包 `bohrium\p2\viz`。
复核人：lead（本机独立复跑，不复用它的结论）。结论：**通过**（四步全过，另标 1 处"比它说的更强"的差异）。

证据落盘：`bohrium\tmp\_lead-viz-verify\`（我的夹具、日志、篡改用例、demo 对照）
复核脚本：`bohrium\tmp\_verify_viz_r4.py`、`_verify_viz_r4b.py`、`_verify_viz_r4c.py`、`_verify_viz_r4d.py`

---

## 1. 自检（我自己重跑）

```
D:\Python\python.exe bohrium\p2\viz\tests\selftest.py --json bohrium\tmp\_lead-viz-verify\selftest.json
⇒ rc=0，{"assertions": 112, "passed": 112, "failed": 0}
J1–J5 全 PASS（J4 断言"真实零进入均值、缺失行丢弃（A=5 而非 3.33）"）
```

## 2. 包体预检（我自己算）

```
30 文件（上限 50）· 总 496,578 B = 484.9 KiB（上限 2 MB）· 最大单文件 scripts\viz_render.py 85,487 B（上限 500 KB）
扩展名 .csv/.json/.md/.py/.txt · 无 __pycache__/.pyc/符号链接 · 无 NUL（全纯文本）
GITHUB_URL.txt 单行 68 B
```
与它报告的读数**逐项一致**。

## 3. 行为改动是真的、且是条件触发的（我用**自造夹具**，非它的 fixture-*）

夹具（我写的，手算可验）：

```
bar-mine   category,value,group          line-mine  time,value,group
           A,0,g1  A,10,g1  A,,g1                    1,0,A   2,1.5,A  3,,A
           B,,g1   B,4,g1                           4,2.0,A 5,NA,A   6,3.0,A
           C,0,g1  C,0,g1   C,6,g1
```

| 项 | 当前包 | 基线包 `ref-170496` |
|---|---|---|
| `result.json` 根键数（bar） | **37**，含 `missing_zero_tracking` | 36，**无** |
| 台账读数（bar） | empty_cells=2 · missing_sentinels=0 · real_zero=**3** · n_rows=8 / n_kept=6 | 无 |
| 台账读数（line） | empty_cells=1 · missing_sentinels=1 · missing_total=2 · real_zero=1 | 无 |
| 图注 | 多出"数据口径：数据集空单元格/缺失 2 个（…）、真实零 3 个；图上使用列…" | 只写"2 行因 value 缺失未纳入（complete-case，未插补）。" |

**我手算的期望值与它台账完全吻合**（bar：A 有 1 空 + B 有 1 空 = 2；0 出现在 A 的 1 个与 C 的 2 个 = 3；line：空 1 + `NA` 哨兵 1、零 1）。

**均值确实把 0 算进去了**（`drawn.json` 的 `errorbars[*].center`）：

```
A = 5.0（n=2：(0+10)/2）   B = 4.0（n=1）   C = 2.0（n=3：(0+0+6)/3）
⇒ 若把 0 当缺失丢掉，A 会变成 10.0、C 会变成 6.0 —— 没发生
```

## 4. 正常样例不变（我自己重跑，两包各 4 步）

`SOURCE_DATE_EPOCH=1700000000` + `MATPLOTLIBRC=<matplotlibrc, svg.hashsalt: 0>`：

```
demo  输出 8 文件 → 逐字节相同 8/8（四步 rc 都是 0）
wide  输出 8 文件 → 逐字节相同 8/8（四步 rc 都是 0）
当前包在 demo/wide 的 result.json 根键仍是 **36**、不含 missing_zero_tracking（无真实零就不启用）
```

## 5. 篡改（负向注入）：**这里有一处与它报告不一致，且方向是"更强"**

| 我改哪一格 | 结果 |
|---|---|
| `drawn.missing_zero_tracking.dataset_totals.real_zero`（图注会引用的总数） | **rc=2 status=blocked**，`failed_hard=['caption_consistent']`（+ soft 也抓到） |
| `plan.json` 的台账零计数 | **rc=2 status=blocked**，`failed_hard=['caption_consistent']` |
| `drawn.missing_zero_tracking.used_columns.value.real_zero += 1`（= 它 J3 的同名目标） | **rc=2 status=blocked**，`failed_soft=['missing_zero_tracking']` **且** `failed_hard=['caption_consistent']` |

而它的 J3 断言（`tests/selftest.py:1224-1235`）在**它的夹具**上确实通过：`rc=0 status=partial failed_soft=['missing_zero_tracking'] failed_hard=[]`（我重跑自检 112/112 已复现这一条）。

**差异来源**：R4 把新的零/缺失数字写进了**图注**，而既有的**硬检查** `caption_consistent`
会拿图注里的数字与复算结果对账。**只要夹具的图注引用到了那一格，说谎就会被硬抓**（不是软伤）。
它的 J3 夹具恰好是图注不引用该格的形态，所以是软伤。

**⇒ 这条不是缺陷，是"比它自己说的更强"**：对账是真的。但要如实记住这个**新增的失效面**：

```
R4 之后，含真实零的数据集的图注里多了数字 ⇒ 这些数字受既有硬门 caption_consistent 交叉核对
（我们 6 个夹具 + 真实 Concrete 1030 行 + demo/wide 全部没触发；说明生成与核对同源、构造上一致）
```

## 6. 结论 / 风险 / 提交记录

- **通过**：改动真实（37 vs 36 根键、图注多出口径、均值把 0 纳入）、条件触发（无真实零就不启用）、正常样例逐字节不变、无新增硬门（HARD 仍 16 条）。
- **残差风险（已如实记账）**：① 隐藏案例若既不含真实零也不含缺失，本轮分支不触发（但真实 Concrete 快照已有 1412 个零）；② 上面第 5 条的新失效面；③ 本账号拿不到隐藏 per-case 分数，不能证明涨分。
- **提交（由 lead 执行）**：`#172611`，2026-12-20 18:00（CST），`challenge-9562cc8d`，`used=5/5`、`refused=false`，
  bundle 110,193,246 B / sha256 `00102a54…`。日志 `bohrium\tmp\p2-trace\submit-viz-r4-2026-12-20.log`。
  这是该题**最后一次**额度。
