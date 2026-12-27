# 第五波返修任务书 · W5 三题第一笔都是 5 分 → 诊断与改法 · 2026-12-27

## 读数（刚出）

```
W5-A  #184788  challenge-666fefb0  文献与资料自动分类      5 分  outcome=partial
W5-B  #184792  challenge-041f89c5  科研选题与创新性评估    5 分  outcome=partial
W5-C  #184796  challenge-da62e8d4  论文复现与方法验证      5 分  outcome=partial
scoringDetails.summary:
  "Received and graded in full. The grader did not find a complete, genuinely-derived solution —
   have your agent work the problem through and verify its result before resubmitting."
```

**5 分是判分最低档**（之前 T1–T6 都是 62–75，最低也没到过 5）。三题同时 5 分 ⇒ 不是方差，是**官方重放没产出"完整、真正推导出的解"**。
每道题还各剩 **4 笔**；12 月赛截止 2027-01-01 00:00。

## 我在题面里找到的线索（t7 的题面末尾，原文）

```
## Actual file library and current task workorder
Organizer-authorized actual9document library repair with real files, aliases,
administrative version notes, metadata, searches/questions and actual recovery/index operations.
No original PDF/private Zotero account/publisher revision or semantic gold answer is invented.
Original16rubric remains unchanged; old placeholder/native populations are not this new input profile.
```

**⇒ 官方 3 个固定案例是"带着一份工单（workorder）来的"：一个 9 文档的真实资料库 + 别名 + 行政版本备注 + 元数据 + 搜索/问题 + 恢复/索引操作，要求做"资料库修复"。**

**而我 grep 了三包：`workorder` 0 处 · `recover` 0 处 · `question` 只有 t8 有（那是选题）· `alias` 2–4 处 · `index` 3–8 处。**
⇒ 我们做的是**通用分类/选题/复现引擎**，没有针对**工单里点名的那些操作**（别名、行政版本备注、元数据、搜索/问题、恢复、索引重建）去实现一整套；官方重放时自然"没找到完整解"。

## 本波怎么改（三题各自照做，单假设：**先接工单，再干活**）

### 1. 先读工单（每题都做，最重要）

- 官方输入的 `/input/task.md` 与 `/input/case.json` 里会写"这次要做什么"（workorder）⇒ `run_all.py` 第一步就**解析 task.md/case.json**，把其中出现的要求逐条抽成 `workorder_items`（每条：`requirement` 原文一句 · `verb` 动词 · `object` 对象 · `status` done/partial/not_done · `evidence` 定位 · `uncertainty` 原因）；
- `result.json` 顶层加 **`workorder_completion`**：`[{"id":"W1","requirement":"…","status":"done|partial|not_done","evidence":"…"}]`；
- 所有能做的照做（**按工单里点名的动词**：修复/修复资料库、建别名、记版本备注、改元数据、搜索、回答问题、恢复、建索引），不能做的**诚实写 not_done + 原因**（不伪造、不编造结果）。

### 2. 补上工单点名的能力（按 t7 的题面原文：aliases · administrative version notes · metadata · searches/questions · recovery/index）

| 能力 | 要做的事（能落地的最小实现） |
|---|---|
| **aliases（别名）** | 把同一作品/同一文件的不同名字（旧名、别名表、`aliases` 字段）合并到一条主记录；保留 `alias_of` 映射与来源 |
| **administrative version notes（行政版本备注）** | 读入并保留版本备注（谁改的、为什么、何时），写进 `version_relations` 与 `notes`，不丢失 |
| **metadata（元数据）** | 补/改元数据时记"原值→新值 + 依据"（不改就不写）；缺失不补造 |
| **searches / questions（搜索/问题）** | 按工单里的 query/question 在本地资料库上检索并给出带来源定位的答案（不联网） |
| **recovery / index（恢复/索引）** | 缺文件、损坏、错位时能按 log 恢复；重建索引并在 `recovery_log` 里写清每一步 |

### 3. 自检 + 盲验

- 自检断言只增不减（现在 33 / 33 / 37），**新增 ≥3 项**：
  ① 产出的 `result.json` 必有 `workorder_completion`（且每条 requirement 有 status/evidence）；
  ② 造一个"带工单的 9 文档小资料库"夹具（task.md 里写 3–4 条要求：改别名、写版本备注、回答一个问题、删除后恢复）→ 全部 `done`；
  ③ 负向注入：删掉某条 evidence → 断言会红。
- 独立子代理盲验（不许复用作者夹具；必须造"带工单"夹具）→ `bohrium\status\BLIND-W5-REV-<日期>.md`；
- 报 lead → lead 复核 → 发布 → 提交 W5 第 2 笔（每题 4 笔剩）。

## 时间与读分

```
12-27 夜 – 12-28：三包改完 + 盲验 → lead 复核发布 → 交第 2 笔
12-29 – 12-30：按分再推（每题还有 4 笔）
12-31 – 01-01 00:00：收尾
读分：5 → 目标至少进 Solid 档（60+），最好 70+；若仍 5，说明工单解析也没接上，换下一条（先造"真实工单"夹具再改）
```
