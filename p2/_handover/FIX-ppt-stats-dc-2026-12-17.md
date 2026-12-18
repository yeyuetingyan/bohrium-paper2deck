# p2/ppt 合规修复 + stats/dataclean 文档 P1/P2 修复（2026-12-17）

## 一、p2/ppt（对应 `COMPLIANCE-ppt-2026-12-16.md`）

### P0-1 根目录 `SUBMISSION.md`

- 新增 `bohrium/p2/ppt/SUBMISSION.md`：按 `好任务 / 好作品 / 好效果` 三节写，全部只写本包可核实事实
  - 好任务：模板适配真实问题（模板 + 起始稿件 + 工单）、适用对象、输入产出表、明确不处理项
  - 好作品：六步流程入口与脚本分工、7 条关键设计（模板先解剖、就地编辑优先、血缘四轮判据、
    工单真执行、change_log 落盘、合同字段按 case 对齐、诚实降级）
  - 好效果：离线自检 8/8 阶段 rc=0、最小示例三条命令 rc=0、第十一轮盲审 `pass_with_issues`
    （无未决 P0/P1，随后修了 3 条轻微意见并复跑自检仍 8/8）、包体 22 个 UTF-8 纯文本文件
- 未复用旧期分数 76.33；未写任何未实测分数

### P1-1 `GITHUB_URL.txt`

- 删除第 2 行 `p2/ppt/`，只保留单行深链：
  `https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p2/ppt`
- 字节核验：68 B，LF 结尾（与 mda/viz 口径一致）

### P1-2 `SKILL.md` 引文核验命令

- `SKILL.md` 原命令 `verify_evidence.py "$W/slot_plan.json" --pdf "$PAPER_PDF"` 缺必填 `--paper`
  （`verify_evidence.py:71` `required=True`，原命令 rc=2）
- 改为：`verify_evidence.py "$W/slot_plan.json" --paper "$W/paper.json" --pdf "$PAPER_PDF" --json "$O/evidence_check.json"`
  并注明 `--paper` 必填、`paper.json` 由 `extract_paper.py` / `plan_assist.py` 产出

### P1-3 `change_log` before/after 落盘

- `scripts/build_deck.py`：`--map-out` 写出的 `content_map.json` 增加 `"change_log": change_log`
  （就地编辑时 `edited` 含逐页逐占位符 `before`/`after`/`changed`/`bullets_stripped`）
- `scripts/make_result.py`：新增 `--content-map`，读取 `content_map.json.change_log` 并入
  `result.json.change_log`（逐页 before/after 展开为条目；若给了 `--content-map` 但其中无
  `change_log`，追加 `exceptions` 条目，不静默）
- `SKILL.md` / `README.md` / `references/scoring-map.md` 同步写清证据位置
  （`O/content_map.json.change_log` 与 `O/result.json.change_log`）
- 实测（自检保留产物）：`content_map.change_log.mode=in_place_edit`、`edited_pages=4`、
  逐页 changes 共 12 条；`make_result --content-map` 后 `result.change_log` 14 条，
  第 1 条组装记录、第 2 条 `deck build (in_place_edit)`、其后 12 条均带 `before`/`after`

### P1-4 `make_result.py` 按 `case.json` 对齐合同字段

- 新增 `--case`（`--case-id` 保留）：读 `case.json` 的 `output_contract`（dict/list、`fields`、
  `required` 多种形态）得到字段清单；未提供时退回内置 7 字段
- 结果根层对合同清单逐字段检查：缺的字段显式写 `null`，由原合同自检记入
  `missing/hollow` 并把 `status` 自动降为 `partial`（不冒充已交付）
- `summary` 增加 `contract_fields_source`（`case.json:<key>` / `builtin_default`）
- 实测：自定义合同 8 字段（7 标准 + `extra_field`）→ `extra_field: null` 出现在根层、
  `hollow` 计数含它、status=partial、`contract_fields_source=case.json:output_contract`；
  标准 7 字段 → `contract_missing=[]`、source 同样来自 case.json

### P2 顺手修复（低风险）

- `README.md`：包体数字更新为实测 `22 个文件 / 337,396 B / 最大 63,460 B (scripts/build_deck.py)`；
  脚本树 `extract_paper.py` 与 `plan_assist.py` 粘连行拆开；`7 步流程` → `六步流程`；
  输出表更新为真实产物（`presentation.pptx`、`preview/`、`content_map.json`、四份检查 JSON、
  `result.json` 合同字段 + 诊断字段）；`make_result` 示例补 `--case` / `--content-map`
- `README.md` 继承判据段：改为真实实现（主题语义哈希 `clrScheme` + `fontScheme` + 母版形状
  几何/填充/线色、模板⊆产物；主题字节哈希只记录、`sldSz` 不进结论）；"换过三轮" → "四轮"，
  补第四轮错法（字节哈希过 WPS 另存误伤）
- `README.md` 真实论文验证段：去掉互相矛盾的"9 条引文全部逐字核验"等具体计数，改为
  历史记录并明确"本轮未重新实跑复核"；WPS 11 页 0 溢出也标历史记录
- `SKILL.md`：包体数字更新；`make_result` 示例修正续行并补 `--case /input/case.json`
  与 `--content-map "$O/content_map.json"`；步骤 ④ 写明 change_log 落盘位置
- `references/scoring-map.md`：血缘判据、`change_log` 证据位置、四轮表述同步
- `scripts/build_deck.py`：`set_title` 工单执行标题位白名单去掉 `SUBTITLE`
  （idx=0 仅接受 TITLE / CENTER_TITLE）
- `scripts/check_inheritance.py` 注释、`scripts/selftest.py` docstring 同步新血缘判据

### 验证与包体

| 项 | 结果 |
|---|---|
| 临时副本离线自检（最终包完整拷贝） | `scripts/selftest.py --json ...` **rc=0，status=pass，8/8 阶段** |
| change_log / case 合同探针 | 见 P1-3 / P1-4；均 rc=0 |
| 包体预检 | 22 个文件（≤50）；337,396 B ≈ 329.5 KiB（≤2 MB）；最大 `scripts/build_deck.py` 63,460 B（≤500 KB）；全部 UTF-8；无 `__pycache__` / 符号链接 / 二进制 |
| 与 repo-sync 一致性 | `p2/ppt` 22/22 文件 MD5 一致 |

## 二、stats（P1）

- `bohrium/p2/stats/SKILL.md`：第 2 步示例 JSON 的 `p_value` 由 `0.0000022` 改为正确值
  `1.5978e-06`（与 `examples/analysis.example.json` 一致；旧值会导致
  `p_value_recomputes` 相对偏差 0.377 > 0.10，装配直接 rc=2 blocked）
- 其余 `SUBMISSION.md` 中提及的 `2.2e-06` 是修复对照说明（"旧值改新值"），保留正确
- 仅文档单行改动，未改代码；本轮未重跑 stats selftest（上一轮独立验收 103/103 rc=0）

## 三、dataclean（P2）

- `bohrium/p2/dataclean/V-FIXES.md`：自检命令中的本机绝对路径 `D:\Python\python.exe`
  改为 `python`（`& python tests\selftest.py --json tests\selftest-report.json`）
- `bohrium/p2/dataclean/tests/selftest-report.json`：E1 的 `detail.path` 由旧绝对路径
  `D:\波尔工作区\bohrium\p2\dataclean\examples\faulty\dictionary.md` 改为相对路径
  `examples\faulty\dictionary.md`；改后已 `json.load` 验证仍为合法 JSON
- `bohrium/p2/dataclean/SUBMISSION.md`：`references/rules.md` 行由 `R01–R16` 改为实际
  `R01–R19`（二期新增 R11–R19，与 `rules.md` 标题、`SKILL.md:189` 一致）

## 四、仓库同步

- 同步 13 个文件（ppt 9 个：GITHUB_URL.txt / README.md / SKILL.md / SUBMISSION.md /
  references/scoring-map.md / scripts/build_deck.py / scripts/check_inheritance.py /
  scripts/make_result.py / scripts/selftest.py；stats 1；dataclean 3）
- commit：`f4841d3`（父 `ff76789`），已 `git push origin main` 成功
- 推送后核验：`bohrium/p2/{ppt,stats,dataclean}` 与 `repo-sync/p2/...` 各 22/22 文件 MD5 一致，
  三包均无 `__pycache__`
