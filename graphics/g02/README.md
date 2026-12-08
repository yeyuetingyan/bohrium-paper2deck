# 科研绘图 · G02 关系图的箭头校正与版面重排

把科研关系图按给定关系清单重建：修正连错与方向相反的箭头，按目标版面重排（横版 ↔ 竖版），
保证节点、标签、关系完整且不重叠。

## 目录

| 文件 | 作用 |
|---|---|
| `SKILL.md` | Skill 入口（Workflow / Validation / Failure modes / 能力边界） |
| `relayout.py` | 运行时脚本：`relayout.py <案例目录> <输出目录>` |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果 |

## 快速开始

```bash
pip install matplotlib
python relayout.py <案例目录> <输出目录>
```

输出：`figure.png`（200 dpi）、`figure.svg`、`changes.md`、`changes.json`、`result.json`。

## 设计要点

1. **以关系清单为唯一真值重建**：不逐像素修补（改不动语义），也不让生图模型重画（会丢关系）。
2. **容错解析**：节点兼容 `nodes|entities|objects`，关系兼容 `{source,target}`、`[a,b]`、`"A->B"` 三种写法；
   版面兼容 `vertical/竖/portrait` 与 `horizontal/横/landscape`。
3. **关系完整性优先**：edges 里出现但节点表没写的对象会补进节点表——宁可多画一个节点，也不丢一条关系。
4. **分层与不重叠**：Kahn 拓扑排序 + 最长路径分层；槽位按 `box_w + h_gap` 计算，几何上保证盒子不相交。
5. **箭头贴边**：端点取中心连线与盒子的交点，箭头从边缘出发、落在边缘。
6. **差异说明**：材料若另给了「原图关系清单」，逐条 diff 出**删除的错连线 / 新增的关系 / 保留的关系**。
7. **契约**：读 `case.json` 的 `case_id` 与 `output_contract`，产物按契约命名，`result.json` 回写 `outputs`。

## 自检

`tests/selftest.py`：30 条断言（解析 / 渲染 / 分层 / 差异 / 契约 / 缺材料降级）。
