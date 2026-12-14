# artwork-spec-export-preflight

一句话：**按技术要求导出科研图（TIFF/PDF/EPS），再把导出结果真的重新读一遍，写成可以逐条对账的
`preflight.json`。** 判不了的写判不了，做不到的写做不到。

## 快速开始

```bash
# 1) 一次完整运行：要求 + 作图脚本 → 产物 + 预检 + 结果
python scripts/export_artwork.py examples/requirements.tiff.json \
       examples/fixture_figure.py /path/to/out

# 2) 只看已有的产物（不重导），重新实测并重写预检
python scripts/export_artwork.py examples/requirements.tiff.json \
       examples/fixture_figure.py /path/to/out --judge-only

# 3) 重测对账：拿一份 preflight.json 和产物文件对不上就报错（rc=3）
python scripts/preflight.py /path/to/out/figure_tiff.tiff \
       --preflight /path/to/out/preflight.json

# 4) 自检
python tests/selftest.py
```

单文件测量（调试用）：

```bash
python scripts/measure_artifact.py /path/to/out/figure_tiff.tiff
```

## 目录

```
SKILL.md                     入口：规矩、流程、检查清单、失败模式、边界
SUBMISSION.md                题面要求的提交说明（好任务 / 好作品 / 好效果）
README.md                    本文件
scripts/export_kit.py        要求归一化（别名表/单位/布尔）+ 文件小工具
scripts/export_artwork.py    入口：作图 → 施加要求 → 导出 → 实测 → 预检 → 交付
scripts/measure_artifact.py  只读产物：TIFF(PIL 全解码) / PDF(PyMuPDF 真渲染) / EPS(DSC 解析)
scripts/preflight.py         由实测生成判定；含 verify_against_file() 重测对账
scripts/result_assemble.py   result.json + report.md
examples/fixture_figure.py   自造作图脚本（中文轴标目 + 符号 + 三种线宽 + 半透明带）
examples/requirements.*.json 三格式的示例要求（含英文别名键与中文键两种写法）
tests/selftest.py            67 条断言（含 12 条负向注入）
tests/corrupt_artifact.py    把产物故意改坏的注入工具
```

## 输出

| 文件 | 用途 |
|---|---|
| `<file_name>` | 目标图文件，名字与格式严格按要求的 `file_name` |
| `preflight.json` | 每条 `required`/`measured`/`pass`/`status`/`method`，`all_pass`、`exceptions`、`uncertainty` |
| `result.json` | 平台约定结果：`case_id`、`status`、产物哈希、要求溯源、`honesty` |
| `report.md` | 人读版逐条表 |

## 判定的三种"非 pass"（别误读成通过）

- `not_applicable`：该要求对这个格式不成立（位图谈字体嵌入、矢量谈 dpi）。
- `applied_unverified`：导出时确实施加了，但本格式读不出复核证据（位图上的线宽），附 `applied` 值。
- `not_verified`：工具链不具备该能力（PDF 转 CMYK），**阻塞 `all_pass`**，并写进 `exceptions`。

## 已知限制（都是实测确认过的）

1. **EPS 不做渲染判定**：环境无 Ghostscript，只做 DSC 头/字体标记/操作符统计。
2. **EPS 无法透明**：PostScript 无 alpha，要求透明即判 `fail`。
3. **PDF 不做 CMYK/灰度**：无 ICC 转换器，记 `not_verified`。
4. **位图上的线宽不判**：抗锯齿让像素级反推不可靠，只给参考估计值 + 导出时施加值。
5. **位图上核不了文字**：字形已栅格化，只做像素墨迹与边缘墨迹检查。

## 环境

Python 3.10+；需要 matplotlib（Agg 后端）、numpy、Pillow、PyMuPDF（`import pymupdf` 或 `fitz`）。
导出时务必 `PYTHONDONTWRITEBYTECODE=1`，避免包里出现 `__pycache__`。
