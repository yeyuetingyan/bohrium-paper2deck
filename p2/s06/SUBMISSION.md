# 提交说明（S06｜规范导出与文件检查）

## 好任务

**面向哪类任务**：给一份「技术要求 JSON」+ 一份「提供 `make_figure()` 的 matplotlib 作图脚本」，
交出一张**能过技术审查**的图（TIFF/PDF/EPS），并同时交出一份**可以逐条对账**的 `preflight.json`。

- **适用对象与场景**：投稿/送审前的图件规范化（期刊常要求 300–600 dpi、指定物理尺寸、
  RGB/CMYK、LZW 压缩、字体嵌入、线宽下限、文件大小上限）；组内统一出图规范；
  批量复查"这张导出的图到底合不合规、文字有没有被裁"。
- **典型输入**：`file_name`/`format`/物理尺寸/dpi/色彩模式/压缩/字体嵌入/透明度/线宽/大小上限
  这些字段（写法不固定，中英混写都能读）；作图脚本给 `Figure`，不必知道它画了什么。
- **期望产出**：按 `file_name` 命名的图文件 + `preflight.json`（每条 `required`/`measured`/`pass`，
  外加 `all_pass`）+ `result.json` + 人读版 `report.md`。
- **明确不处理**：不替用户决定图型/配色/科学内容；不读数据做分析；不在外部图形软件里做人工确认；
  不做 PDF 的 CMYK 转换、不做 EPS 的渲染判定、不判位图上的线宽（这些逐条记 `exceptions`）。

**为什么值得做**：这类任务的失败点几乎全在"最后一公里"——作图软件里预览正常，导出后边缘文字被裁、
符号变方框、字体没嵌入、dpi 只是改了个标签。更要命的是**报告本身可以造假**：随手把 `measured` 写成
"符合要求"，看着全绿，交到编辑部才发现字体没嵌。所以本题真正稀缺的不是"会调 savefig"，
而是**一套跑完还能被独立复核的检查链**：每个数字都来自重新打开产物文件读出来的那一刻。

## 好作品

**分工**（全部为确定性脚本，Agent 只需跑命令 + 读报告）：

| 文件 | 职责 | 关键设计 |
|---|---|---|
| `SKILL.md` | 入口：规矩、流程、检查清单、失败模式、边界 | 把"判不了的三种状态"和 `all_pass` 的算法写在最前面，避免下游误读 |
| `scripts/export_kit.py` | 要求归一化 + 小工具 | 别名表覆盖英文/中文/嵌套对象；单位统一换算成英寸；**认不出的键进 `unmapped` 而不是被丢掉**；每个规范值保留"来自哪个原始键"的溯源 |
| `scripts/export_artwork.py` | 主编排 | `make_figure()` → 施尺寸/字体/线宽 → 导出 → 实测 → 预检 → 交付；退出码分 0/1/3/2 四档；`--judge-only` 只复核不重导 |
| `scripts/measure_artifact.py` | **只读产物** | TIFF 用 PIL **全量解码**并读标签 259/262/258/277/282/283/296；PDF 用 PyMuPDF **真渲染一页**并读字体表、绘图路径、内嵌位图有效 dpi、文字包围盒；EPS 逐行解析 DSC 头与 PostScript 操作符 |
| `scripts/preflight.py` | 判定 | 每条 `{id, required, measured, pass, status, method}`；三态语义；`verify_against_file()` 拿报告和产物对账（手改数值/换文件必被抓） |
| `scripts/result_assemble.py` | 交付 | `result.json`（含 `honesty` 声明）+ `report.md`；合同字段镜像到根层 |

**主要步骤与判断规则**：

1. **归一**：别名表 + 单位换算。认不出的键 → `unmapped` → 预检里 `requirements_recognized`
   记 `not_verified`（宁可说"这个键我没看懂"，也不装作没看见）。
2. **施加**：物理尺寸用 `set_size_inches`（保存前用紧致包围盒预测越界，越界试一次 `tight_layout`
   并留痕）；字体嵌入用 `pdf.fonttype=42`/`ps.fonttype=42`（真 TrueType 子集，不是 Type3）；
   线宽**只往上抬**（含标记符号描边），不压低。
3. **导出**：TIFF 按 dpi **一次性渲出原生像素**，之后只做色彩空间转换（白底合成→GRAY/CMYK/二值）
   与压缩，**不重采样、不插值放大**；PDF/EPS 走矢量后端。
4. **实测后才判定**：先 `measure()` 再 `build_preflight()`，顺序写死在代码里——
   想让 `measured` 变成"打算导出的值"，得先改代码结构，而不是改一个字符串。
5. **复核对账**：`verify_against_file()` 重测产物、逐条比 `measured`；对不上就报 `mismatches`。

**怎么复用到新案例**：只改要求 JSON。字段名不认识就往 `_ALIASES` 加一条；格式/尺寸/dpi/色彩/
压缩/字体/透明/线宽/大小上限都是数据驱动，不需要改判定逻辑。要加新检查项，
在 `build_preflight()` 里加一条 `_c(...)`，`checks_have_measurements` 会自动覆盖它。

## 好效果

**一、三格式端到端（自造要求 + 自带作图脚本，全部实测数字）**

```bash
python scripts/export_artwork.py examples/requirements.tiff.json examples/fixture_figure.py out/tiff
python scripts/export_artwork.py examples/requirements.pdf.json  examples/fixture_figure.py out/pdf
python scripts/export_artwork.py examples/requirements.eps.json  examples/fixture_figure.py out/eps
```

| 格式 | 产物 | 关键实测值（都来自重新打开产物） | 结果 |
|---|---|---|---|
| TIFF | `figure_tiff.tiff`，84,042 字节 | 像素 **1020×780**；dpi 标签 **300/300**（296=inch）；"像素÷物理尺寸"反推 dpi **300.0**；物理尺寸 **3.4×2.6 in**；压缩标签 **259=5 (LZW)**；模式 **RGB**（262=2，277=3，258=8,8,8）；墨迹占比 **14.35%**，最外圈墨迹 **0.0%** | rc=0，12/12 判定通过，`all_pass=true` |
| PDF | `figure_pdf.pdf`，22,857 字节 | 页面 **244.8×187.2 pt = 3.4×2.6 in**；字体 **Type0 子集 NotoSansSC**，`/FontFile2` 计数 **2**；矢量路径 **51** 条，位图对象 **0**（→ dpi 判 `not_applicable`）；`/ExtGState` **6**（透明）；最细描边 **0.5 pt**；文字 **118** 字符，最小字号 **5.5 pt**，文字包围盒越界 **0.0 pt**；渲染 100 dpi 后墨迹 **10.4%** | rc=0，14/14 通过，`all_pass=true` |
| EPS | `figure_eps.eps`，63,805 字节 | `%%HiResBoundingBox` → **3.4×2.6 in**（与整数框差 < 1pt）；`/FontType 42` **2** 处 + `sfnts` 十六进制字体数据；`glyphshow` **118** 次；描边宽度集合 **{0.7, 0.8, 1.0, 1.2} pt**（最小值 0.7 = 要求）；无位图操作符 | rc=0，11/11 通过（dpi/压缩判 `not_applicable`），`all_pass=true` |
| TIFF（CMYK 版） | `figure_cmyk.tiff`，283,438 字节 | 物理尺寸 **6×4 in**、dpi **600**（标签 600/600，像素÷尺寸反推 **600.0**）、像素 **3600×2400**；彩色模式 **CMYK**（262=5 separated，277=4，258=8,8,8,8）；压缩标签 **259=8 (deflate)**；墨迹 **12.26%**，最外圈 **0.0%** | rc=0，12/12 通过，`all_pass=true` |

第三条用的是另一种配置（600 dpi、CMYK、deflate、6×4 in、指定字族），
证明"尺寸/分辨率/色彩空间/压缩"都是数据驱动，换配置不需要改代码；也证明 CMYK 是**真转换**
（PIL 在原生 3600×2400 像素上转，不是把一个小的 RGB 图放大）。

**二、负向注入：这些检查真的会红**（`tests/selftest.py` 里每条都断言"指名的那条检查变红"，
不是"随便报点错"）

| 注入 | 结果 |
|---|---|
| PNG 字节改名成 `.tiff` | `artifact_format_magic` fail（文件头 `89504e47`） |
| 只把 TIFF dpi 标签改成 72（像素不动） | `resolution_dpi` fail（标签 72 vs 要求 300） |
| 像素缩到一半、dpi 标签仍 300 | `physical_size_in` fail（1.7×1.3 in） |
| 存成不压缩（要求 LZW） | `compression` fail（标签 259=1） |
| 像素模式改成 CMYK（要求 RGB） | `color_mode` fail（PIL 模式 CMYK） |
| 追加 7MB 填充（上限 6MB） | `file_size_limit` fail |
| 目录里多一个同名 `.tif` | `delivery_completeness` fail |
| 截掉 90% 字节 | `artifact_readable` fail，且**所有"通过"降级为未验证**（不拿坏文件当证据） |
| PDF 用 Type3 字体 | `font_embedded` fail（`/FontFile*` 计数 0） |
| PDF 换成整页位图 | `vector_preserved` fail（位图对象 1，矢量路径 0） |
| 把透明抹平（要求透明） | `transparency` fail（`/ExtGState` 计数 0） |
| 换成没有字体/图形的假 EPS | `font_embedded` 与 `text_present` 双 fail |

**三、诚实性是可执行的，不是口号**

- **手改报告**：把 `physical_size_in.measured.physical_in` 改成 `[9.99, 9.99]`，
  `preflight.py --preflight` 重测对账立刻报 `mismatches`（rc=3）。
- **换产物顶包**：把 PDF 换成 `.tiff` 名字，对账报 `artifact.sha256` 不符（rc=3）。
- **不许出现的话**：自检扫描 `preflight.json`/`result.json`/`report.md`，禁止出现
  "已验证兼容/已在 Photoshop/已用 Ghostscript"这类断言；`result.json` 里
  `honesty.external_software_verified = false` 是硬编码的声明。

**四、自检**：`python tests/selftest.py` → **67 条断言、rc=0**
（A 归一化 8 / B 三格式正常路径 15 / C 负向注入 12 / D 诚实性 9 / E 边界与降级 10 /
F 复核对账 5 / G 包体预算 8）。

**仍然会失败或有限制的（如实列出）**

1. **PDF 要求 CMYK/灰度**：工具链没有 ICC 转换器 → `color_mode` 判 `not_verified`，
   `all_pass` 为 false。不做假的 CMYK。
2. **EPS 要求透明**：PostScript 没有 alpha 通道 → `transparency` 判 fail，不进 `exceptions` 就是隐瞒。
3. **EPS 画面完整性**：没有 PostScript 解释器（本机与容器都没有 Ghostscript），
   只做 DSC 头自洽与操作符统计，**不声称渲染验证过**。
4. **位图上的线宽**：只给参考估计值（300dpi 下 1pt 线实测落在 3–5px），标 `applied_unverified`。
5. **位图上的文字**：字形已栅格化，核不了缺字/字号，只做像素墨迹与边缘墨迹，并写进 `uncertainty`。
6. **要求里出现未收录的键名**：会进 `unmapped_requirement_keys` 并让 `requirements_recognized`
   记 `not_verified`（这是故意的：宁可暴露，不要静默忽略）。补 `_ALIASES` 即可支持。
7. **本包没有在任何外部图形软件里打开过产物**，报告里也没有这类断言。
