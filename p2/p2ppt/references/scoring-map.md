# 评分对照：每个评分点由哪个文件/字段作证

题面只给维度与分值，不给分档。下表是**本 Skill 自己的对照**：
哪一条评分点由哪个产物、哪个字段、哪次实测支撑。写 SUBMISSION 时照这张表取证据，
**没有做过的检查不列**。

## 实际效果 40 分

| 评分点 | 分值 | 作证产物 | 具体字段/检查 |
|---|---|---|---|
| 任务完成度 | 15 | `out/presentation.pptx` + `out/evidence_map.json` | `content_map[]` 页级主张；`slides[]` 每页 `role` 齐全；`evidence` 条数=要点数 |
| 结果正确性 | 15 | `out/evidence_report.json` | `citation_exists` / `quote_grounded` / `number_provenance` / `unit_integrity` / `schematic_not_shown_as_data` 五条 hard 闸门的 `status` 与 `violations`；soft 项单列 `severity` |
| 结果完整性 | 5 | `out/result.json` | `mainline`（四拍）、`content_map`、`evidence_map`、`export_artifact`、`notes_review`、`compliance_checks`、`rerun` 全非空 |
| 结果可核验性 | 5 | `evidence_map.json` + `check.json` + `rerun.json` | 每条证据带 `page`+`quote`+`grounding`；`layout_fingerprint` 供他人复跑比对 |

## 使用增益 25 分

| 评分点 | 分值 | 作证方式 |
|---|---|---|
| 质量增益 | 15 | 闸门是可执行的：把要点文字改成论文里没有的数字（31.7%）→ `number_provenance` 点名；把单位改成 A → `unit_integrity` 点名。**这些在 `tests/selftest.py` 里是实测过的负向注入**，不是声明 |
| 效率增益 | 5 | 一条命令跑完 9 步（`run_all.py`，含覆盖闸门；有工单时多一步 `workorder_run`）；`plan_assist.py` 可从论文模型生成合格骨架，模板/起始稿件/工单自动发现，人工只需审计划与 `plan_check.json` 的 fail 项 |
| 增益可验证性 | 5 | `rerun.json`：命令序列 + 输入 sha256 + 产物 sha256 + `layout_fingerprint`（字节不可复现，版式可复现，验证命令随记录给出） |

## 创新增益 15 分

| 评分点 | 分值 | 本 Skill 的做法 |
|---|---|---|
| 新增能力 | 5 | 页级证据映射是**独立文件**且五道 hard 闸门可执行：编号存在性、引文落地、数值溯源、单位一致、示意图守卫；另支持起始稿件就地编辑与 workorder 工单执行 |
| 方法改进 | 5 | 单位按**列**比对（避免 `A ⊂ mA/cm2` 假通过）；引文支持折行兼容；示意图判定图注优先于上下文 |
| 创新证据 | 5 | 每条判据都能被负向注入推翻，且这些注入写在 `tests/selftest.py` 里可复跑；`references/*.md` 记录了每处判据被推翻后的改法 |

## 可靠体验 10 分

| 评分点 | 分值 | 作证方式 |
|---|---|---|
| 调用与易用性 | 3 | `SKILL.md` 的 Workflow 六步照抄可跑；`run_all.py` 一键 |
| 运行稳定性 | 4 | 无 LibreOffice → WPS COM → PowerPoint COM → 几何重放，四段降级链；渲染器缺失时 `render_status=degraded_model_render` 并写进 `exceptions`（hard → `partial`） |
| 异常处理 | 3 | 论文缺失/PDF 无文本层/模板损坏/字体缺失/页数冲突/起始稿件打不开或页数不符/workorder 被拒，逐一在自检里有注入用例；hard 失败降 `partial`、soft 失败保持 `ok` 并列入 `exceptions`，**不假装成功也不冤枉成功** |

## 生态贡献 10 分

| 评分点 | 分值 | 作证产物 |
|---|---|---|
| 文档完整性 | 3 | `README.md`（依赖、版本、路径、限制）+ `references/`（计划字段、证据规则、主线判据、本表） |
| 资源可复用性 | 4 | 计划 schema、证据 schema、样例论文与样例计划、自检脚本都可直接换案例复用（值来自 `case.json`，不硬编码） |
| 分享推广价值 | 3 | `SUBMISSION.md` 三块 + GitHub 公开链接 |

## 明确不计入

- GitHub 链接 5 分：由提交方（主 agent）负责推送，本包只提供 `GITHUB_URL.txt`。
- 平台白板对照：由平台生成，本包不假装有对照结果。
