---
name: artwork-spec-export-preflight
description: 把「作图脚本 + 技术要求 JSON」变成**按规范导出的 TIFF/PDF/EPS**，并交付一份**每个 measured 都重新打开产物文件读出来的** preflight.json。流程：读要求 JSON（字段名不固定，按别名表归一，认不出的键原样列出）→ 调用平台给的 make_figure() 拿 matplotlib Figure → 施加物理尺寸/字体嵌入(TrueType 子集)/最小线宽 → 按 file_name 导出目标格式（TIFF 走 PIL 在原生像素上做色彩空间与压缩转换；PDF/EPS 设 pdf.fonttype=42 / ps.fonttype=42 真嵌入字体）→ **重新解码产物**实测格式魔数、物理尺寸、dpi、色彩模式、压缩标签、字体嵌入标记、透明度、描边宽度、矢量路径/位图对象、文字与渲染完整性 → 逐条给 required/measured/pass（判不了就写 not_applicable / applied_unverified / not_verified，绝不编造通过）→ 汇总 all_pass 并写 result.json。当任务要求「按规范导出科研图稿」「导出 TIFF/PDF/EPS 并检查文件属性」「核对 dpi/物理尺寸/色彩模式/压缩/字体嵌入」「写 preflight 预检报告」「检查导出后文字是否被裁/图能否正常显示」时使用。
---

# artwork-spec-export-preflight

## 四条硬规矩（先读）

1. **报告的每个数字都来自磁盘上的产物文件。** `preflight.json` 里所有 `measured` 都由
   `scripts/measure_artifact.py` 在导出之后**重新打开产物**读出（TIFF 全量解码、PDF 引擎真渲染一页、
   EPS 逐行解析 DSC 头）。绘图侧的值（比如"我打算画 0.7pt 的线"）只能出现在 `applied` 字段里，
   单独标成"导出时施加"，绝不当成实测。
2. **做不到就写做不到。** 判不了的要求分三类写清楚：`not_applicable`（该要求对这个格式不成立）、
   `applied_unverified`（导出时施加了，但本格式读不出复核证据）、`not_verified`（工具链不具备该能力）。
   三类都进 `exceptions`，`pass` 一律是 `null`。**不许**把判不了的写成 `pass: true`。
3. **没在外部软件里打开过，就不许说"已验证兼容"。** 本包只做**文件级**核验（读头/标签/对象/像素），
   报告里没有任何一句"已在 Photoshop/Illustrator/Acrobat 中验证过"。EPS 没有 PostScript 解释器
   （本机与评测容器都未装 Ghostscript），所以**不做 EPS 的渲染判定**，只给 DSC 头与操作符统计。
4. **不把插值放大说成"恢复原生细节"。** TIFF 一律按要求的 dpi **一次性渲染出原生像素**，之后只做
   色彩空间转换与压缩，不做重采样/放大；报告里如果出现位图对象，只报"像素数 + 有效 dpi"，
   并明说未对"是否插值放大"做判定（题面禁止把改 dpi 标签或插值放大谎称恢复高分辨率）。

## 何时触发 / 不该用

**该用**：给一份技术要求（格式、物理尺寸、dpi、色彩模式、压缩、字体嵌入、透明度、线宽、大小上限）
和一份 `make_figure()` 作图脚本，要交出**能过技术审查的图文件 + 可核验的预检报告**；
要复现某本期刊的 TIFF 规范；要回答"这张导出的图文字被裁了吗/字体嵌入了吗/dpi 达标吗"。

**不该用**：要你从数据设计图表类型（那是可视化类工具）；要改论文科学内容；要评图像美学；
要你在 Acrobat/Illustrator 里做人工确认（本包不做外部软件验证，也不声称做过）。

## 输入

- **要求 JSON**（位置参数 1）：字段名**不固定**，常见同义写法都认（`file_name`/`filename`/`输出文件名`、
  `dpi`/`resolution`/`分辨率`、`physical_size.width`/`width_in`/`尺寸`、
  `color_mode`/`colorspace`/`色彩空间`、`compression`/`compress`/`压缩`、
  `embed_fonts`/`font_embedding`/`嵌入字体`、`transparency`/`transparent`/透明度、
  `min_line_width_pt`/`linewidth`/线宽、`max_file_size_mb`/`max_size`/文件大小限制）。
  键名归一后仍对不上的键会进 `unmapped_requirement_keys` 并在预检里记 `requirements_recognized =
  not_verified`（**不静默忽略**）。完整别名表见 `scripts/export_kit.py` 的 `_ALIASES`。
- **作图脚本**（位置参数 2）：Python 文件，提供 `make_figure()` 返回 matplotlib `Figure`
  （也兼容 `build_figure()` / `create_figure()` / 模块级 `fig`）。
- **输出目录**（位置参数 3）：不存在会自动建；产物名严格取要求的 `file_name`（只取 basename）。
- 不处理：作图脚本内部的数据读取与绘图逻辑（那是它自己的事，本包只调用并导出）。

## 运行（一条命令）

```bash
python export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

产物（都在输出目录）：

| 文件 | 内容 |
|---|---|
| `<file_name>` | 按规范导出的目标图（TIFF / PDF / EPS），文件名与格式严格按要求 |
| `preflight.json` | 逐条 `{id, required, measured, pass, status, method}` + `all_pass` + `exceptions` |
| `result.json` | 平台约定的结果：`case_id`、`status`、产物哈希、归一后的要求与溯源、`exceptions`、`uncertainty` |
| `report.md` | 人读版：逐条检查表 + 例外 + 不确定性 |

退出码：`0` 全过（`all_pass=true`）/ `1` 无失败但有判不了项 / `3` 有实测不达标项 /
`2` 连产物都没出来（仍会写一份说明原因的 preflight）。

只复核不重导（对已有产物重新实测、重写预检）：

```bash
python export_artwork.py <要求.json> <作图脚本.py> <输出目录> --judge-only
python scripts/preflight.py <产物文件> --preflight <已有 preflight.json>   # 重测对账，不符则 rc=3
```

## 导出侧做了什么（都可复算）

| 要求 | 施加方式 | 记录位置 |
|---|---|---|
| 物理尺寸 | `fig.set_size_inches(w, h)`；保存前用紧致包围盒预测越界，越界则试一次 `tight_layout` | `export_actions` |
| dpi | TIFF 用 `savefig(dpi=…)` 一次性渲出原生像素（不重采样）；PDF/EPS 只作为位图对象的渲染 dpi | `export_actions.render_native` |
| 色彩模式 | TIFF：RGBA→白底合成→`PIL.convert(GRAY/CMYK/1)`；PDF 直接设备 RGB | `export_actions.convert_color_mode` |
| 压缩 | TIFF：`pil_kwargs={"compression": …}`（LZW/Deflate/JPEG/PackBits/None）；失败则退到不压缩并记 `compression_fallback` | `export_actions` |
| 字体嵌入 | `pdf.fonttype=42` / `ps.fonttype=42`（TrueType 子集 → PDF 的 `/FontFile2`、EPS 的 `/FontType 42 + sfnts`） | `export_actions.save_pdf/save_eps` |
| 最小线宽 | 把低于要求的描边**抬**到要求值（含标记符号描边），绝不压低 | `min_linewidth_pt.applied` |
| PDF 元数据 | 要求里的 title/author/subject/keywords → `savefig(metadata=…)` | `export_actions.set_pdf_metadata` |
| 透明 | TIFF 保留 alpha；PDF `transparent=True`（产生 `/ExtGState`）；**EPS 做不到**（PostScript 无 alpha） | `export_actions.transparency_unsupported` |

## Validation（预检条目与判据）

每条都有 `required`（要求值）、`measured`（实测）、`pass`（true/false/**null**）、`status`、`method`。

| 组 | 检查 id | measured 从哪来 | 判据 |
|---|---|---|---|
| 材料 | `artifact_exists` | `os.path.getsize` | 文件存在且字节 > 0 |
| 格式 | `artifact_format_magic` | 文件头字节（`II*\0`/`MM\0*`/`%PDF-`/`%!PS`） | 真实格式 = 要求格式（**不看扩展名**） |
| 格式 | `artifact_readable` | TIFF 全量 `load()`、PDF 引擎开页并渲染、EPS 解析 DSC | 能完整解码 |
| 格式 | `file_size_limit` | 实际字节数 | ≤ 上限 |
| 格式 | `delivery_completeness` | 列目录找同名不同扩展名 | 目录里没有"另一个格式的同一张图" |
| 物理 | `physical_size_in` | TIFF 像素÷标签 dpi；PDF MediaBox÷72；EPS HiResBoundingBox÷72 | 与要求差 ≤ 0.02 in |
| 分辨率 | `resolution_dpi` | TIFF 标签 282/283/296 **且**像素÷物理尺寸（两条都要过）；PDF 内嵌位图有效 dpi；EPS 不适用 | 差 ≤ 1 dpi |
| 色彩 | `color_mode` | TIFF 像素模式+标签 262/277/258/34675；PDF 解压内容流的 `rg/RG/k/K` 与声明的色彩空间 | 属于该模式的可接受集合 |
| 压缩 | `compression` | TIFF 标签 259 → 规范名 | 等于要求 |
| 字体 | `font_embedded` | PDF `/FontFile*` 计数 + 字体表；EPS `/FontType 42` + `sfnts` | 要求嵌入时必须有证据 |
| 字体 | `font_family` | PDF 字体表 basefont（剥掉 `ABCDEF+` 子集前缀）；EPS 的 `FontName` | 要求的字族出现在产物里 |
| 透明度 | `transparency` | TIFF alpha 通道数；PDF `/ExtGState`、`/SMask` | 有/无与要求一致 |
| 线宽 | `min_linewidth_pt` | PDF `get_drawings()` 的 width；EPS `setlinewidth`/`w` 操作数；TIFF 只给参考估计 | 实测最细描边 + 容差 ≥ 要求 |
| 矢量 | `vector_preserved` | PDF `/Subtype /Image` 计数与路径数；EPS `image`/`colorimage` 与描边/文字操作符 | 矢量格式里没有被整页栅格化 |
| 完整性 | `text_present` | PDF 文字层字符数；EPS `glyphshow`/`Tj` 计数 | 有文字（位图不发射这条，只记不确定性） |
| 完整性 | `render_integrity` | PDF 真渲染一页算墨迹 + 文字包围盒对页面矩形；TIFF 像素墨迹与最外圈墨迹；EPS 只查框自洽 | 有墨、无边缘越界（容差 1.5pt / 2%） |
| 完整性 | `min_font_pt` | PDF 逐 span 字号 | ≥ 要求（仅 PDF 可读） |
| 诚实性 | `requirements_recognized` | 归一化时记下的 `unmapped` | 没有未识别的要求键 |
| 诚实性 | `checks_have_measurements` | 遍历报告自身 | 每条 true/false 都有非空 measured |

**状态语义**（决定了 `all_pass` 怎么算）：

| status | 含义 | 阻塞 all_pass？ |
|---|---|---|
| `pass` / `fail` | 有实测证据，能判 | fail 阻塞 |
| `not_applicable` | 该要求对这个格式不成立（位图谈字体嵌入、矢量谈 dpi） | 不阻塞 |
| `applied_unverified` | 导出时施加了，但本格式读不出复核证据（位图上的线宽） | 不阻塞 |
| `not_verified` | 工具链不具备该能力（PDF 转 CMYK） | **阻塞** |

`all_pass` = 无 fail 且无 not_verified；`all_pass_strict` = 连不适用/不可复核项也没有；
`all_pass_on_measurable` = 只看可判定项。三个都写在报告里，不许只挑好看的那个说。

## Failure modes

| 症状（reason / failed id） | 动作 |
|---|---|
| `requirements_unreadable`（rc2） | 要求文件不存在/不是 JSON：报告里点明，不猜着导出 |
| `unsupported_format`（rc2） | 目标格式不是 TIFF/PDF/EPS：明确拒绝，不偷偷换成别的格式 |
| `figure_script_import_failed` / `make_figure_failed`（rc2） | 作图脚本导不进来/没 `make_figure()`/调用抛异常：异常原文进报告 |
| `export_failed`（rc2） | 保存阶段炸了：异常原文进报告 |
| `artifact_format_magic` fail | 产物不是要求的格式（常见：把别的格式改了个扩展名） |
| `physical_size_in` fail | 尺寸没按 physics 走：检查 `set_size_inches` 是否被脚本覆盖 |
| `resolution_dpi` fail | 标签 dpi 与"像素÷物理尺寸"至少一条不符：别只改标签 |
| `color_mode` fail | 像素模式/着色操作符与要求不符 |
| `min_linewidth_pt` fail | 实测有更细的描边：把要求值传对，或检查是否被脚本硬写 |
| `font_embedded` fail | PDF 无 `/FontFile*`（多半是 `pdf.fonttype` 还停在 3）、EPS 无 `sfnts` |
| `vector_preserved` fail | 整页被位图覆盖：别把图当图片贴回 PDF |
| `render_integrity` fail | 文字越界会被裁（缩小字号/加大边距），或画面几乎没墨 |
| `requirements_recognized` not_verified | 要求里有没认出的键：**先读 `unmapped_keys`**，必要时在
`scripts/export_kit.py` 的 `_ALIASES` 里补一条，再重跑 |

## 边界（明确不做的事）

- **不做 PDF 的 CMYK/灰度转换**：需要 ICC/外部转换器，环境里没有 → 记 `not_verified` 并在
  `exceptions` 里写明"不做也不声称做过"，不输出一个假 CMYK。
- **不做 EPS 的渲染判定**：没有 PostScript 解释器。EPS 只做 DSC 头、字体嵌入标记、操作符统计。
- **不让 EPS 透明**：PostScript 没有 alpha 通道，要求透明就是 `fail`，不偷换成"近似满足"。
- **不判位图上的线宽**：抗锯齿让 1pt 线在 300dpi 上量到 3–5px，位图反推不可靠 →
  `applied_unverified`，只给参考估计值。
- **不声称外部软件兼容**；不把改 dpi 标签、插值放大包装成"恢复原生分辨率"。
- **不改作图内容**：不替用户改数据、改图型、改科学含义；只做尺寸/字体/线宽这类导出规范。

## 自检

```bash
python tests/selftest.py            # 67 条断言，rc=0 即全过
```

覆盖：A 要求归一化（8）/ B 三格式正常路径（15）/ C 负向注入（12：换容器格式、只改 dpi 标签、
像素缩半、换压缩、换色彩模式、超大小、多交付同题文件、截断字节、Type3 字体、整页位图、
抹平透明、假 EPS —— 每条都断言**指名的那条检查**变红）/ D 诚实性（9）/ E 边界与降级（10）/
F 复核对账（5：手改 measured、换产物顶包都必须被抓）/ G 包体预算（8）。

自检报告默认不写进包内（`--json` 指向包内路径会自动改写到系统临时目录）。

## 复用与预算

- 三步纯脚本：`export_kit`（归一）→ `export_artwork`（导出）→ `measure_artifact` + `preflight`
  （实测判定）→ `result_assemble`（交付）。Agent 只需跑命令、读 `preflight.json`，无需写代码。
- 一条案例：1 次命令、几秒；依赖 Python 标准库 + numpy + matplotlib(Agg) + Pillow + PyMuPDF。
- 资源上限：纯文本包，≤50 文件、单文件 ≤500KB、总计 ≤2MB、无软链接、无二进制。
