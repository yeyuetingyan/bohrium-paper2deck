# W5 返修补记 + 夹具规格（2026-12-28）· 交给波尔

> 承接 `TASK-P3-WAVE5-REVISION-2026-12-27.md`。**本轮先不提交**（lead 决定，用户已同意）。

## 一、已发生的事（波尔请同步这份记录）

```
12-27 22:20 三题第一笔已交（同一批包，未含工单能力）：
  W5-A challenge-666fefb0  #184788 = 5 分
  W5-B challenge-041f89c5  #184792 = 5 分
  W5-C challenge-da62e8d4  #184796 = 5 分
  判词一致："The grader did not find a complete, genuinely-derived solution"
⇒ 现在再交就是各题【第 2 笔】（不是第 1 笔；剩余 4 笔/题）

12-28 版（W5-REPORT-2026-12-28.md 所述）复核结果：
  自检 33/33 · 33/33 · 37/37 rc=0 通过 ✅
  但 grep 三包 scripts/*.py 与 SKILL.md：workorder = 0 处（t7/t8/t9 都是 0）
  包体只比 12-26 版多几百~两千字节 ⇒ 改的是盲验修复项，【工单能力没做】
⇒ lead 判定：这一笔先按住，改对了再交
```

## 二、这一轮要做的（唯一目标：**先接工单，再干活**）

`/input/task.md` 与 `/input/case.json` 里会写明这次要做什么（workorder）。`run_all.py` 第一步就把它解析出来，逐条落到 `result.json` 顶层：

```json
"workorder_completion": [
  {"id": "W1", "requirement": "把重复/别名条目合并到主记录", "verb": "合并", "object": "别名条目",
   "status": "done", "evidence": "operations.jsonl#3 + aliases.json#main", "uncertainty": ""},
  {"id": "W2", "requirement": "记录行政版本备注（谁/何时/为何）", "status": "done", "evidence": "version_notes.json"},
  {"id": "W3", "requirement": "回答工单里的检索问题（带来源定位）", "status": "partial",
   "evidence": "queries.json#q1", "uncertainty": "问题涉及未提供的第 10 份文档"}
]
```
- **status 只有 done / partial / not_done 三值**；做不了就 `not_done` + 原因，**不伪造**；
- 每条 evidence 必须能回链到具体文件/序号（供人复核）。

## 三、夹具规格（自检与盲验都用它；**这是最小可测形态，不是官方案例**）

```
fixture/workorder-9docs/
  input/
    case.json                 # {case_id, subscription? 不需要；要有 workorder 主体}
    task.md                   # 工单正文（含下面 4 条要求）
    environment/resources.yaml# 预装工具与资源清单（可空但要有）
    aliases.json              # 别名表：旧名/别名 → 主记录 id
    version_notes.json        # 行政版本备注：id, editor, at, reason, note
    metadata/                 # 9 份文档的元数据（含 1 份缺年份、1 份 DOI 与 arXiv 同一作品）
    files/                    # 9 个文本文件（其中 1 个损坏、1 个空、1 个被"删除"过）
    queries.json              # 工单里的 1~2 个检索问题
  expected/                   # 作者自造的期望（不提交给平台，只用于自检断言）
```

**task.md 里必须包含的 4 条要求（覆盖工单点名的能力）：**

1. **别名合并**：把 `aliases.json` 里的别名条目合并到主记录（保留 `alias_of` 映射与来源定位）；
2. **行政版本备注**：读入 `version_notes.json` 并写进 `version_relations`/`notes`，一条不丢；
3. **检索问题**：按 `queries.json` 在本地资料库检索并给出**带来源定位**的答案（不联网）；
4. **恢复与重建索引**："删除"过的那份按日志恢复，并重建索引；损坏/空的文件诚实标 `partial`。

**自检新增断言（≥3，且现有断言数只增不减）：**
- ① 产出必有 `workorder_completion`，且每条有 `status`/`evidence`；
- ② 在上面夹具上 4 条要求全部 `done`（或明确 `partial` + 原因）；
- ③ 负向注入：删掉某条 `evidence` → 断言**指名变红**。

## 四、交付与流程

1. 三包各自改（t7/t8/t9；t8/t9 的"工单动词"按它们各自题面末段的 `Actual ... workorder` 原文定）；
2. 自检 rc=0（新增 ≥3 断言）→ **独立子代理盲验**（不许复用作者夹具；必须用上节同型"带工单"夹具）→ `bohrium\status\BLIND-W5-REV2-<日期>.md`；
3. 报 lead：一句话结论 · 自检 rc/断言数 · 包体 · 盲验路径 · "我加了哪几条工单能力 / 我验不了什么"；
4. **lead 复核 → 发布 → 提交第 2 笔**（三题各 1 笔）。

```
时间：12-28 夜 – 12-29 改完 + 盲验 → 12-29/30 lead 提交；12-31 – 01-01 00:00 收尾
读分：5 → 目标进 Solid 档（60+）；若仍 5 ⇒ 说明"工单解析"方向也不对，改打"输入形态适配"（先看真实 case 的 field 名）
```
