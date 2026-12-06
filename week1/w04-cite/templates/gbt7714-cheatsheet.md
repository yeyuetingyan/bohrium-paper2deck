# GB/T 7714—2015 速查（本 Skill 实际实现的子集）

## 通用形态

```
[序号] 主要责任者. 题名: 其他题名信息[文献类型标识/文献载体标识]. 出版项. 获取路径.
```

本 Skill 实现的简化形态（期刊/会议/学位论文/预印本）：

```
[N] 作者列表. 题名[J]. 刊名, 年, 卷(期): 起止页. DOI: 10.xxxx/xxxxx
[N] 作者列表. 题名[C]. 会议名, 年: 页.
[N] 作者列表. 题名[D]. 单位, 年.
[N] 作者列表. 题名[Z]. 年. DOI: 10.xxxx/arXiv.xxxx
```

## 作者

| 情形 | 写法 |
|---|---|
| 西文，≤3 人 | 全列，`姓 名缩写`，姓全大写：`VASWANI A, SHAZEER N, PARMAR N` |
| 西文，>3 人 | 前 3 人 + `et al`：`VASWANI A, SHAZEER N, PARMAR N, et al` |
| 中文，≤3 人 | `张三，李四，王五` |
| 中文，>3 人 | 前 3 人 + `等`：`张三，李四，王五，等` |
| 复姓 / 粒子 | 按原始姓名顺序保留：`van der WAALS J D`（切分可能不准，抽查前 5 条） |

## 文献类型标识

| 标识 | 类型 | 标识 | 类型 |
|---|---|---|---|
| `[J]` | 期刊论文 | `[D]` | 学位论文 |
| `[M]` | 专著 | `[P]` | 专利 |
| `[C]` | 会议论文集 | `[S]` | 标准 |
| `[R]` | 报告 | `[Z]` | 其他（含预印本） |

## 常见错误对照

| 错 | 对 | 说明 |
|---|---|---|
| `Vaswani A.` | `VASWANI A` | 姓必须全大写 |
| `VASWANI, A.` | `VASWANI A` | 姓与缩写之间是空格，不是逗号 |
| `... PARMAR N.`（5 人全列） | `... PARMAR N, et al` | 超过 3 人必须截断 |
| `doi:10.xxx` | `DOI: 10.xxx` | 统一前缀形态 |
| `Neural Information Processing Systems, 2017` | `Neural Information Processing Systems, 2017: 5998-6008` | 会议需页码 |
| 缺年份直接省略 | 留空并报 `missing_fields` | **不编造** |

## 与 Skill 输出的对应

| 产物 | 说明 |
|---|---|
| `references_gbt7714.txt` | 按新编号排序，一行一条，`[N]` 开头 |
| `check.json.issues[kind=missing_fields]` | 必需字段缺失（文章需作者/题名/年） |
| `check.json.issues[kind=doi_syntax]` | DOI 形态不合法 |
| `result.json.uncertainty` | 不联网核验 DOI 真实存在 |

`scripts/compare_baseline.py` 的 `gbt_compliance_rate` 用三条机器可判的规则（`[n]` 编号、姓全大写+名缩写、`et al`/人数、DOI 形态）估算合规率——它是**下界**，不含标点半角/全角、卷期页码范围写法等人工项。
