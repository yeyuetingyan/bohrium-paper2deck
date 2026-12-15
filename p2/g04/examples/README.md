# examples/ — 自备样例（输入与期望）

提交包只收纯文本，所以这里**不放图片**：图由 `make_examples.py` 现场画出来
（与修复流水线用的是同一套绘制原语，画完立刻就能拿来跑）。

## 两种用法

**A. 一次生成五个案例并跑完整链（自检就是这么用的）**

```bash
python examples/make_examples.py --out /tmp/g04ex
# 然后对 /tmp/g04ex/<case>/ 依次跑 workflow 的七条命令
```

五个案例覆盖的失败面：

| 目录 | 案例 | 考察点 |
|---|---|---|
| `typographic/` | EX1 中文错字 | 文字正好压在一根网格线上：擦除时**行修复必须把网格线接回来** |
| `bilingual/` | EX2 长中英双语 | 空间窄、中英都要放：换行 / 字号搜索 / 两行不重叠不压图形 |
| `english_symbols/` | EX3 英文漏符号 | `10 cm` → `10^18 cm^-3`：逐字一致、语言版本为英文 |
| `tight_box/` | EX4 小方框夹缝 | 被两条框线夹住：字号必须缩，但不得溢出、不得吃掉框线 |
| `remove/` | EX5 阈值注释删除 | `action=remove`：旧墨迹实测清零，旁边的坐标标签不能动 |

**B. 直接看静态样例（`case-bilingual/`）**

`examples/case-bilingual/` 里是一份**手写的静态输入**（`case.json` / `task.md` /
`capability_scope.json` / `font_rules.json` / `expected.json`），但没有 `original.png` ——
请用 `make_examples.py` 生成对应图片：

```bash
python examples/make_examples.py --out /tmp/g04ex          # 生成图片
cp examples/case-bilingual/*.json examples/case-bilingual/task.md /tmp/g04ex/bilingual/   # 覆盖成静态输入
```

它的价值是让你**一眼看清输入契约长什么样**：`task.md` 用 markdown 表格给出
`| 原文字 | 修正后文字 | 位置 |`，`font_rules.json` 给出字体族与最小字号 pt，
`capability_scope.json` 给出语言版本与禁止项，`expected.json` 写明正确结果应该满足什么。

## 每个案例目录里的文件

| 文件 | 作用 |
|---|---|
| `case.json` | `case_id` + `output_contract`（模拟平台下发的契约） |
| `task.md` | 题面：要改哪些标签、改成什么、位置说明、语言版本 |
| `capability_scope.json` | 允许/禁止的操作 + 语言版本 |
| `font_rules.json` | 字体族、最小字号、行距 |
| `original.png` | **由生成脚本绘制**（不在包内） |
| `expected.json` | 期望：语言版本、每条 `old → new`、以及本案例特有的考察点 |

## 期望怎么被检查

`expected.json` 由 `tests/selftest.py` 读取并转成断言：语言版本、改后文字逐字一致、
行数（双语必须两行）、字号是否发生了向下搜索、是否溢出、以及
「非目标像素不变 / 原有图形未被吃掉」两条硬指标必须为 0 改动。
