# SUBMISSION · 科研选题与创新性评估（t8-topicselect）

## 好任务

科研立项前需要同时回答：问题能否检验、别人做到哪一步、自己的增量在哪里、现有条件能否做成。常见 Agent 输出看似完整却把“检索不到”写成“尚无人研究”、把旧方法当创新、可行性只给一句“可行”。本作品把五要素问题定义、证据矩阵、材料边界内的创新覆盖、条件化可行性与冲突证据组织成可复核的结构化产物。

## 好作品

官方环境中一条零参数命令：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

自动读取 case.json/task.md/文献记录，输出 `result.json`（含 `研究产物`/`证据矩阵`/`不确定性`、`selection_basis`、`omissions`、`reproducible_basis`、case_id 与全部 output_contract 字段）、`evidence_matrix.json`、`evaluation_report.md`、`trace.jsonl`。关键约束：缺失要素/字段为 null 并列 missing；创新覆盖只限提供材料、不宣称全球新颖性；冲突证据单列；可行性逐项列前提与失败风险。

## 好效果

作者自检与独立盲验覆盖：支持/相反证据、无关文献排除、缺失元数据、未覆盖创新陈述、缺失可行性前提、空输入、负向注入与变异检测。**不写实测分数或与基础 Agent 对比数字**；平台对照与评分由组织方生成。可核验性体现在每条判断都有 evidence_locator/quote 与 source_file/sha256 回链，缺失与冲突单列。

## 运行合同对齐

- 零参数默认 `/input`/`/app/work`/`/app/output`；兼容显式参数，异常不抛栈、诚实 partial/failed。
- `result.json` 镜像全部 `output_contract` 字段（null + `contract.unresolved`），含 `sources`、`uncertainty`、`change_records`；纯文本标准库，无外部网络、无凭证。
