# t7-docclass（文献与资料自动分类）

## 调用

官方 Skill 安装在 `/skills/weekly-skill` 时，无需先读文件，一条零参数命令：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

默认输入 `/input`、工作 `/app/work`、输出 `/app/output`；兼容 `--input/--work/--out`，本地测试可用环境变量 `DOCLASS_INPUT` / `DOCLASS_WORK` / `DOCLASS_OUT` 覆盖。

## 输入

- `/input/case.json`（`case_id`、可选 `query/topic/title`、`output_contract`）
- `/input/task.md`（任务说明）
- 可选 `/input/environment/resources.yaml`
- `/input` 下资料文件（PDF/txt/md 等）与可选 catalog（JSON/JSONL/CSV/TSV，记录 filename/path/title/authors/year/journal/doi/arxiv_id/category/tags 等）

## 输出（`/app/output`）

| 文件 | 内容 |
|---|---|
| `result.json` | `case_id`、全部 `output_contract` 字段、`资料结果`、`操作证据`、`失败与恢复`、`selection_basis`、`omissions`、`reproducible_basis`、`sources`、`uncertainty`、`change_records` |
| `manifest.json` | 文件清单、重复组、版本组、目录结构 |
| `operations.jsonl` | 每个复制/改名操作（源/目标/哈希/回滚动作） |
| `rollback.json` | 仅移除生成副本的回滚清单（原文件未修改） |
| `report.md` | 人读报告 |
| `trace.jsonl` | 四步轨迹（prep/classify/organize/assemble）及产物定位 |
| `library/` | 按类别组织的实际副本，重复件在 `library/_duplicates/` |

## 方法

1. 盘点 `/input`，跳过控制文件；读取 metadata/catalog 与物理文件并计算 sha256。
2. 每份文件生成分类依据、受控标签、缺失字段清单；不补造作者/年份/DOI。
3. sha256 判重、DOI/arXiv/title+year+author 建版本链；副本保留不删除。
4. 按 `{first_author}-{year}-{title_slug}-{sha8}{ext}` 命名并复制到 `library/<category>/`，写操作与回滚清单。
5. 汇总题面要求的三块结果与必填字段；记录 omissions、uncertainty 与默认/规则性变更。

## 适用条件与限制

- 面向资料管理（分类、标签、命名、去重、版本、批量整理、回滚）；不做单篇精读/翻译/写作/文献检索发现。
- 仅读取本地 `/input`，不发起网络；PDF 文本提取依赖本机 `pdftotext`，不可用时回退读取可解码文本并诚实记录。
- 输出副本不修改原输入；缺失元数据与失败项如实标注，边界分类需人工复核。

## 版本与依赖

- 脚本版本：`1.0-2026-12-26`；Python 3 标准库，无第三方依赖（`pdftotext` 为可选系统工具）。
- 脚本：`scripts/common.py`、`scripts/engine.py`、`scripts/run_all.py`；自检：`tests/selftest.py`。

## 最小调用示例（示意）

见 `examples/minimal/`；示例数据明确标注为示例，运行方式：

```bash
python scripts/run_all.py --input examples/minimal/input --work /tmp/docclass/work --out /tmp/docclass/out
```

`examples/minimal/README.md` 说明预期结构与示意输出，不是正式案例结果或固定答案。
