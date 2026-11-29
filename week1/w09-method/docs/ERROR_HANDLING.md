# 异常、降级与处置

本章节写作最容易死在"材料不全"和"材料互相矛盾"上。下面按**现象 → 脚本行为 → 该怎么办**列出，全部都能在 `prep.json` / `check.json` 里查到对应字段。

## 1. 材料层面（`method_prep.py` 的退出码 2）

| 现象 | `prep.json.reason` | 退出码 | 处置 |
|---|---|---|---|
| `--case` 指向的文件不存在 | `no_case` | 2 | 检查路径；`case.json` 缺失时先看同目录 `task.md` |
| case 里没有任何材料路径 | `no_material` | 2 | 补齐 `material_files`；材料顺序决定 `fact_id`，别随手调换 |
| 材料文件是空的（0 字节） | `empty_material` | 2 | 换真实文件，空文件不可推断 |
| 材料读不出文字层（扫描 PDF、坏文件、加密） | `unreadable_material` | 2 | 先 OCR / 解密；本 Skill 不猜测扫描件内容 |
| 有文字但凑不出正文（只剩标题或残片） | `no_paragraphs` | 2 | 材料不完整，补齐正文段落 |

**退出码 2 不是脚本坏了**。拿同一份材料反复重试只会得到同一个结论；正确动作是补材料。

## 2. 写作层面（`check.json` 里的 high）

| 检查项 | 什么情况下触发 | 处置 |
|---|---|---|
| `number_not_in_material` | 正文出现材料里没有的数字 | 删掉或换回材料里的值；确需补充的写进 `gaps.json` |
| `number_unit_mismatch` | 数值与单位对不上（`512` 写成 `512k`） | 按材料修正单位 |
| `protected_token_not_in_material` | 版本号、路径、种子被改写 | 逐字还原 |
| `seed_missing` / `version_missing` | 材料给了种子/版本，正文没写 | 补上 |
| `param_value_not_in_material` | 参数表里的取值不在材料数字集合里 | 改回材料值；`48` 不会因为材料里有 `8,400` 就算命中 |
| `param_candidates_uncovered` | 配置里的参数没进参数表 | 补行，或说明为何省略 |
| `param_source_missing` | 参数行没写来源 | 补「文件:行号」 |
| `conflict_unreported` / `conflict_value_unwritten` | 同名参数取值冲突却没说/没说选了哪个 | 正文选定一个并写理由，`gaps.json` 记 high |
| `split_mismatch` / `split_terms_incomplete` | 划分比例与材料不符，或缺 train/val/test 口径 | 按材料改写 |
| `baseline_not_in_text` / `baseline_not_in_material` | 对照实验没写，或写了材料里没有的基线 | 对齐材料，删掉臆造的对照 |
| `limit_not_written` / `limit_too_vague` | 没有限制，或写成"有待进一步研究" | 改成具体失效场景 |
| `repro_incomplete` | 版本/环境/种子/命令四项缺项 | 补齐 `repro.json` |
| `repro_command_not_in_material` | 复现命令在材料里找不到 | 只写材料里出现过的命令 |
| `source_fact_unknown` | `source_map.json` 引用了不存在的事实编号 | 改成 `facts.md` 里真实存在的编号 |
| `source_quote_not_found` | 引文在材料里找不到（被改写或编造） | 逐字取回原文 |
| `paragraph_unmapped` | 某段正文没有来源映射 | 补映射，或删掉无依据的段落 |
| `section_missing` / `section_order` / `no_headings` | 六节不全、顺序错、没有标题 | 按固定骨架补齐 |
| `steps_too_few` / `step_no_command` / `step_no_io` | 步骤太少、没有可执行入口、没写输入输出 | 每个步骤写清输入/动作/输出 |
| `element_absent_silent` / `element_not_declared` / `element_not_written` | 要素缺失却没说、没声明、或声明了没写 | 三者必须一致 |

## 3. 环境问题（退出码 1）

| 现象 | 原因 | 处置 |
|---|---|---|
| `ModuleNotFoundError: fitz` | 材料含 PDF，未装 PyMuPDF | `pip install pymupdf`，或先把 PDF 转成文本再喂 |
| `--case` 路径错误 | 相对路径按 case 文件所在目录解析 | 用绝对路径或改到正确目录 |
| 权限不足读材料 | 文件被占用/无读权限 | 换副本，并在 `gaps.json` 记录"某材料未读入" |

## 4. 不要做的事

- **不要**为了让 `check.json` 变绿而删掉 `source_map.json` 里的条目（那会把"未映射"变成"未覆盖"，问题没消失）。
- **不要**用配置里的值覆盖日志里的值来"消解冲突" —— 冲突要报给作者，不是自己拍板。
- **不要**把材料里没有的数字写进正文再靠 `tolerance` 蒙混，`number_not_in_material` 按精确集合比对。
- **不要**在 `status=failed` 时把 `methods.md` 手动改成空文件交上去，那是伪造产物。
