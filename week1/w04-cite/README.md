# CiteManager：参考文献与引用管理 Skill

核验并重排学术稿件的引用：解析 BibTeX / RIS / 编号制文献表，按首次出现重排顺序编码制编号，按 DOI 与题名去重，按 GB/T 7714—2015 生成文末表，并检出悬空引用、未被引用条目与元数据缺失。属于玻尔产品周赛北化分站赛第一期「写作04｜参考文献与引用管理」参赛作品。

## 1. 适用条件

- 输入有稿件与文献库（至少其一），要求核对引用或整理文献表；
- 关心编号连续性、正文与文末表一致、重复条目、格式规范、字段缺失；
- 不适用：需要判断"这句该引哪篇"的学术判断；需要联网核验 DOI 真实存在；著者-出版年样式的字母序重排。

## 2. 依赖

| 组件 | 版本 | 用途 |
|---|---|---|
| Python | ≥ 3.9 | 运行 |
| 标准库 | — | BibTeX/RIS 解析、去重、格式化全部自实现 |
| `pymupdf`（仅 `paperkit` 的 PDF 分支用到） | ≥ 1.23 | 若稿件来自 PDF 抽取时需要 |

本 Skill 的引用流程**不联网、不依赖第三方文献库**。

## 3. 调用

```bash
python scripts/run_cite.py --case /input/case.json --out /app/output
python scripts/run_cite.py --manuscript paper.md --library refs.bib --out out
python scripts/run_cite.py --manuscript paper.tex --library refs.bib --format plain --out out
# 需要插入引用（计划由人/Agent 给，落点与重排自动化）
python scripts/run_cite.py --manuscript paper.md --library refs.bib --insert insert.json --out out
```

`case.json` 字段容错见 `SKILL.md`；`--library` 可重复传入多个库文件。
`insert.json` 模板见 `templates/insert-plan.md`，schema 见 `schema/insert.schema.json`。

## 4. 产物

| 文件 | 说明 |
|---|---|
| `manuscript_revised.md/.tex/.txt` | 重排编号后的稿件；docx 输入转为 md |
| `references_gbt7714.txt` | GB/T 7714—2015 文末表，按新编号排序 |
| `references_deduped.bib` | 去重后的 BibTeX（字段互补合并后的结果） |
| `citation_map.json` | 旧号→新号、合并依据、插入记录（`insertions`）、未解析引用 |
| `check.json` | 悬空引用、未被引用、重复 DOI、字段缺失、插入锚点失败、待补引用候选 |
| `result.json` | 结构化结果与产物哈希 |

## 4.1 文件地图

```
SKILL.md                     技能入口（触发条件、输入、规则、异常、限制）
METHOD.md                    方法论：三段式、三个关键机制、与已有方案的边界
README.md                    本文件
GITHUB_URL.txt               仓库链接
scripts/
  run_cite.py                流程主脚本（解析→去重→插入→重排→格式化→检查→组装）
  citekit.py                 解析 / 去重 / 重排 / GB/T 格式化 / 一致性检查
  paperkit.py                case 读取、文本归一化、产物哈希与 result 组装
  compare_baseline.py        按对照协议算 gain_verified
docs/
  WORKFLOW.md                六步工作流 + 三处必须人工确认 + 时间预算
  ERROR_HANDLING.md          退出码语义 + 四层异常表 + 三条"不要做"
  BASELINE_PROTOCOL.md       对照实验三硬约束 / 指标 / 预登记判定规则
checks/checklist.md          交稿前 32 项核对
references/rubric-map.md     五维 rubric → 实现 → 可核验文件
templates/                   插入计划 / 去重裁决记录 / GB/T 7714 速查
schema/                      insert.schema.json、check.schema.json
examples/                    合成稿件、刻意做乱的文献库、case 与预期形态
tests/                       selftest.py（33 项断言）、自检报告、对照真值样例
requirements.txt             可选依赖说明（核心只用标准库）
```

## 4.2 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
# {"summary": {"checks": 33, "passed": 33, "failed": 0}, "failed": []}
```

33 项断言 = 自带样例基线 + 八组构造输入（证明检查器会拦）+ 三条降级路径。改动脚本后必须先过它。

## 5. 方法要点

1. **原编号语义**：`[n]` 指文献库第 n 条（去重前），去重后通过 `old_index`/`aliases` 仍能落位；
2. **重排**：首次出现定序，区间压缩（`[1,2,3]`→`[1-3]`），只动标记不动句子；
3. **去重**：DOI → 题名相似度 ≥0.90 且同年 → 首作者+年，三档判据，逐一记录依据；
4. **GB/T 7714—2015**：姓氏大写、名缩写、>3 人 `et al`/`等`、类型标识、卷期页、DOI 形态；
5. **检查**：悬空引用（错误级）、未引用条目（警告级）、重复 DOI（错误级）、字段缺失（警告级）；含数字断言却无引用的句子进入候选清单；
6. **插入（可选）**：`--insert` 接收人给的"锚点→文献 key"计划，工具插在锚点后第一个句末标点之前、合并已有标记、参与重排、写 `citation_map.json.insertions`；锚点不唯一或找不到报 `insert_anchor_not_found` 而不是猜。

## 6. 实测记录（合成样例，非正式案例）

样例刻意做乱：11 条文献（1 条重复、1 条缺年份、2 条未被引用）、正文 13 处引用（1 处悬空 `[12]`）。

| 指标 | 结果 |
|---|---|
| 去重 | 11 → 10（DOI 相同，`10.48550/arXiv.1706.03762`） |
| 重排 | 8 条被引用，按首次出现编号 1–8 |
| 悬空引用 | `[12]` 保留原样并报错 |
| 未被引用 | 2 条（含缺年份条目） |
| 输出 | 文末表 8 条、BibTeX 8 条、映射 8 行 |

## 7. 限制

- DOI 只查形态（`10.\d{4,9}/...`）与跨条目一致性，不联网验证存在性；
- 英文复姓、姓名缩写混写时切分可能不准，需抽查前 5 条作者；
- docx 只读不写，改稿需按 `citation_map.json` 回填；
- 编号制纯文本文献表的字段抽取是启发式的，抽不到的字段留空并在 `check.json` 报缺失；
- 不对"引用是否支持该论断"下结论，只输出需要人工确认的候选句。

## 8. 维护

- 版本 `citekit/1.0`（2026-11-25）；解析与格式化在 `scripts/citekit.py`，流程与产物在 `scripts/run_cite.py`；
- 新增文献类型只需扩展 `TYPE_TAG` 与 `format_gbt7714` 的分支；
- 已知用例：合成稿件 + BibTeX（11 条），验证去重、重排、悬空、未引用、GB/T 输出。

## 30 秒演示（现场抓错）

```bash
python demos/fail_demo.py
```

真跑一遍自检（不是录像）：先跑正常路径，再把"故意改坏"的反例逐条打出来 ——
每个反例都对应一个核验项，证明**这套东西会自己发现错**，而不是等评审替它发现。

想看更狠的手工版：把 `examples/` 里某个数字改掉、或删掉一段必须保留的内容，
按上面的流程再跑一次交付脚本，就会看到 `blocked` + 退出码 2。
