# literature-kg — 跨篇文献知识图谱 Skill

把**两篇（及以上）论文正文**整理成可回查的知识图谱：实体、关系、来源、合并裁决全部逐字绑定原文段落，并给出至少 3 个真实执行过的查询。

核心主张：**先证据，后图谱**。每个节点、每条边都能回到"哪篇论文的哪一段、哪句原文"；同名不同物、同名指标条件不同这类陷阱会被显式记为"不可合并"，而不是悄悄糊成一个结论。

## 快速开始

```bash
# 1) 确定性预处理：切段落、抽实体/关系/合并候选（不调模型）
python3 scripts/kg_prep.py --case /input/case.json --out /app/work --max-paragraphs 400

# 2) Agent 读 work/passages.md 与各候选，写四份文件
#    work/entities.jsonl  work/relations.jsonl  work/merges.jsonl  work/queries.json

# 3) 确定性核验 + 导出图谱 + 跑查询（不调模型）
python3 scripts/kg_assemble.py --case /input/case.json --work /app/work --out /app/output

# 4) 按 output_contract 交付 + 11 项交付核验（不调模型）
python3 scripts/answer_contract.py --case /input/case.json --work /app/work --out /app/output

# 5) 临时追问
python3 scripts/kg_query.py --graph /app/output/graph.json --label MAPbI3 --type neighbors
```

第 4 步是**交付层**：合同字段以真实内容写进 `result.json` 根（`graph` 是 `{nodes, edges, must_not_merge, caveats}`、`entities`/`relations`/`queries` 是列表、`check` 是指标），
跑 11 项交付核验，并给出 `graph_status`（图建得怎么样）与 `case_status`（能不能交）两个独立状态。
合同里的判断类字段必须由 Agent 在 `answers.json` 里给，否则 `case_status=blocked` 且退出码 2——**旧版"合同字段填文件名"的行为已废弃**。

本地跑通（含合成语料）：

```bash
python3 examples/make_sample_corpus.py <workdir>          # 生成两篇合成论文的四件输入
python3 scripts/kg_prep.py --case <workdir>/case.json --out <workdir>/work
python3 scripts/kg_assemble.py --case <workdir>/case.json --work <workdir>/work \
        --entities examples/example_entities.json --relations examples/example_relations.json \
        --merges examples/example_merges.json --queries examples/example_queries.json \
        --out <workdir>/out
```

## 目录

```
SKILL.md                 主文档：何时触发、协议、核验规则、边界、降级
README.md                本文件
scripts/kgkit.py         共用核：schema 宽容读取、段落切分、指标、result.json 导出
scripts/kg_prep.py       第一步：确定性切段落 + 抽实体/别名/关系/冲突候选
scripts/kg_assemble.py   第三步：核验（实体/关系/合并/查询）+ 导出图谱 + 跑查询
scripts/kg_query.py      查询器：九类查询，结果行强制带证据
scripts/answer_contract.py 第四步：按 output_contract 交付内容 + 11 项交付核验 + 双状态
scripts/compare_baseline.py 按登记口径复算两臂增益（不给 --truth 时拒绝自证）
tests/selftest.py        27 项断言：真跑全链路 + 9 类故障注入 + 5 项对照矩阵 + 降级
tests/selftest-report.json 最近一次自检结果
docs/BASELINE_PROTOCOL.md 对照基线口径（先登记后跑，含指标方向与判定规则）
bench/run_matrix.py      对照矩阵：本 Skill vs「抽完就交」基线，同输入同判据
bench/RESULTS.md         矩阵结果（含两臂指标表与复算命令）
bench/result.json / bench/compare.json 可再生成的产物
references/entity_types.json  受控实体类型（8 类）
references/relation_vocab.json 受控关系词表（14 个有向关系）
references/field-dictionary.md 四份输入文件与导出字段的完整定义
references/evidence-rules.md   证据与位置的检查项清单（级别 + 怎么过）
references/merge-rules.md      合并/不合并的判断标准与四类陷阱
references/query-templates.md  九类查询的参数模板
examples/make_sample_corpus.py 合成两篇论文语料（含四个对齐陷阱）
examples/example_case.json     示例 case.json
examples/example_entities.json / example_relations.json / example_merges.json / example_queries.json
examples/example_rejected.json 6 条「故意被拒」样例（每条写明预期命中哪个检查）
```

## 已验证的行为（合成语料，两篇 26 段）

| 场景 | 结果 |
|---|---|
| 正常样例 | `status=ok`，19 节点 / 9 边 / 7 查询，`evidence_verified_rate=1.0`、`relation_vocab_rate=1.0`，0 high / 0 medium |
| 别名合并（MAPbI3 ↔ CH3NH3PbI3、XRD ↔ X-ray diffraction…） | 合并裁决全部有位置证据，跨篇合并显式 `cross_paper` |
| 同名指标条件不同（两篇的 T80 分别在 45% / 85% RH 下） | 判 `keep_separate`，写进 `graph.json.must_not_merge` |
| 同名不同物（一篇的 MA = methylamine，另一篇的 MA = methylammonium） | 判 `keep_separate` 并说明理由 |
| 跨篇趋势相反（湿度致衰减 vs 封装后 1000 h 不衰减） | 作为冲突保留并逐篇给证据，不做平均 |
| 故意被拒的 6 条坏样例 | `relation_quote_not_found`、`condition_from_other_source`、`relation_not_in_vocab`、`relation_quote_too_short`、`merge_across_conditions`、`merge_without_evidence` 全部按预期命中 |
| 材料缺失 / 读不动 / 无段落 | `prep.json` 写 `reason` + `hint`，退出码 2（不写半张图谱） |

### 对照增益（同输入、同版本、同判据，可复算）

| 指标 | A 本 Skill | B「抽完就交」基线（词表外关系 + 引文掏空 + 条件全丢） |
|---|---|---|
| `relation_vocab_rate` | **1.0** | 0.0 |
| `evidence_verified_rate` | **1.0** | 0.0 |
| `conditions_kept_rate` | **0.3333** | 0.0 |
| `queries_with_results` / `with_evidence` | **7 / 6** | 6 / 5 |
| `issues_high` / `issues_medium` | **0 / 0** | 226 / 25 |
| 核验通过 | **10/10**（`complete`） | 6/10（`incomplete`） |

两臂共用同一份实体与合并裁决，差别只在「关系是否在受控词表内、引文能否回查、条件是否保留」这三件事；
**基线的实体与关系条数反而更多**（43 / 113 vs 19 / 9）——条数不是主指标，能回查才是。
口径见 `docs/BASELINE_PROTOCOL.md`，结果与复算命令见 `bench/RESULTS.md`。

## 边界

- 不做语义级判断：不评价结论科不科学，只保证"这条边有原文依据、方向与条件与原文一致"。
- 不推断未报告的数据：本包无图像像素、补充附件与底层实验数据。
- 不补造输入材料以外的对象；不替 Agent 决定合并，只把候选与依据摆出来并如实记账。
- 位置是**组织方 JATS 段落 ID**，不是 PDF 页码。

## 依赖

Python ≥ 3.9，仅标准库；`references/` 下两个 JSON 词表可直接替换为领域版本。

## 30 秒演示（现场抓错）

```bash
python demos/fail_demo.py
```

真跑一遍自检（不是录像）：先跑正常路径，再把"故意改坏"的反例逐条打出来 ——
每个反例都对应一个核验项，证明**这套东西会自己发现错**，而不是等评审替它发现。

想看更狠的手工版：把 `examples/` 里某个数字改掉、或删掉一段必须保留的内容，
按上面的流程再跑一次交付脚本，就会看到 `blocked` + 退出码 2。
