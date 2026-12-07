# references/interactions.md — 相互作用词表、端点语义与命名规范

## 一、相互作用类型 → 端点样式（**一种类型独占一种端点**）

端点样式必须承载语义：改一个端点就等于改一个论断。核验项 `B16` 会检查两类相互作用是否共用了同一种端点。

| type | 含义 | 端点样式 | 线型 | 颜色 |
|---|---|---|---|---|
| `activates` | 激活 / 促进 | 实心箭头 | 实线 | 绿 `#1a7f37` |
| `inhibits` | 抑制 / 阻遏 | 平头（T 形） | 实线 | 红 `#c0392b` |
| `phosphorylates` | 磷酸化 | **P 圈** | 实线 | 紫 `#8e44ad` |
| `ubiquitinates` | 泛素化 | **U 圈** | 实线 | 橙 `#d35400` |
| `modifies` | 甲基化 / 乙酰化等其他修饰 | **M 圈** | 实线 | 棕 `#5d4037` |
| `binds` | 结合 / 互作 | 菱形 | 实线 | 深蓝 `#2c3e50` |
| `recruits` | 募集 | 细空心箭头 | 实线 | 青 `#16a085` |
| `transcribes` | 转录调控 | 粗空心箭头 | 实线 | 灰 `#7f8c8d` |
| `transports` | 转运 / 易位 / 分泌 | 箭头 + 尾部双斜杠 | **虚线** | 蓝 `#2980b9` |
| `cleaves` | 切割 / 剪切 | 剪刀 | 实线 | 玫红 `#c2185b` |

原文线索（用于判定证据是否支持该类型）与**反向线索**（命中即判方向存疑）见 `scripts/biokit.py`
的 `INTERACTION_GRAMMAR`；方向敏感类型（`activates` / `inhibits` / `phosphorylates` /
`ubiquitinates` / `transcribes` / `cleaves` / `modifies`）会被 `B06` 核验。

## 二、三条硬规则

1. **一句话只支持它自己的线索。** 关系必须来自**同一句话**：句子里既有方向线索，又同时出现两个实体。
   同一句话可能映射出多条平行关系（如 `IKBKB phosphorylates NFKB1 ... and activates transcription`）——
   `bio_prep.py` 会把线索位置最靠前、无方向风险的那条标为 `is_primary`，其余放进 `alternatives`，
   **由 Agent 决定画哪几条，不要全画**。

2. **否定句不画关系。** 出现 `does not / no direct / not report / no evidence / 未 / 无 / 不 / 没有 /
   independent of / not required` 等线索时，默认"材料在说明它不存在"，一律不画，写进 `withheld` 附理由。

3. **歧义不猜。** 同一对实体出现互斥类型，或同一句正反线索并存 → 交人工裁决，不自动画。

## 三、亚细胞区室（布局的层级顺序，从外到内）

| id | 中文 | 布局层 | 典型实体 |
|---|---|---|---|
| `extracellular` | 细胞外 | 第 1 层 | 分泌型配体、细胞因子 |
| `membrane` | 细胞膜 | 第 2 层 | 受体、跨膜蛋白、通道、转运体 |
| `cytoplasm` | 胞质 | 第 3 层 | 激酶、接头蛋白 |
| `organelle` | 细胞器 | 第 4 层 | 线粒体蛋白、内质网、高尔基、溶酶体 |
| `nucleus` | 细胞核 | 第 5 层 | 转录因子、染色质相关蛋白 |

**拓扑规则（核验项 B07 / B08）**

- 名称本身暗示跨膜的实体（`... receptor` / `transmembrane` / `channel` / `transporter`）**必须**归 `membrane`；
- 跨度 > 1 层的关系只允许**有明确机制**的类型：转运、磷酸化、泛素化、修饰、切割、募集；
  「结合」这类直接物理接触不能跨两层（`extracellular → nucleus` 用 `binds` 会被判硬伤）；
- 跨度 > 2 层一律要求声明为 `transports` 并说明机制；
- 证据句描述的是出核/入核/易位却写成 `binds` → 判错。

## 四、基因与蛋白的命名规范（核验项 B03）

- **基因符号**：全大写正体（人类惯例），如 `SOD2`、`TP53`、`AKT1`；小鼠/大鼠基因首字母大写其余小写，如 `Sod2`。
- **蛋白**：与基因同名时，**必须显式标注** `protein` / `蛋白`（或按目标期刊惯例用正体区分），
  否则 `B03` 会报 `protein_written_as_gene` —— 这正是"同名异义"最常出错的地方。
- **物种前缀**：`hSOD2` / `Hs_SOD2` / `human SOD2` → 归一为物种 `human` + 符号 `SOD2`；
  `Mm_Sod2` / `mSod2` → `mouse` + `SOD2`。归一后同名但写法不同的两个实体，`B03` 会报警。
- **复合物/家族**：`NF-κB complex`、`forkhead family` 归 `kind: complex`，
  不得与单个成员（如 `RELA`）混用同一个节点。
