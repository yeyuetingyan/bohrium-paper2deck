# lead 复核 · stats 统计分析 R4（`challenge-c0e1e220` 最后一笔）· 2026-12-20 22:21

被审：`bohrium\status\stats-R4-2026-12-20.md` + 包 `bohrium\p2\stats`。复核人：lead（本机独立复跑 + 自造脏夹具）。
**结论：通过** → 已由 lead 提交（§5）。证据：`bohrium\tmp\_lead-stats-r4-verify\`；脚本 `bohrium\tmp\_verify_stats_r4.py`、`_verify_stats_r4b.py`。

---

## 1. 包体 / repo / 自检（我自己跑）

```
包体（我算）：30 文件 / **649,364 B** / 最大单文件 `tests/selftest.py` **134,749 B**（上限 500 KB）
             扩展名 .json/.md/.py/.txt；无 NUL、无 __pycache__、无 .pyc
             与 repo-sync/p2/stats **30/30 SHA-256 相同，差异 0**
自检（我跑）：`tests/selftest.py --json ...` ⇒ **rc=0，{"total":132,"passed":132,"failed":0}**
             （旧 125 条保留 + R12a–R12g 7 条新增；与它报的一致）
```

## 2. 行为：干净 vs 脏（我用**自造夹具**，数值语义等价、写法不同）

| 夹具 | 写法 | 读数 |
|---|---|---|
| `clean` | UTF-8、`,` 分隔、点小数、无单位 | rc=0 status=ok；A n=4 mean **3.0** sd **1.2909944…**；B mean **12.0** sd **1.2909944…**；`delimiter=","`；`unit_status=not_declared`；P=**0.02857** |
| `dirty`（ASCII 版） | "GBK"、`;` 分隔、逗号小数、值内 `mg` | rc=0 status=ok；**表与 clean 逐位相同**；`delimiter=";"`；`unit_status=**declared_in_values**`（注明"单位取自值内后缀、清洗表保留原始字符串"）；`uncertainties` 记 `{'val': {'mg': 8}}`；P=0.02857 |
| **真·GBK + 中文名** | 字节以 `d7 e9 b1 f0` 开头（真 GBK），列名`组别/测量值`、组名`甲/乙`、`;`、逗号小数、`mg` | rc=0 status=ok；解码正确（结论里出现"测量值 / 组别"、组名 **甲/乙**）；`uncertainties` 原文：**"输入文本不是 UTF-8：按 gb18030 解码（严格 GB18030/GBK/GB2312 解码成功）；已保留原始字节 sha256，如怀疑编码错配请人工复核"**；**表与 clean 逐位相同**（甲 3.0 / 乙 12.0）；P=0.02857 |

⇒ **"边界/输入健壮"这一类确实改变了产物**（解码口径、分隔符识别、值内单位台账、清洗表保留原串），
且**不改数值**（三份夹具主统计量逐位一致），也不新增硬门（`status` 全 ok）。

## 3. 与它报告的一致 / 不一致

- 一致：包体数字、132/132、主统计量不变的声明、`gb18030` 解码与 provenance、`declared_in_values` 口径。
- 我的额外确认（它报告里没有单独强调）：**真 GBK + 中文列名/组名**这一条我单独造了夹具跑通（它报的 R12b 是同类但我没复用它的夹具）。
- 未验（我不声称）：它报告 §1 里"多表头/重复列名、日期/时间做分组键、索引宽表"三项目只由它自己的 selftest 覆盖（我没再造独立夹具），
  这三项的**平台收益**同样不可知。

## 4. 残差风险（如实记账）

```
① 这一笔是最后一笔（used 5/5），若平台不给分，统计锁在 75
② 收益取决于隐藏案例是否真出现脏输入（编码/分隔符/单位/多表头/日期分组）
③ 本账号拿不到隐藏 per-case 分数
④ 但方向是唯一被平台反复证明的两类之一（另一类是"补题面/rubric 缺口"）
```

## 5. 提交记录（由 lead 执行）

```
attempt **#173158**  2026-12-20 22:21:27（CST）  challenge-c0e1e220
used=5 / limit=5 ⇒ **统计额度用尽**
bundle 110,498,709 B / sha256 c7f2c14d…
日志 bohrium\tmp\p2-trace\submit-stats-r4-2026-12-20.log
```
