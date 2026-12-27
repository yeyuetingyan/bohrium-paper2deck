---
name: docclass
description: Organize research document libraries: inventory, metadata, tags, dedupe/version chains, deterministic rename/copy and rollback. Use when /input contains mixed papers, preprints, theses, supplements, datasets or a metadata catalog that must be organized with verifiable operations.
---

# 文献与资料自动分类

在官方环境中执行（无需先读任何文件）：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

结果写入 `/app/output/`：`result.json`、`manifest.json`、`operations.jsonl`、`rollback.json`、`report.md`、`trace.jsonl`，并在 `/app/output/library/` 生成按类别组织的副本；原 `/input` 不修改、不删除。返回码 0 = 已产出（含诚实的 `partial`）；只有什么也写不出来才非 0。

## 适用条件

- 输入为 `/input/case.json`、`task.md`、可选的 `environment/resources.yaml`，以及 `/input` 下的一批资料文件与可选 metadata/catalog（JSON/JSONL/CSV/TSV）。
- 支持 PDF（优先 `pdftotext`，失败时按可读文本回退）、txt/md 等文本资料；代码文件不纳入资料整理并记为跳过。
- 适合“批量分类、标签、命名、去重与版本区分、回滚清单”的资料管理任务；不做全文精读、翻译、写作润色或文献检索发现。

## 判定与字段约定

- `result.json` 顶层固定含 `case_id`、`status`、`summary`、`资料结果`、`操作证据`、`失败与恢复`、`selection_basis`、`omissions`、`reproducible_basis`、`sources`、`uncertainty`、`change_records`，并镜像全部 `output_contract` 声明字段（缺失值 `null` + `contract.unresolved`，不补造）。
- `资料结果`：`文件清单`、`目录结构`、`元数据`、`版本关系`、`重复文件`、`知识结构`。
- `操作证据`：`哈希`、`来源`、`权限`、`变更`、`日志`、`回滚`。
- `失败与恢复`：`跳过`、`冲突`、`无权限`、`缺失文件`、`重复`、`恢复`、`失败记录`。
- 分类规则：显式 category/type 优先；其次预印本标记、补充材料、学位论文、综述、会议、数据集、期刊论文（DOI/journal）、其他资料。
- 标签：显式 tags/keywords + 受控词表（方法/材料/研究对象/综述/实验），最多 8 个，同义去重。
- 命名模板：`{first_author}-{year}-{title_slug}-{sha8}{ext}`；缺失字段降级为 `unknown-author` / `unknown-year`，不猜测不补造。
- 去重与版本：sha256 完全相同进 `_duplicates` 保留副本；DOI/arXiv/title+year+first_author 聚类为版本链，优先正式版为 canonical。
- `omissions` 至少覆盖空窗口、无结果、来源未覆盖（仅本地输入、无实时外部检索）、权限失败、接口失败；`selection_basis.candidates` 覆盖每个条目并给出 `relevance_reason` / `filter_reason`。

## 异常处理

- 单个文件读取/复制失败不终止全流程：记入 `失败与恢复` 与 `uncertainty`，状态诚实写 `partial`，仍输出其余文件的结果与回滚清单。
- 元数据引用了不存在的源文件时只登记元数据（`indexed_only_missing_file`），不伪造文件，不计算虚假哈希。
- 整批为空时输出 `status=partial` 与空窗口 omissions，不声称已完成整理。
- 顶层异常由 `run_all.py` 捕获，不向调用方抛栈；即使失败也尽量写 `result.json`。

## 边界

- 只整理 `/input` 提供的本地文件和元数据；不访问 Zotero/出版商/外部数据库，不声称覆盖未提供的资料。
- 分类与标签是基于显式元数据与可解释关键词的保守规则，边界文档需要人工复核；缺失作者/年份/DOI 一律保留为空并标注。
- 复制到 `/app/output/library/` 是新增副本，原作者文件不被移动或删除；回滚通过 `rollback.json` 仅移除生成副本。

## 最小示例

见 `examples/minimal/`（显式示例数据，不是正式案例或固定答案）：含 `case.json`、`task.md`、`catalog.json` 与 `files/` 文本示例；README 给出调用方式与示意输出说明。
