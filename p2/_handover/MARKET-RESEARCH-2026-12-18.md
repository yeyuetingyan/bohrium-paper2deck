# 市场调研：公开高分提交与可复用 Skill 参考（2026-12-18）

## 0. 结论先说

这轮调研能直接转化成 R2 改动的，不是“找几份高分答案抄结构”，而是四件事：

1. **G01 是最大的题面错位**：题面明确要求“指导 AI 调用生图模型”，我们的 `SKILL.md` 却写着“不用扩散/生图模型”“不处理位图/PDF 输入”。公开最高分（84.5、84.25、82.5）全部围绕“样式锁 / 素材映射 / 生图协议或配置”组织，至少两份带 `image_model` 协议或 `image_gen_client.py`。这是功能与题面双缺口，优先级最高。
2. **dataclean 的宽表是明确功能缺口**：我们自己的 `SKILL.md` 承认“宽表未支持”，而题面专门提到宽表列名缩写；公开 74.67 分的提交里出现 `project.py`、`reconcile.py`、`delivery.py`、`tableio.py`，结构上就是在做投影/长宽转换/对账。这一项不需要猜隐藏案例，题面已经给了依据。
3. **高分的共同点不是文件多，而是“可执行契约 + 独立检查 + 模板/示例 + 诚实状态”**。同一道题里，top 与 low 在 `verify/check`、`templates`、`schema`、`examples` 上分化明显（尤其 mda：references 90%/46%，templates 50%/8%）；但 p2ppt 的 top 反而文件更少、示例更少（top 平均 12.5 vs low 16.2），说明不能机械堆文件。真正值得补的是**能被运行、能被核验的契约资产**。
4. **PPT 三题的天花板是 83，且 83 分可以由 11–17 个文件的包拿到**。我们的检查器已经很重（溢出、占位符、渲染、继承、数字溯源），现在更缺的是“工单/证据覆盖闸门 + 输入自动发现 + schema/模板/金标准夹具 + 占位符残留扫描”这类**评测者一眼能验证的契约件**，而不是再加一个长文档。

> 本轮只做了调研与报告，**没有改动任何提交包，也没有提交**。平台目前仍是 12-17 的 `pending_review / evaluation_error` 状态；最新公开出分记录停在 2026-12-17 05:18 UTC（G01 75.75），论坛 #219 在 2026-12-18 01:45 UTC 仍有统一重评请求，未见恢复公告。

---

## 1. 调研范围与证据强度

### 1.1 公开榜单/manifest

- 范围：二期 8 道 active 题（dataclean / stats / viz / mda / G01 / p2ppt / ppt2 / ppt）的公开 attempts，每道取最近 50 条；其中已出分的前 15 条与后 15 条，逐条取 `/api/attempts/<id>/bundle/manifest`。
- 数据文件：`bohrium/tmp/market-research-2026-12-18/`（`*-top50.json`、`manifests/*.json`、`manifests/*-low.json`、`our-manifests.json`）。
- 边界：manifest **只暴露文件路径、数量、`provenance`、`skills` 等元数据**；`/api/attempts/<id>/bundle` 对公开高分提交返回 404，拿不到内容；平台也不返回逐案例分和 rubric 明细。因此下面关于“为什么高分”的说法是**相关性观察与外部参考的交叉印证**，不是因果证明。
- 注意：部分 83 分提交来自 11 月第一期（如 p2ppt 73247 / ppt2 73211 / ppt 73207），二期分数分布不完全等同；但同一挑战的评分契约连续，路径结构仍有参考价值。

### 1.2 外部参考

| 参考 | 我们实际读到的内容 | 可借鉴/不可直接照搬 |
|---|---|---|
| [anthropics/skills](https://github.com/anthropics/skills)（官方 Agent Skills 仓库） | `pptx`、`xlsx`、`docx`、`pdf` 的 `SKILL.md` 与脚本目录；`pptx` 的模板编辑、结构操作顺序、Content/File/Visual QA 章节 | 可借鉴：SKILL.md 只留工作流与硬约束，细节进 `references/`；模板编辑先做结构增删再改内容；强制 QA 至少分内容/文件/视觉三层；模板校验用 `--original` 基线；残留占位符用正则扫（lorem/TODO/xxx/[insert] 等） |
| [dptech-corp/bohrium-skills](https://github.com/dptech-corp/bohrium-skills) | README（17 组 CLI Skill）；`zh/bohrium-image/SKILL.md` | 官方包结构是“主文档 + references + agents/openai.yaml”；`bohrium-image` 是**容器镜像**命令，不是生图模型，公开仓库里没有可直接抄的生图 API。不要被名字误导 |
| [Hao-IANWY/research-figure-builder](https://github.com/Hao-IANWY/research-figure-builder) | `SKILL.md`、`README.md`（060 科研数据可视化参考实现） | 可借鉴：声明式 `figure_requests`、自然语言到工单的 `suggest_workorder.py`（假设逐条留痕）、`baseline_comparison` 七维对照写入 `result.json`、`format_gaps`、`layout_adjustment`、四级 QA（科学表达/独立数值复核/文件与视觉/两次全链哈希）。**注意：这是公开参考实现，不是已核实分数的榜单提交，不能把它的自述当分数证据** |
| [K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills) | README（177 个科研 Skill）；`statistical-analysis`、`scientific-visualization`、`scientific-slides`、`generate-image` 的 `SKILL.md` | 可借鉴：统计假设检查、效应量+置信区间报告模板、可视化“非协商护栏”（零基线/误差线含义/n 定义/缺失值语义/色觉与灰度）、生成图“只作示意不作证据”的边界。`generate-image` 走 OpenRouter API key，和本题平台生图模型不是同一通道，不能直接抄调用方式 |

---

## 2. 公开榜单快照（2026-12-18 09:50 北京时间）

| 题 | 我们二期最佳 | 公开最高 | 差距 | 最高分样本/来源 | top 样本平均文件数 | 我们文件数 |
|---|---:|---:|---:|---|---:|---:|
| dataclean | 70.67 | 75.0 | 4.33 | 162317（Codex/gpt-6） | 15.7 | 22 |
| stats | 70.33 | 77.0 | 6.67 | 166325（official-deepseek-harness/deepseek-v4.1-flash） | 20.2 | 23 |
| viz | 70.0 | 81.33 | 11.33 | 162790（harbor-lbg） | 12.2 | 25 |
| mda | 68.33 | 81.33 | 13.0 | 162508（deepseek-harness/deepseek-flash） | 23.3 | 30 |
| G01 | 71.75 | 84.5 | 12.75 | 163965（deepseek-harness/deepseek-flash） | 19.3 | 38 |
| p2ppt | 64.67 | 83.0 | 18.33 | 73247（SciMaster，11-13） | 12.5 | 27 |
| ppt2 | 66.33 | 83.0 | 16.67 | 73211（Claude Code + SciMaster，11-13） | 15.8 | 34 |
| ppt | 66.67 | 83.0 | 16.33 | 73207（Claude Code + SciMaster，11-13） | 20.2 | 25 |

### 2.1 top 15 vs bottom 15 的 manifest 差异（关键项）

只列 top/low 占比差异较大、且能用文件路径直接看出的项：

| 题 | 特征 | top | low | 备注 |
|---|---|---:|---:|---|
| dataclean | references / templates / schema / selftest / verify | 69% / 23% / 15% / 54% / 54% | 54% / 8% / 0% / 31% / 31% | 模板、schema、自检脚本分化明显 |
| stats | verify/check / schema | 75% / 33% | 27% / 0% | 独立检查最突出；top 平均文件数反而更少（20.2 vs 22.5） |
| viz | templates / selftest / references | 30% / 40% / 50% | 7% / 21% / 36% | top 包平均仅 12.2 文件；我们 25 文件 |
| mda | examples / references / templates / schema / verify | 80% / 90% / 50% / 40% / 80% | 46% / 46% / 8% / 15% / 38% | 差距最全面的一道 |
| G01 | schema / templates / license | 40% / 20% / 30% | 23% / 8% / 0% | 同时 top 的 `verify/check` 占 70%（low 85%），不是“检查越多越高”；关键在检查对象 |
| p2ppt | references（examples/verify 反向） | 57% | 50% | top 的 examples 21% vs low 83%，verify 29% vs 67%；**文件少也能 83** |
| ppt2 | schema | 46% | 30% | 我们已有 `schema/plan.schema.json`、`schema/result.schema.json` |
| ppt | verify / schema / examples | 100% / 55% / 73% | 80% / 40% / 60% | 独立校验脚本几乎标配 |

**读法**：`verify/check` 与 `schema/templates/examples` 是高分提交的常见伴随物，但 p2ppt 的反例说明评测看的是实际运行和交付契约，不是文件盘点。我们不应为了“像 top”而复制文件数量。

---

## 3. 逐题看到的具体机会

### 3.1 G01（最高优先级）

公开最高分 163965（84.5）的 29 个文件里有：

- `references/image_model.md`、`references/style_lock.md`、`references/assets_terms.md`、`references/plan_schema.md`、`references/verification_and_delivery.md`、`references/workflow.md`
- `examples/plans/full-compose.json`、`examples/plans/restyle-assets.json`
- `examples/synthetic-case/inputs/terms.csv`、`style.json`、素材 SVG、图稿 SVG
- `scripts/series_forge.py`

165663（82.5）也有 `references/image-model-protocol.md`、`scripts/image_gen_client.py`、`scripts/asset_unifier.py`、`scripts/render_series.py`、三份 `templates/*.template.json`。

而 152978（84.25）只有 12 个文件，但配置/规则很完整：`config/palettes.json`、`config/skill.yaml`、`rules/fidelity-checks.md`、`rules/style-contract.md`、`scripts/{check_series,parse_series,validate_output}.py`。这说明：

- **生图模型协议**是题面要求，至少不能被我们的文档公开否定；但 152978 说明即使不做生图客户端，**可配置的样式契约 + 保真检查**也能到 84+。
- 我们当前 G01 已具备：样式单、素材映射、结构/保留项检查、跨图一致性、PNG 预览、素材复用测试；**缺的是**：
  1. `SKILL.md` 与题面“调用生图模型”的直接冲突（必须改口径：有生图工具时如何调用；无工具时可确定性 SVG 渲染并如实记录）；
  2. 位图/PDF 输入完全不处理（我们的 `Failure modes` 明说“不处理位图/PDF 输入”）；
  3. 没有 `templates/` 模板和三份 plan schema 参考；示例只有 case，没有 `full-compose` / `restyle-assets` 两种计划样例；
  4. 没有 `schema/` 形式的结果/计划 schema；没有 `license` 文件（不是核心，但 top 中 30% 有）。

建议 R2 的 G01 改动（按顺序）：

1. 增加 `references/image-model-protocol.md`：**何时调用生图模型**（新增/替换栅格素材、位图/PDF 输入、输入缺图标需要补画）、**提示词模板**（锁色板/字体/线宽/背景；给参考图；禁止改文字/几何；只生成素材不生成整图数据）、**生成后核验**（用确定性渲染/像素检查回读，继续走 `series_check.py`）、**不可用时回退**（明确记录 `image_model_status=not_available`，不声称调用过）。
2. 增加可选适配器 `scripts/image_gen_client.py`：只做环境探测与 OpenAI 兼容接口的薄封装，读环境变量或 `work/image_model.json`；没有配置不报错，返回 `not_available`；绝不在 SKILL 里硬编码密钥/端点。**不猜平台内部 API**，让有工具的运行环境能接上、没有的环境走 SVG 回退。
3. 增加 `templates/style_config.template.json`、`asset_mapping.template.json`、`series_plan.template.json`；增加 `examples/plans/full-compose.json`、`restyle-assets.json`；把 `style_lock`、`terms` 的规则合并进 `references/style-lock.md` / `references/assets-terms.md`（或保留现有文件并在 SKILL 索引）。
4. 支持位图/PDF 图稿的“可保留输入”路径：PNG 用 Pillow 读尺寸和像素检查，作为 `<image>` 嵌入/复用素材；PDF 有 `pdftoppm` 时转 PNG 并如实记录“位图回退，不是可编辑矢量”；仍保留 SVG 为最佳路径，失败要指名。
5. 增加 `schema/result.schema.json` 与 `schema/style.schema.json`；在 result 里固定 `image_model_usage`、`input_modes`、`preserved_items`、`reuse_checks` 字段。

### 3.2 dataclean

公开最高 75.0（162317）只有 10 个文件：`clean.py`、`check_result.py`、`selftest.py`、`references/checks.md`、`examples/{data.csv,dictionary.md,rules.json}`。它说明**最小可运行清洗器 + 独立 check + 最小示例**已经足够高；我们 70.67，差距可能不在代码量。

但 164565（74.67）有 `scripts/project.py`、`delivery.py`、`reconcile.py`、`tableio.py`、`rules.py`、`verify.py`，以及 `examples/plan.json`、`view.json`、`workorder.json`、`observed.csv`；结合我们 `SKILL.md` 明说“宽表未支持（一列一个指标的宽表不会自动转置）”，而题面明确写了宽表列名缩写，**宽表投影是一个明确可补的功能缺口**。

建议 R2：

1. 在 `clean_prep.py` 增加宽表检测与投影：当输入没有“指标列+值列”但多列命中 `dictionary`/字段映射中的指标时，生成 `work/wide_projection.json`（源列、指标名、单位、行号、是否可逆），再投影为长表进入现有清洗流程；不静默丢列，不把缩写猜成未知指标；投影失败或冲突要 `blocked`/`uncertainty`。
2. 增加独立 `scripts/check_result.py`（或复用并独立暴露）：只读输出 `result.json`+清洗表+字典，检查行数守恒、原值可回退、报告数字与表一致、契约字段齐全；返回 rc，不依赖清洗内部状态。
3. 增加 `examples/data.csv` + `dictionary.md` + `rules.json` 的最小目录示例（当前示例主要是 JSON 内联，补一份字节文件示例更贴近真实运行）。
4. 增加 `schema/result.schema.json`、`schema/workorder.schema.json`，并在 result 里记录 `reversibility`/`reconciliation`。
5. 可选：在 `result.json` 增加 `baseline_comparison`（对照基础流程的典型失败与证据位置，不虚构数字）。

### 3.3 mda（模板/参考件缺口最大）

162508（81.33，45 文件）的结构最丰富：`examples/output/`（`report.md`、`quality_report.md`、`result.json`、`verification.json`、`analysis_results.csv`、`assumption_checks.csv`、`captions.md`、`Figure1.svg`）、`examples/plans/{clean_plan,stats_plan,figure_plan}.json`、`references/{cleaning_playbook,method_selection,caption_statistics,missing_codes,unit_conversions,output_contract_template,qa_checklist}.md/csv`、`templates` 等。top 与 low 的 `templates` 占比是 **50% vs 8%**、`references` 是 **90% vs 46%**、`examples` 是 **80% vs 46%**。

我们 mda 28–30 个文件里已有 `rules.md`、`output_contract.md`、`field_dictionary.md`、`innovation.md`、`baseline_vs_skill` 对照和 12 个脚本，但**没有 `templates/` 目录，也没有把 clean/stats/figure 三阶段计划做成模板**。建议 R2：

1. 增加 `templates/`：`report_template.md`、`clean_plan.template.json`、`stats_plan.template.json`、`figure_plan.template.json`、`output_contract.template.json`；
2. 增加 `references/`：`method_selection.md`、`caption_statistics.md`、`missing_codes.csv`、`unit_conversions.csv`、`data_dictionary_template.csv`、`qa_checklist.md`（内容从现有规则中抽取，不新增互相矛盾的规则）；
3. 增加 `schema/result.schema.json`、`schema/plan.schema.json`；让 result 顶层包含 `case_id`、`status`、`sources`、`quality_report`、`cleaning`、`statistics`、`figures`、`report`、`verification`、`uncertainty`，并在 `examples/expected_output.md` 里对应；
4. 增加一个 `examples/case.json` 的可跑输出目录（当前只有 expected_output.md 说明），至少包含 `result.json`/`report.md`/`quality_report.md`/一张图，便于评测者确认输出形态；
5. 保持现有的行数守恒、重复/异常只标记、多重比较 Holm、数字登记回填等强项；这些是 top 包未必都有的。

### 3.4 viz

162790（81.33）只有 7 个文件：`SKILL.md`、`SUBMISSION.md`、`examples/minimal_example.md`、`scripts/visualize.py`、`scripts/verify_figures.py`、`templates/visualization_plan_template.json`；166212（80.67）甚至只有 SKILL+SUBMISSION+一份 `resources/chart_selection.md`。**这直接说明 viz 的分数主要来自实际执行结果，不是资料量**。我们 70 分且 R1 已修 UCI 解析/目标角色/矢量热图/导出与 48 项检查，差距更可能出在具体隐藏案例行为，需等 R1 出分后再定位；不过外部参考实现（research-figure-builder）里有几项我们尚未显式做成输出字段：

1. `templates/visualization_plan_template.json` + `schema/viz_spec.schema.json`（当前有 `examples/make_specs.py`，没有模板）；
2. 自然语言任务 → spec 的**确定性建议器**（类似 `suggest_spec.py`/计划生成），把默认图型、列角色、分箱、误差线口径写进 `result.json` 的 `workorder_assumptions`，而不是隐藏在内部规则里；
3. `result.json` 中显式写 `baseline_comparison` 七维对照（图型选择/坐标轴/编码可读性/标注图注/导出规格/复现证据/异常降级），每项给“典型失败—本包处理—证据文件”，不编造基线分数；这是评分表“使用增益可验证性”的直接可读证据；
4. `format_gaps`（请求但不在支持集合的格式，如 emf）与 `layout_adjustment`（字号/旋转/分箱/画布调整记录）固定字段；已有 `warnings`，可再结构化一层；
5. 我们已具备 PDF/PNG/SVG 三格式、像素级检查、字体嵌入、灰度/色盲检查、48 项验证；不需要重写，只需补契约字段与模板。

### 3.5 PPT 三题

**p2ppt**：73247（83，17 文件）有 `coverage_gate.py`、`compliance_slides.py`、`inventory.py`、`result_slides.py`、`pptx_gen.py`、`templates/{deck.example.json,result-slides.template.json}`；74078（83，5 文件）仅 `SKILL.md + interface.md + example + build_deck.py`。158896（82）有 `agents/openai.yaml`、多份 `assets/{bench,edit,plan,readings}` 示例，说明它覆盖了**多种输入形态**（benchmark/readings/edit）。我们的 p2ppt 有 `run_all`、`evidence_check`、`layout_metrics`、`record_rerun`，但缺一个明确的**覆盖闸门/清单**：工单中的每条要求、任务的必需章节/主张是否都在页计划里有落点，以及 `coverage` 报告。建议 R2 加 `scripts/coverage_gate.py`（只读 plan/workorder/evidence_map，输出每条 `requirement → slide/page → evidence → pass/fail`，硬缺口 rc=1，soft 不降档）与 `templates/result-slides.template.json`；再看 R1 分数决定是否补多输入形态示例。

**ppt2**：73211（83，11 文件）有 `discover.py`、`gold.py`、`deckkit.py`、`checks.py`、`references/{deck-parts.json,golden-and-checks.md,result-and-checks.md,slide-planning.md}`；73605（83，12 文件）有 `layout_budget.py`、`pptx_minimal.py`、`render_preview.py`、`extract_pdf.py`。我们已有 `schema/plan.schema.json`、`schema/result.schema.json`、`validate_plan`、`validate_narrative`、`audit_numbers`、`verify_evidence`、`check_deck`、`check_inheritance`、`check_render`、`selftest`/`e2e`；相对缺口是：**计划/模板输入的自动发现**（`discover.py` 式：没给显式路径时从 case/workorder/目录找模板、起始稿、paper）、**金标准/最小 example 输出**、**残留占位符扫描**（lorem/TODO/xxx/[insert]）。`layout_budget` 我们已有 `text_fit`/`overflow`，但可以把预算预检单独落一个 `layout_budget.json` 让评测看到“构建前已估”。建议 R2 补这些，不重写现有检查。

**ppt**：73207（83，7 文件）用 `main.py`/`reports.py`/`selfcheck.py`/`spec.py`/`verify.py` + `artifact_schema.md`；73603（83，11 文件）有 `probe_template.py`、`fit_audit.py`、`layout_budget.py`、`pptx_build.py`、`pptx_minimal.py`、`pptx_verify.py`。我们已有 `template_autopsy`、`check_deck`（真实字体度量估算溢出、占位符、同版式一致性）、`check_inheritance`、`check_render`、`audit_numbers`、`verify_evidence`；缺的是：**结构化的 artifact schema 文件**、**占位符残留正则扫描**、**构建前 layout budget** 以及 `pptx_minimal` 式降级路径（如果隐藏环境缺 python-pptx/LibreOffice，现有构建会失败；top 普遍有 `pptx_minimal`/`pptx_build` 双路径）。这一项要先确认运行环境依赖是否稳定，不能盲改。

### 3.6 跨题补强（P1）

- **独立结果核验器**：很多 top 包有独立于主流程的 `check_result.py` / `verify.py` / `verify_figures.py` / `verify_stats.py`。我们多数包已有 `*_check` 阶段，但不是所有包都能在“只拿最终输出目录”时独立重开验证并返回 rc。建议各包统一暴露 `scripts/verify_output.py`（只读 `result.json` + 输出文件，逐项 PASS/FAIL，不依赖内存状态），这在“可核验性/可复现性”维度是直接加分项。
- **`baseline_comparison` 结构化证据**：评分表专门有“使用增益—增益可验证性（5 分）”；把现有本地对照（如 mda 的 `evidence/baseline_vs_skill`）整理成 `result.json.baseline_comparison`（每项：典型失败、本 Skill 处理、证据路径；不虚构分数），比只在 README 里讲更可评。
- **JSON Schema**：top 的 schema 占比在多数题高于 low；我们只有 ppt2 有两份。为每包补 1–2 份输入/结果 schema，并在 `result.json` 中声明 `schema_version`，是低风险、可机械验证的契约补强。
- **`--skill` 元数据不要优先做**：top 15 里 `skills` 字段占比 19%，low 15 里反而 25%，没有“打开就加分”的相关性；打包后还有重复文件/预算风险。等主项改完再单独试 dry-run。

---

## 4. 建议的 R2 顺序（等平台恢复或用户确认后执行）

1. **G01**：先改文档口径与 image-model 协议/模板，再做位图/PDF 输入与可选 client；目标是把“题面要求生图模型”对齐，同时保留确定性回退。
2. **dataclean 宽表**：先写宽表夹具与投影账本，再接入现有清洗/验证；这是明确功能缺口，改动边界清楚。
3. **mda 模板/参考件**：只增补模板、schema、最小 example 输出，不动已验过的统计与行数守恒逻辑。
4. **viz 契约字段**：模板/schema + 建议器 + `baseline_comparison`/`format_gaps`/`layout_adjustment`，不重写 48 项检查。
5. **PPT 三题**：在 R1 出分后按失败面补：`coverage_gate`（p2ppt）、`discover.py`/残留占位符/金标准（ppt2）、schema/残留占位符/layout budget/最小降级（ppt）。先做只加不改的检查，避免回退已有 8 阶段/15 条端到端。
6. **跨题**：独立 `verify_output.py` 与 `baseline_comparison` 统一收口。

> 所有 R2 改动仍遵守既定纪律：先本地全量自检 → 真实结构夹具 → 包体预检（≤50 文件 / ≤500KB / ≤2MB / 纯文本 / 无 `__pycache__`）→ 不再平台故障期间提交；每次提交前更新 `bohrium/p2/_eval/ledger.json`。

---

## 5. 平台状态（截至 2026-12-18 09:50 北京时间）

- 我们 8 笔 R1：`167297`、`167605`–`167611` 全部仍为 `pending_review / execStatus=failed / harbor_status=evaluation_error / scoringState=failed / scoreIsFinal=false`，无最终分。
- 8 道 active 题公开 attempts 的最新记录停在 2026-12-16/17：dataclean 12-16 16:37 UTC（73.0）、stats 12-16 23:08 UTC（75.0）、viz 12-16 15:55 UTC（80.33）、mda 12-16 16:00 UTC（73.0）、G01 12-17 05:18 UTC（75.75）、p2ppt 12-16 15:07 UTC（79.33）、ppt2 12-15 16:21 UTC（77.0）、ppt 12-16 10:47 UTC（75.0）；之后没有新的已出分记录。
- 论坛 #219（统一重评申请）最后更新 2026-12-18 01:45 UTC，仍无平台恢复/重评公告。当前不提交、不重复消耗；继续等平台恢复或用户指示。

---

## 5.1 执行进展（2026-12-18，R2 第一批，已本地验证、未提交）

- **G01**：已加入 `references/image-model-protocol.md`、`scripts/image_gen_client.py`、三份模板与两份 plan 示例、`schema/{result,style}.schema.json`；`SKILL.md` 已改为「有生图工具时按协议调用，不可用时确定性 SVG 回退并如实记录」。包体 47 文件 / 658,351 B；`tests/selftest.py` 274/274，`tests/check_skill_md.py` 22/22。
- **dataclean**：新增 `scripts/clean_wide.py` 宽表投影、`scripts/check_result.py` 独立复核、`examples/minimal/` 字节文件示例、`schema/{result,workorder}.schema.json`；`clean_prep.py`/`clean_assemble.py`/`clean_spec.py` 已接入；`SKILL.md`/`README.md`/`SUBMISSION.md`/`references/rules.md` 已更新为宽表支持（R20）。包体 30 文件 / 422,748 B；`tests/selftest.py` 89/89（W 组 7 项全过）；独立复核在宽表与正常示例上均 21/21。
- **mda**：新增 `templates/` 5 份（clean/stats/figure 计划、report、output_contract）、`references/` 5 份（方法选择、图注统计、QA、缺失码、单位换算）、`schema/result.schema.json`；统计与行数守恒逻辑未改。包体 41 文件 / 489,030 B；`tests/selftest.py` 54/54。
- **viz**：新增 `templates/` 3 份、`references/contract-extensions.md`、`schema/result.schema.json`；`viz_assemble.py` 增加 `task_spec_assumptions`、`baseline_comparison`、`format_gaps`、`layout_adjustment` 四个输出字段并在 demo 上核验；原 48 条检查/三状态未改。包体 30 文件 / 456,532 B；`tests/selftest.py` 107/107，`tests/check_skill_md.py` 14/14。
- **平台**：截至 2026-12-18 本轮查询，8 笔 R1（`167297`、`167605`–`167611`）仍全部 `pending_review / execStatus=failed / harbor_status=evaluation_error / scoringState=failed / scoreIsFinal=false`，无最终分。按约定**未提交**任何 R2；PPT 三题保持原样，等 R1 出分后再按失败面补。

---

## 6. 参考链接

- https://github.com/anthropics/skills （`skills/pptx/SKILL.md`、`skills/xlsx/SKILL.md`、`skills/docx/SKILL.md`、`skills/pdf/SKILL.md`；访问日期 2026-12-18）
- https://github.com/dptech-corp/bohrium-skills （README、`zh/bohrium-image/SKILL.md`；访问日期 2026-12-18）
- https://github.com/Hao-IANWY/research-figure-builder （`SKILL.md`、`README.md`；访问日期 2026-12-18）
- https://github.com/K-Dense-AI/scientific-agent-skills （README 及 `statistical-analysis`、`scientific-visualization`、`scientific-slides`、`generate-image` 的 `SKILL.md`；访问日期 2026-12-18）
- 公开榜单/attempt/manifest API：`https://play.bohrium.com/api/challenges/<cid>/attempts?limit=50`、`https://play.bohrium.com/api/attempts/<id>`、`https://play.bohrium.com/api/attempts/<id>/bundle/manifest`（manifest 需登录；bundle 404）
- 论坛：`playground discuss feed --limit 15 --json`（2026-12-18 09:50 抓取）
