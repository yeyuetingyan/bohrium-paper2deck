# 最小调用示例 / Minimal call

一组真实输入、真实命令、真实输出。**下面所有数字都是本次运行打印出来的**，不是示意编造
（重跑一次，`material_chars` 与 `wall_time_s` 会因环境而略有不同）。

输入文件（本目录）：

- `example_case.json` —— 合成案例：`case_id: synth-w08-0001`，合同 7 个字段（`introduction`
  `claims` `contributions` `groups` `citation_map` `check` 必填，`review` 选填）
- `example_material.md` —— 事实底稿（带 `[n]` 引用标记）
- `example_bibliography.bib` —— 12 条文献

## 1. 读案例（确定性）

```bash
$ python scripts/prepare_case.py --case examples/example_case.json --work /app/work
{"status": "ok", "case_id": "synth-w08-0001", "material_chars": 1952,
 "bibliography_entries": 12, "contract_keys": 7, "missing": 0}
```

产出 `case_view.json` / `bibliography.json` / `facts.md`（带行号，供阅读与引用）/
`material.txt`（原文，逐字引用的比对语料）/ `prep.json`。

## 2. 写稿（唯一需要模型的一步）

在 `/app/work` 里写出 `introduction.md`、`claims.json`、`groups.json`、`gaps.json`、
`contributions.json`、`citation_map.json`。本目录的 `example_introduction.md` 等 6 个文件
就是这样一份**示意输出**（标为示例），下面第 3、4 步把它当作写稿结果来跑。

## 3. 写稿方自检（确定性）

```bash
$ python scripts/verify_intro.py --introduction examples/example_introduction.md \
    --claims examples/example_claims.json --citation-map examples/example_citation_map.json \
    --groups examples/example_groups.json --material /app/work/material.txt \
    --json /app/work/check.json
{"schema": "intro-precheck/1.0", "introduction": "example_introduction.md",
 "sections_missing": [], "citations_total": 28, "citations_unresolved": [],
 "claims": 15, "claims_bad_evidence": 0, "groups": 6, "errors": [], "warnings": [], "ok": true}
```

## 4. 交付与核验（确定性）

```bash
$ python scripts/deliver.py --case examples/example_case.json --work /app/work --out /app/output
{"writing_status": "ok", "case_status": "complete", "checks_passed": 10, "checks_total": 10,
 "hard_failed": [], "soft_failed": [], "contract_fields": 7}
```

`/app/output/result.json` 的顶层键（合同字段**在根上也镜像一份**）：

```
bibliography_entries  case_id  case_status  check  citation_map  claims  contributions
evidence  gaps  groups  introduction  material_chars  missing_information  optional_absent
primary_result  schema  uncertainty  verification  writing_status
```

七个合同字段的类型（**内容是内容，不是文件名**）：

```
introduction: dict   claims: dict   contributions: dict   groups: dict
citation_map: dict   check: dict    gaps: dict
```

## 5. 自检这个 Skill 本身

```bash
$ python scripts/selfcheck.py
{"checks_total": 25, "checks_passed": 25, "failed": [], "wall_time_s": 2.15}
```

25 条断言 = 快乐路径（含"合同字段必须是内容"与"上面第 1–4 步真的跑得通"）+ 5 组注入故障
（删证据 / 伪造引文 / 无法解析的 `\cite{}` / 分组缺 `compare_on` / 贡献缺锚点，每条都必须
让**它自己的**检查变红）+ 3 条降级（缺 case、缺材料、空工作区，都必须非 0 退出并给出理由）。
报告写在 `execution/results/selfcheck.json`。
