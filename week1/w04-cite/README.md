# paper-cite — 参考文献规范化与引用补全

一份文稿 + 一份文献库 → 去重后的文献表、重排后的引用序号、GB/T 7714 引用表、引用拓扑检查，
以及可回溯的改动记录（哪些条目被合并、哪些编号被重排、哪些句子被插入了引用）。

Skill 本体是 `SKILL.md`；本文件是给人看的使用与维护说明。

## 快速开始

```bash
python scripts/run_cite.py --case /input/case.json --out /app/output
python scripts/run_cite.py --case examples/example_case.json --out /app/output --format gbt7714
python scripts/run_cite.py --case examples/example_case.json --out /app/output --insert plan.json
```

## 目录

| 路径 | 作用 |
|---|---|
| `SKILL.md` | Skill 定义：一条命令、产物、引用拓扑检查、失败模式 |
| `scripts/run_cite.py` | 一条命令：解析 → 去重 → 重排 → 制样式表 → 拓扑检查 → 写 `result.json` |
| `scripts/citekit.py` | 文献库解析（BibTeX / 纯文本）、去重判据、GB/T 7714 与 plain 格式化 |
| `scripts/paperkit.py` | 公共内核：文稿解析、引用标记识别、结果发射 |
| `examples/example_case.json` | 最小案例 |
| `examples/manuscript.md` | 样例文稿（含重复引用、悬空编号 `[12]`、从未被引的条目） |
| `examples/library.bib` | 样例文献库（含 1 条重复条目与 1 条缺 `year`） |
| `GITHUB_URL.txt` | 公开仓库链接 |

## 输入 / 输出

**输入**：文稿（`.md` 或 `.tex`）、文献库（`.bib` 或纯文本编号列表）、可选插入计划。

**输出**：`result.json`、`citation_map.json`、`references_deduped.bib`、`references_gbt7714.txt`、
`manuscript_revised.md`、`check.json`。

## 确定性

同一输入必得同一输出：去重按 DOI → 标题+年份 → 作者+年份+标题相似 的固定优先级；重排按**首次出现
顺序**；合并与重排都会写进 `citation_map.json`，可逐条复算。

## 限制

- 不做 DOI 在线核验（`uncertainty` 里会写明）；
- 不判断"这句话该不该引"：只执行 `--insert` 计划，anchor 找不到就不插；
- 不生成新的文献条目（缺字段只报告，不猜）。

## 维护

- 版本：`citekit/1.0`（2026-12-02）
- 本次改动：包体从 26 文件精简到 9 文件，只保留一条命令链与最小样例；文档改成"一条命令 + 产物 + 检查项 + 失败模式"的形状。
- 自测：`python scripts/run_cite.py --case examples/example_case.json --out /tmp/o`
  → `{"status":"partial","entries":11,"after_dedupe":10,"citations":13,"renumbered":8,"issues":3}`
