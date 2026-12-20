# lead 复核 · ppt 模板适配 R4（`ppt-710fbc72`）· 2026-12-20 19:33

被审：`bohrium\status\ppt-R4-2026-12-20.md` + 包 `bohrium\p2\ppt`。复核人：lead（本机独立复跑）。
**结论：通过（四步全过）**，另记录 2 件我在复跑中额外发现的事（1 件已修，1 件比它报告更强）。

证据：`bohrium\tmp\_lead-ppt-verify\`（我自己的链跑目录、负例 JSON、selftest.json）
脚本：`bohrium\tmp\_verify_ppt_r4.py`（4 夹具 × 基线与当前两包）

---

## 1. 自检（我自己重跑）

```
D:\Python\python.exe -X utf8 bohrium\p2\ppt\scripts\selftest.py --json ...\_lead-ppt-verify\selftest.json
⇒ rc=0，status=pass，**9/9 阶段** passed，**15/15** R2 子检查 passed
R4 两条新断言（detail 原文）：
  noncontent_placeholders_exempt_not_content → noncontent=pass exempt=12 unfilled=0; content=fail unfilled=1
  set_footer_done_on_starting_deck_without_slide_footer → W03=done applied=True
        strategies={'cloned_from_layout': 4} layout_master=3 slide_footers=[['2026 自检'], ['2026 自检']]
```

## 2. 包体 + 基线恢复（我自己算）

| 项 | 我的读数 |
|---|---|
| 文件数 / 总量 | **30 / 546,408 B（533.6 KiB）** |
| 最大单文件 | `scripts/build_deck.py` 78,694 B（上限 500 KB） |
| 文本性 | 全 UTF-8、无 NUL、无符号链接、无 `__pycache__`/`.pyc` |
| 与 `repo-sync/p2/ppt` | **30/30 SHA-256 相同，差异 0** |
| 与 R2 基线 `ref-170501` 相比 | 只有 6 个文件不同：`README.md`、`SKILL.md`、`SUBMISSION.md`、`scripts/build_deck.py`、`scripts/check_deck.py`、`scripts/selftest.py` ⇒ **R3 的"有界缩字号"与"根 PDF/poppler 回退"确实已撤掉**（`render_preview.py`/`check_render.py` 与 R2 逐字节一致） |

### ⚠️ 第 1 件（我已修）：包目录里混进 3 个 `.pyc`

```
bohrium\p2\ppt\scripts\__pycache__\{build_deck,check_deck,selftest}.cpython-314.pyc
  105,254 + 41,725 + 66,830 B = 213,809 B，**mtime 12-20 18:47:56**（它自己 R4 那轮跑出来的）
  不在 repo-sync（30 文件）、也不在它的 package-precheck.json（30 文件）
⇒ 我已删除；删除后本地包 = 30 文件 / 546,408 B，与 repo-sync 逐文件相同
⇒ 建议：它以后**所有**子进程（含 selftest 内部 spawn 的脚本）都要带 PYTHONDONTWRITEBYTECODE=1
   （CLI 打包会跳过 __pycache__，但我们自己的 preflight/rehearse 会因此整单失败 —— 这条我们栽过）
```

## 3. 候选 A / B 的行为（我用自己的比较：4 个夹具 × 基线包 vs 当前包）

夹具是它造的输入（`ppt-r4-2026-12-20\fixtures\*`），但**每一步读数都是我重跑得到的**：

| 夹具 | 基线 `ref-170501` | 当前包 | 结论 |
|---|---|---|---|
| `empty-noncontent`（空 FOOTER/DATE/SLIDE_NUMBER） | `placeholder_filled=**fail**`："12 个占位符为空" | `**pass**`："全部占位符已填（FOOTER/DATE/SLIDE_NUMBER 空位豁免 12 个）" | A 生效 |
| `content-empty`（**负例**：内容占位符为空，直接把 `empty-content.pptx` 喂给 check_deck） | `**fail**`："1 个占位符为空" | `**fail**`："1 个占位符为空" | **豁免没有放宽内容**（两包一致） |
| `existing-footer`（页面已有 FOOTER 位，继承 32pt） | `check rc=1 status=fail`：`Footer Placeholder 4 need 0.50 > have 0.30` | `rc=0 status=pass errors=[]` | **额外的一处 fail→pass**（它报告里没强调） |
| `no-footer-anywhere`（母版也没有 FOOTER 位） | `W03=not_applicable`／无页脚文本 | `W03=done`（`new_textbox`）／4 页都写入 `2026 自检` | B 兜底生效 |

**产物字节核对（我读 pptx 内部 XML）**：当前包跑完后 `2026 自检` 出现在
`ppt/slides/slide1..4.xml` + `ppt/slideLayouts/slideLayout1,2.xml` + `ppt/slides/slideMasters/slideMaster1.xml`
—— 与它报告的 `layout_master_targets=3`、`strategies={'cloned_from_layout':4}` 吻合。

> 说明：`no-footer-anywhere` 两包 `chain rc=1`，来自 `check_inheritance`（探针把母版 FOOTER 形状删了，血缘变化），
> 与它报告一致，不作为正常路径回归。

## 4. 结论 / 残差风险 / 提交记录

- **通过**：① 两条改动都改变了平台会读到的产物（`check.json` 的 `placeholder_filled`、`workorder_report.json` 的 W03
  `not_applicable→done`、`result.json` 的 `exceptions`/`workorder.by_state`、pptx 内的页脚文本与几何）；
  ② 没有新增能把旧 ok 打死的门槛（豁免只限三类非内容位，内容位负例仍 fail；`check_deck.status/errors` 未变）；
  ③ R3 那两处"本地更强"的改动已撤回（这是本轮 −1.3333 的来源）。
- **残差风险（如实记账）**：① 收益取决于隐藏起始稿件**是否触发**这两类（有空非内容位 / 页面无 FOOTER 位）；
  ② 页脚按 10pt 写入（防溢出下限，极端长文本仍可能溢出）；③ 写 layout/master 属于"改母版"行为，模板若严格要求母版原样会有争议；
  ④ 本账号拿不到隐藏 per-case 分数，不能证明一定涨分。
- **提交（由 lead 执行）**：**`#172843`**，2026-12-20 19:33（CST），`ppt-710fbc72`，
  `used=5/5`、`refused=false`，bundle 110,292,858 B / sha256 `50782a9c…`（与其 dry-run 的 bundle 尺寸一致）。
  日志 `bohrium\tmp\p2-trace\submit-ppt-r4-2026-12-20.log`。**这是该题最后一次额度。**
