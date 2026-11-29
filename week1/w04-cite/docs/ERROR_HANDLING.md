# 异常与降级处理

## 1. 退出码语义（重要，非直觉）

`run_cite.py` 在**材料不可用**时也**退出 0**。

理由：平台 runner 以产物为准——它读 `result.json` 的 `status` 与 `artifacts`，若脚本以非零码退出，runner 会把整个 submission 记成失败，连"我明确告诉你为什么不行"的机会都没有。所以这里的选择是：

| 情形 | 退出码 | `result.json.status` |
|---|---|---|
| 一切正常 | 0 | `ok` |
| 有悬空引用 / 未被引用 / 去重后仍重复 / docx 未回写 | 0 | `partial` |
| 文献库缺失、为空、或稿件缺失 | 0 | `failed` |
| 参数本身错（`--out` 不可写等） | 非 0 | 无（未进入流程） |

**判读顺序：先看 `status`，再看 `check.json.issues`，最后才看 stdout。** stdout 只是一行摘要。

## 2. 材料层（输入问题）

| 情况 | 表现 | 处理 |
|---|---|---|
| 稿件找不到 | `status=failed`，`uncertainty` 记 `manuscript not found` | 检查 `case.json` 字段名与相对路径；`/input` 下文件名大小写 |
| 文献库找不到 | `status=failed` | 同上；文献库可能是列表（只取第一个可解析的） |
| 文献库为空文件 / 只有注释 | `status=failed`，`uncertainty` 记 `no bibliography parsed` | **不重排**：空库重排会把正文编号全改坏 |
| 文献库格式不认识 | 尝试编号制文本启发式；仍失败则 `failed` | 把 `.ris`/`.bib` 转成标准 BibTeX 再跑 |
| 稿件是 `.docx` 且未装 `python-docx` | 报导入错误，退出非 0 | `pip install python-docx` |
| 稿件是扫描 PDF | 不支持 | 先 OCR 成文本；本 Skill 不处理 PDF |

## 3. 解析层

| 情况 | 表现 | 处理 |
|---|---|---|
| BibTeX 条目括号不平衡 | 该条被跳过，`n_entries` 少于预期 | 用 `bibtex-tidy` 先修语法；脚本不做语法修复 |
| 编号制文献表条目跨行 | 以 `[n]` 起条，续行并入上一条 | 若首行没有 `[n]`，整表可能只抽到 1 条——检查表头是否有干扰 |
| 一条 BibTeX 里多个 `@`（粘连） | 后面的条目丢失 | 手动在 `@` 前补 `}` 换行 |
| LaTeX 稿件里 `\cite{a,b}` | 拆成多个 key，不改正文 | 属正常路径 |
| 中文作者姓名（`张三`） | 不缩写，用`，`与`等` | 属正常路径；`et al` 不用于中文条目 |

## 4. 判定层（`check.json.issues`）

| `kind` | `level` | 含义 | 该怎么处置 |
|---|---|---|---|
| `dangling_citation` | error | 正文引了文献表里没有的号 | 补条目（人来补）或删标记（作者确认）；**不要**让工具猜 |
| `uncited_entry` | warn | 文献表有条目从未被引用 | 作者确认是否漏引；投稿前多会被要求删除 |
| `missing_fields` | warn | 条目缺必需字段（文章需作者/题名/年） | 补字段；`detail` 给出 `index` 与 `missing` 列表 |
| `duplicate_doi` | error | 去重后仍有同 DOI 两条 | 说明三档判据没合上（多半字段差异过大），人工合并 |
| `doi_syntax` | warn | DOI 形态不合法（不是 `10.xxxx/...`） | 改形态；**不**联网核验存在性 |

`error` 出现 → `status=partial`。**`partial` 不是失败**，它表示"跑完了，但有需要人处理的问题"，产物齐全。

## 5. 输出层

| 情况 | 处理 |
|---|---|
| `--out` 目录不存在 | 自动创建 |
| `--out` 不可写 | 非零退出（未进入流程） |
| 重跑覆盖 | 直接覆盖同名文件；`citation_map.json` 会变，需要对比就自己备份 |

## 6. 三条"不要做"

1. **不要在文献库为空/解析失败时让脚本继续重排。** 会让正文编号全错，且看起来正常。
2. **不要用"删掉悬空标记"来消灭 error。** 那是改变作者意图。
3. **不要相信 DOI 存在性。** 本 Skill 只查形态，`uncertainty` 里已写明。

## 7. 复现一份失败现场

```bash
# 缺文献库 → status=failed
python scripts/run_cite.py --manuscript examples/manuscript.md \
  --library /nonexistent.bib --out /tmp/f1
python -c "import json;print(json.load(open('/tmp/f1/result.json'))['status'])"   # failed

# 空文献库 → status=failed，且正文不动
: > /tmp/empty.bib
python scripts/run_cite.py --manuscript examples/manuscript.md \
  --library /tmp/empty.bib --out /tmp/f2
```

这两条都被 `tests/selftest.py` 的 `degrade_no_library` / `degrade_empty_library` 覆盖。
