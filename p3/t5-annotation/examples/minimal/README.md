# 最小调用示例（example，非正式案例结果）

> **示例，非正式案例结果**：`materials/article.md`、`annotations.json`、`notes.json` 是为演示接口编写的合成材料，不是平台固定案例或正式答案。`materials/article_copy.md` 是故意放置的同 sha256 重复文件，用于演示重复文件组。

## 输入

- `case.json`：`case_id` 与 `output_contract`
- `task.md`：任务说明
- `materials/article.md`：3 页合成论文，使用 `--- page N ---` 页标记
- `materials/article_copy.md`：与 `article.md` 完全相同的重复下载副本
- `annotations.json`：6 条批注（highlight×3 / underline / margin / handwriting；A3 与 A6 为重复批注）
- `notes.json`：2 个条目 / 3 claims / 1 关联 + 显式重复记录（`an_prep.py` 自动复制到 `work`）

## 调用

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
D:\Python\python.exe -B scripts\an_prep.py --input examples\minimal --work <tmp>\work
D:\Python\python.exe -B scripts\an_build.py --work <tmp>\work
D:\Python\python.exe -B scripts\an_check.py --work <tmp>\work
D:\Python\python.exe -B scripts\an_assemble.py --work <tmp>\work --out <tmp>\out
D:\Python\python.exe -B scripts\an_search.py --work <tmp>\work --query "encapsulation 82%"
```

## 示意输出（节选）

- `status: ok`；`checks_passed: 13/13`；`result.files=2`、`annotations=6`、`entries=2`、`links=1`、`duplicates=2`、`missing=0`。
- 批注类型计数：`{"highlight":3,"underline":1,"margin":1,"handwriting":1,"other":0}`；每页定位与 `anchor_ok=true`。
- 重复：`DUP1`（显式）标出 `A3/A6` 重复批注；自动检测出 `article.md`/`article_copy.md` 重复文件组。
- 知识条目：`K1` 含 C1/C2（`annotation_ids` 解析为 page 1/2 逐字引文，`quote_verified=true`）；`K2` 含 C3（page 3）；关联 `L1` `basis=shared_annotation` 指向 A4。
- 检索：`an_search.py --query "encapsulation 82%"` 返回 `K1` 命中（含证据落点）。
- 6 个输出文件：`result.json`、`knowledge_entries.json`、`knowledge_entries.csv`、`annotations.csv`、`search_index.json`、`report.md`。
- 完整实际输出见 `sample_output.md`。
