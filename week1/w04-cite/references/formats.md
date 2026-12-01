# 输入格式与 GB/T 7714—2015 输出规范

本文写清 `cite-manager` 支持读什么、写什么，以及每条格式规则的依据。规则实现见
`scripts/citekit.py`（`load_library`、`format_gbt7714`、`norm_doi`、`doi_ok`）。

## 1. 稿件（manuscript）

| 扩展名 | 读法 | 输出 |
|---|---|---|
| `.md` / `.txt` | 直接读 UTF-8 文本 | `manuscript_revised.md` / `.txt`（同扩展名） |
| `.tex` | 直接读；`\cite{key}`、`\citep`、`\citet` 单独识别 | `manuscript_revised.tex`（不动正文，只按需插入/合并 `\cite{}`） |
| `.docx` | 读 `word/document.xml` 的段落文本（不依赖 python-docx） | `manuscript_revised.md`，**原 `.docx` 不改**，回填由人工执行 |

正文里被识别的三类引用标记：

| 类型 | 形态 | 处理 |
|---|---|---|
| 数字制 | `[1]`、`[1,3]`、`[1-3]`、`[1–3]` | 按首次出现重排新号、压缩连续区间 |
| 著者-出版年 | `(Vaswani et al., 2017)`、`（王强，2020）` | 只做解析与匹配核验，**不重排** |
| LaTeX | `\cite{key}`、`\cite{a,b}` | 不改正文；输出按首次引用排序的 `.bib` 与 key→序号映射 |

## 2. 文献库（library）

| 来源 | 识别方式 |
|---|---|
| BibTeX `.bib` | `@type{key, field = {value}, ...}`，字段大小写不敏感，支持 `{}` 与 `""` |
| RIS `.ris` | `TY  - JOUR` / `AU  -` / `TI  -` / `PY  -` / `DO  -` 行式记录 |
| 编号制文本 | 以 `[n]`（或 `n.`、`n、`）起条，续行并入上一条；用 `作者. 题名[J]. 刊名, 年, 卷(期): 页.` 启发式抽取 |

抽取不到的字段**留空**，并在 `check.json.missing_fields` 里点名（文章/图书/会议录要求
`author`、`title`、`year`；其余类型只要求 `title`）。

## 3. 输出：GB/T 7714—2015（顺序编码制）

```
[1] BAHDANAU D, CHO K, BENGIO Y. Neural machine translation by jointly learning to align
    and translate[C]//Proceedings of ICLR. 2015. DOI: 10.48550/arXiv.1409.0473.
```

| 规则 | 做法 |
|---|---|
| 西文作者 | 姓全大写，名取首字母缩写：`VASWANI A, SHAZEER N` |
| 作者数 > 3 | 取前 3 位后加 `, et al` |
| 中文作者 | 用全角逗号/顿号分隔，不缩写 |
| 文献类型标识 | `[J]` 期刊、`[M]` 专著、`[C]` 会议录、`[D]` 学位论文、`[P]` 专利、`[S]` 标准、`[R]` 报告、`[Z]` 其他 |
| 期刊 | `刊名, 年, 卷(期): 起页-止页.` |
| 会议 | `会议名//论文集名. 出版地: 出版者, 年: 页.` |
| DOI | 统一写成 `DOI: 10.xxxx/...`（前缀大小写归一，去掉 `https://doi.org/`） |
| 缺失字段 | 留空，不编造；该条在 `check.json` 里报 `missing_fields` |

同一条目在文末表中的位置：被正文引用的按**新编号**升序；正文没有引用标记的条目另起一段
（`# 以下条目在正文中没有引用标记…`）以 `— ` 前缀保留，**不参与编号、不丢条目**。

`--format plain` 输出简化形态（`作者. 题名. 刊名, 年.`），只用于对照，不用于投稿。

## 4. 不确定与不可做的事

- **不联网**：DOI 只检查形态（`10.` 前缀 + 合法字符）与条目间一致性，不验证真实存在性。
- **不判断该不该引**：只有含数字、百分比或"显著/提高/降低/优于/significantly/increase/outperform"
  等断言却没有标记的句子被列进 `check.json.candidates_needing_citation`，供人工确认。
- **不做著者-出版年制的字母序重排**（如 APA 排序），该样式只做解析与匹配核验。
- 复杂英文姓名（复姓、粒子、缩写混排）可能切分不准，建议抽查文末表前 5 条。
