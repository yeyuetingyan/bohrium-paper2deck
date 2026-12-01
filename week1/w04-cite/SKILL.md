---
name: cite-manager
description: 参考文献与引用管理。给定一份真实稿件与一份真实文献库，完成解析、去重（三档可解释判据）、按正文首次出现重排编号、GB/T 7714—2015 文献表生成、悬空引用/未被引用条目/字段缺失/重复 DOI 检核，并交付可继续编辑的稿件、同步的文献表与逐条可回溯的改动记录。当任务要求"核对或整理参考文献""引用编号重排""文献表格式转换""正文与文献表一致性检查""按计划插入引用"时使用。
---

# cite-manager：引用核验与重排

引用管理出错通常错在四件事：**挂得不对**（引到了不需要证据的句子）、**编不顺**（增删后正文编号
与文末表脱节）、**收不净**（预印本与正式版各留一条）、**对不上**（表里有稿件从没引过的条目）。
本 Skill 完成后三件与"悬空引用"的机器复核，并给出每一处改动的依据；"挂得对不对"属于学术判断，
只输出待人工确认的候选句。

## 适用条件

**用**：投稿前整理参考文献；把顺序编码制改成按首次出现；找出悬空引用/未被引用条目/重复 DOI/字段缺失；
按 GB/T 7714—2015 重排文献表；在给定插入计划下把引用落到正确句位并联锁更新编号。

**不用**：判断某句该引哪篇（只列候选）；著者-出版年制的字母序重排；联网核验 DOI 真实存在；
Word 文档原地回写（给映射，由人工执行）。

## 输入

| 角色 | 位置与形态 |
|---|---|
| 稿件 | `/input/case.json` 的 `manuscript`（或 `manuscript_path`/`doc`/`document`/`paper_path`/`draft`）；`.md`/`.txt`/`.tex`/`.docx` |
| 文献库 | 同 case 的 `library`（或 `bibliography`/`bib`/`refs`/`references`，可为列表）；`.bib`/`.ris`/编号制文本 |
| 合同 | case 的 `output_contract`：字段名必须**逐个交付真实内容** |
| 插入计划（可选） | `--insert` 指向 `{"items":[{"anchor":"句子片段","key":"bib key"}]}` |

字段名容错匹配；相对路径依次在 **case 文件所在目录 → 当前工作目录 → `/app/work` →
`/input` → `/app`** 下解析，仍找不到时扫描这些目录下第一个非 `.bib/.ris` 文档与第一个
`.bib/.ris`（或编号制文本）。
**只读实际文件，不按领域标签补内容。**

两条硬规矩（先读这两条，再动手）：

1. **状态由核验决定**：`case_status` 只在核验硬项全过时才是 `complete`；答不出来就写
   `missing_information` 并让状态变 `blocked`，不要乐观交付。
2. **合同字段交内容，不交文件名**：`manuscript` 交正文文本，`references` 交文献记录数组，
   `citation_style` 交样式对象。填 `"manuscript_revised.md"` 这类字符串等于没交付。

## Workflow（工作流）

1. **读合同**：列出 `output_contract` 的每个字段，标出哪些是判断类字段（需要 `--answers` 作答）。
2. **跑主流程**：
   ```bash
   cd /app/work                          # 平台把案例材料放在这里，相对路径都按它解析
   python "$SKILL/scripts/run_cite.py" --case /input/case.json --out /app/output
   ```
   `case.json` 里的稿件/文献库写成相对路径时，按 **case 文件所在目录**解析；若找不到，
   会扫描 case 目录下第一个非 `.bib/.ris` 文档与第一个 `.bib/.ris`。先确认 `run_status` 与
   `case_status`，再往下走。
3. **需要插入引用时**：先给插入计划，再带着 `--insert` 重跑（插入参与编号重排）。
4. **读产物**：`check.json`（issue 全表）、`citation_map.json`（旧→新、合并依据、插入记录）。
5. **人工确认三处**：合并裁决（`merged[].basis`）、待补引用候选（`candidates_needing_citation`）、
   悬空编号（`dangling`）——这三处不做自动处置。
6. **核验交付**：看 `verification.json` 的 9 项；有 `fail` 就按 `detail` 修，不要绕过。
7. **自查（可选）**：`python "$SKILL/scripts/selfcheck.py" --json execution/results/selfcheck.json`。

## 输出

写到 `/app/output`：`manuscript_revised.<ext>`、`references_gbt7714.txt`、
`references_deduped.bib`、`citation_map.json`、`check.json`、`review.md`、`verification.json`、
`result.json`（含全部合同字段 + `run_status` + `case_status` + 证据 + 不确定性 + 产物哈希）。
字段级说明见 `README.md` 第 3 节，格式规则见 `references/formats.md`。

## Validation（交付核验 9 项）

| 检查项 | 通过条件 |
|---|---|
| `required_fields_present` | 判断类字段都拿到作答 |
| `contract_coverage` | 合同每个字段都有内容交付 |
| `manuscript_delivered` | `manuscript` 带正文文本且不等于文件名 |
| `references_match_entries` | 文献表条数 == 去重后条目数（含未被引用条目） |
| `markers_traceable` | 正文每个 `[n]` 落到文献表，或是已披露的悬空编号 |
| `numbers_continuous` | 新编号 1..N 连续无缺口 |
| `dedupe_basis_recorded` | 每条合并都带依据与被并条目 |
| `dangling_disclosed` | 悬空引用同时出现在 `check.json` 与 `uncertainty` |
| `missing_declared` | 无从映射的合同字段被显式声明，不静默填 null |

## Failure modes（失败模式）

| 症状 | 原因 | 动作 |
|---|---|---|
| `case_status=incomplete` | 硬项不过 | 看 `verification.json` 里 `fail` 项的 `detail`，先修根因再重跑 |
| `case_status=blocked`、退出码 2 | 判断类字段缺答 | 写 `answers.json`（`{"answers":{"字段":"作答"}}`）带 `--answers` 重跑 |
| 退出码 2、`status=failed` | 稿件找不到或文献库不可解析 | 检查 `case.json` 路径与文件编码；脚本会依次在 **case 文件所在目录 → 当前目录 → `/app/work` → `/input` → `/app`** 里找材料，仍找不到才会失败 |
| `dangling_citation` | 正文引了表里没有的编号 | 原样保留、人工补条目；不要用编号猜测 |
| `insert_anchor_not_found` | 锚点找不到或不唯一 | 换更长的唯一片段；工具不猜位置 |
| `duplicate_doi`（去重后仍重复） | 合并判据未覆盖该形态 | 人工裁决并在 `basis` 中注明 |
| 文献表里出现 `— ` 开头的条目 | 该条目在正文没有引用标记 | 正常：覆盖全部条目，人工决定是否保留 |
| 编号看着"少了几条" | 未被引用条目**不参与编号** | 见上一条；`.bib` 里条目齐全 |

## 最小调用示例

`examples/` 内是随包示例（1 处悬空引用 `[12]`、1 条同 DOI 重复、1 条从未引用、1 条缺年份）：

```bash
python scripts/run_cite.py --case examples/case.json --out /tmp/demo
```

预期：11 条去重为 10 条，8 条被引用并按首次出现重排为 `[1]..[8]`，`check.json` 报 1 条悬空引用、
2 条未被引用、1 条字段缺失，`verification.json` 9/9，`case_status=complete`。
完整调用方式与示意输出见 `examples/minimal-call.md`（**示例数据，不是正式案例结果**）。

## 限制

- 不联网：DOI 只做形态与条目间一致性检查，真实存在性需外部检索；
- 不做"该引哪篇"的推荐，只标记缺引用的断言句；
- 著者-出版年样式只解析不重排；docx 只读不写；
- 复杂英文姓名可能切分不准，建议抽查文末表前 5 条。

## 依赖与资源

仅 Python 标准库（≥3.9），无第三方依赖，无网络访问。
资源清单与运行条件见 `environment/resources.yaml`；规则细节见
`references/rules.md`、`references/formats.md`、`references/errors.md`；
真实执行证据见 `execution/results/selfcheck.json`。
