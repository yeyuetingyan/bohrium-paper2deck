# 交付前自查清单

按顺序勾。任何一条打不上勾，就不要交 —— `check.json` 会替你说出来，那时改的代价更高。

## A. 材料与输入（4 项）

- [ ] `case.json` 读到了，`case_id` 与题面一致
- [ ] 材料文件全部可读（含 PDF 的文字层），没有 `unreadable_material`
- [ ] 材料顺序与上次一致（顺序变了 `fact_id` 会全变，旧 `source_map.json` 作废）
- [ ] `task.md` 读过，且与 `case.json` 没有冲突；有冲突以题面为准并记进 `gaps.json`

## B. 正文（8 项）

- [ ] 六个小节齐全且顺序正确：Methods / Experimental Settings / Parameters / Datasets / Baselines / Reproducibility and Limitations
- [ ] 每个步骤写清**输入 / 动作 / 输出 / 判断**，且出现可执行入口（脚本名或命令）
- [ ] 正文里每个数字都能在材料里逐字找到（`numbers_verified_rate = 1.0`）
- [ ] 版本号、路径、种子、命令逐字未改
- [ ] 划分比例与划分口径都写了（谁做 train/val/test、怎么分桶）
- [ ] 对照实验写了，且每个基线都在材料里出现
- [ ] 限制写成具体失效场景（"batch_size < 8 时收益不稳定"），没有"有待进一步研究"
- [ ] 没有任何一句是从对话里抄来的说明性文字

## C. 参数表（5 项）

- [ ] 表头是 `name value unit source`，制表符分隔
- [ ] `param_candidates_uncovered` 为空（配置里的参数都进表了，或说明了为何省略）
- [ ] 每行 `source` 都是「文件:行号」
- [ ] 数值型取值与材料数字集合精确一致
- [ ] 同名参数冲突的那一行写清用了哪个值、为什么

## D. 要素、缺口与复现（6 项）

- [ ] `elements.json` 六类要素都有 `found/count/section/evidence`
- [ ] 没有 `element_absent_silent`（缺的要素必须显式标 false）
- [ ] 每个缺口在 `gaps.json` 里有 `question` 与 `action`，作者能直接照做
- [ ] 冲突项 `severity = high`
- [ ] `repro.json` 四项齐（版本 / 环境 / 种子 / 命令），检查点路径存在
- [ ] 复现命令都是材料里出现过的

## E. 来源映射（4 项）

- [ ] 每段正文都有映射（`paragraph_unmapped` 为空）
- [ ] 引文逐字取自材料，长度 ≥ 判据下限且不超过最小性上限
- [ ] `fact_id` 全部来自本轮 `facts.md`
- [ ] 引文与正文该段有实质重合（不是随便挂一条无关事实）

## F. 结论（3 项）

- [ ] `check.json.status = ok`（= 无 high 无 medium）；若为 `partial`，逐条看 `review.md` 再决定
- [ ] `result.json` 回填了 `output_contract` 的全部字段并带 `case_id`
- [ ] `review.md` 里的"待确认清单"能直接发给作者，不需要再翻译一遍
