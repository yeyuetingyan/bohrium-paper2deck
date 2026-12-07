# references/relations.md — 受控关系词表与绘图语法

关系类型不是自由文本。脚本按这张表判断"证据句里的线索是否支持所画的关系类型"，
核验器也按这张表判「方向是否画反」。

| type | 含义 | 原文线索（任一命中即可） | 反向线索（命中即判方向存疑） | 画法 |
|---|---|---|---|---|
| `activates` | 激活 / 促进 / 上调 / 增强 / 诱导 | activat, promot, upregulat, enhanc, induc, stimulat, increase, 激活, 促进, 上调, 增强, 诱导 | inhibit, suppress, downregulat, repress, 抑制, 下调, 阻遏 | 实线 + 箭头（红） |
| `inhibits` | 抑制 / 阻遏 / 下调 / 沉默 / 阻断 | inhibit, suppress, downregulat, repress, silenc, block, attenuat, reduc, 抑制, 阻遏, 下调, 沉默, 阻断 | activat, promot, upregulat, enhanc, induc, 激活, 促进, 上调 | 实线 + 平头（蓝） |
| `binds` | 结合 / 互作 / 复合 | bind, interact, complex, associat, 结合, 互作, 相互作用, 复合 | — | 实线 + 菱形（紫） |
| `contains` | 包含 / 组成 / 属于 | contain, compris, consist, includ, subunit, part of, 包含, 组成, 属于 | — | 框线（绿） |
| `upstream_of` | 上游 / 先于 / 依赖 | upstream, prior to, preced, depend, requir, 上游, 先于, 依赖 | downstream, 下游 | 实线 + 箭头（棕） |
| `transforms` | 转化为 / 生成 / 催化 | convert, transform, cataly, yield, produce, generat, 转化为, 生成, 催化 | — | 实线 + 箭头（青） |
| `parallel_with` | 并列 / 同时 | in parallel, simultaneous, meanwhile, co-occur, 并列, 同时, 平行 | contain, subunit, 包含 | 虚线（灰） |

## 三条硬规则

1. **一句话只支持它自己的线索。** 关系必须来自**同一句话**：句子里既有方向线索，又同时出现两个实体。
   跨句拼出来的关系一律不进候选（`schematic_prep.py` 按句切片，不按段落）。

2. **否定句不画关系。** 句子出现 `does not / no direct / not report / 未 / 无 / 不 / 没有` 等否定线索时，
   该句里的关系线索默认"材料在说明它不存在"，一律不画，写进 `withheld` 并附理由。
   例：`the source does not report a direct physical interaction between SIRT1 and SOD2`
   → `SIRT1→SOD2 binds` 不画。

3. **歧义不猜。** 同一对实体在同一材料里出现互斥关系（如 `AKT1→FOXO3` 既有 `activates` 也有 `inhibits`），
   或同一句里正反线索并存，都判为"需人工裁决"，不自动画，写进 `withheld`。

## 与其他机制的关系

- 这条词表同时被 `schematic_kit.RELATION_GRAMMAR` 引用；改词表要同步改代码，两边不一致会导致核验与绘图打架。
- 图例颜色由类别（`categories`）或关系类型决定；`V08` 会核对"图例颜色 = 该类别实体的实际配色"。
