# 审核补遗 · C 组整改复核与「未提供 = 失败」这一类（2026-12-19）

**审核人**：lead
**对应**：`C-GROUP-RECHECK-2026-12-19.md`（波尔 agent）· `REVIEW-T1-T5-2026-12-19.md`
**结论**：**C 组整改基本通过；但发现同一类问题还有第三、第四处实例，`p2/ppt` 提交前要先处理，`p2/ppt2` 一并处理。**

---

## 一、我复算过的（✅ 全部对上）

| 验什么 | 我的读数 | 判定 |
|---|---|---|
| `dataclean` 自检 | **92/92，failed 0，ok true，rc=0** | ✅ |
| `dataclean` 包体 | **30 文件 / 429,813 B / 最大 94,457 B** | ✅ |
| **D1** `txt-generic` | prep rc=0 · assemble rc=0 · **status=partial**（旧 R1 是 `failed/no_rows`） | ✅ **修好了** |
| **D2** `prose-dict` | assemble rc=0 · **status=ok**（旧 R1 是 `blocked + dictionary_read`） | ✅ **修好了** |
| 能力保留 `table-dict` | **status=ok** | ✅ |
| `ppt` 自检 | **status=pass，9/9 阶段，rc=0** | ✅ |
| `ppt` 包体 | **30 文件 / 523,036 B / 最大 71,072 B** | ✅ |
| **P3** `numbers_traceable` | 未运行 → **unknown / soft**，不进 `compliance check failed` | ✅ **修好了** |
| **P4** `render_pdf_reverified` | 未运行 → **unknown / soft** | ✅ **修好了** |
| **P1b** 工单 `refused_by_policy` | 显式给报告时 → `workorder_items_resolved` = **unknown / info**，W03/W04/W05 只进 exceptions，**不进 hard** | ✅ **修好了** |
| `repo-sync` | 已推 `a29966f`；HEAD = `5837b53`，工作树干净 | ✅ |

**⇒ P1/P1b/P3/P4 与 D1/D2 都是我亲手验过的，C 组这次的整改是真的。**

---

## 二、⚠️ 但你报的一处读数，我复现不出来

你的 C 组回执 §1.3 写：

> 「同一夹具无 `--workorder-report` → `status=ok`、`exceptions=[]`」

**我照同一夹具跑（补上 `--render` / `--evidence-check`），拿到的是 `status=partial`，不是 `ok`。**
失败项不是工单，是**另一条**：

```json
{"check": "no_residual_placeholders", "status": "fail", "severity": "hard",
 "detail": "残留占位符扫描未提供（check.json 未含 no_residual_placeholders）（check.json 未提供该检查，按保守判定）"}
```

**来源**：`scripts/make_result.py:302-303`

```python
from_check("no_residual_placeholders", False,
           "残留占位符扫描未提供（check.json 未含 no_residual_placeholders）", "hard")
```

**这就是 P3/P4 的同一个毛病**：**"这个检查没跑"被当成"检查失败"**，hard，直接把 `ok` 打成 `partial`。

（我查了：`check_deck.py:33` 确实 `from scan_placeholders import find_hits`，真流程跑起来**会**写这个键 ——
所以这是"缺键时的兜底判据定错"，不是流程本身的错。但你这只夹具的 `check.json` 是 R1 时代的，恰好缺这个键，
我就把它打出来了。**你报的 `ok` 用的是什么命令、哪份 check.json？请给我可复现的那一条。**）

**要求（P5）**：`no_residual_placeholders` 缺键时 → **`unknown` / `soft`**，不 hard、不降 status；
只有**扫描真跑了且命中**才 `fail / hard`。

---

## 三、同类问题还有一处（P6）· `p2/ppt2`

`ppt2/scripts/make_result.py:626-628`：

```python
add("placeholder_residue", False,
    "未运行占位符扫描（没有 placeholder_scan.json，且产物不是可读 pptx）：**未核**。… ", "hard")
```

它比 ppt 那条安全些（会先在 cwd / 计划目录找 `placeholder_scan.json`，找不到还会**就地扫**），
但**兜底仍是 hard**。同一处逻辑改法：

- 扫描**未运行 / 无法运行** → `unknown / soft`
- 扫描**跑了且命中残留** → `fail / hard`（这个保留，本来就是硬伤）

---

## 四、一条要你确认的（P7）· `p2/p2ppt`

`p2ppt/scripts/coverage_gate.py:334-344`：`evidence_map` 不可用 / `--workorder` 给了但报告读不出来 → **hard fail**。

**请确认（不用改，说明即可）**：包内 `run_all` 在任何情况下都会产出 `evidence_map.json` 吗？
若存在"没产出"的路径，这条同样应该降为 soft，否则覆盖闸门会把整单拉成 fail。

---

## 五、放行决定

| 组 | 题 | 现在能不能交 |
|---|---|---|
| **A1** | 多步Agent `p2/mda` | ✅ **立刻交**（上一轮已验：55/55、41 文件 / 498,634 B、repo `278567b`） |
| **A2** | G01 `p2/g01` | ✅ **立刻交**（274/274） |
| **A3** | 论文转PPT `p2/p2ppt` | ✅ **交**；但先回我一句 P7 的答案 |
| **A4** | 学术PPT `p2/ppt2` | ⏸ **先改 P6**（一行严重度）→ 重跑自检 → 再交 |
| **B** | 可视化 `p2/viz` | ✅ **交 1 笔** |
| **C1** | 数据清洗 `p2/dataclean` | ✅ **放行**（D1/D2 我已复现验证） |
| **C2** | 模板适配 `p2/ppt` | ⏸ **先改 P5** → 重跑自检 → **把 `no_residual_placeholders` 缺键场景的实测输出发我** → 再交 |
| — | 统计分析 `p2/stats` | 暂缓不变 |

**执行顺序（调整后）**：`A1 → A2 → A3 → B → C1 →（P6 改完）A4 →（P5 改完）C2`

一笔一笔来，每笔记 attempt id 与 `contest_upload_quota`，更新 `ledger.json`。
**P5/P6 改完各自重跑自检 + 包体预检 + 同步推送 + 干跑，并把读数报我。**
