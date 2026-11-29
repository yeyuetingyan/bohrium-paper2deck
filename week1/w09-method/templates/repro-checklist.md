# 复现清单模板（`repro.json`）

判据只看四项是否齐、值是否在材料里：**版本 / 环境 / 种子 / 命令**。缺任一项 → `repro_incomplete`（high）。

```json
{
  "schema": "method-repro/1.0",
  "versions": {
    "python": "<逐字取自材料>",
    "torch": "<…>",
    "cuda": "<…>",
    "cudnn": "<…>",
    "driver": "<…>"
  },
  "environment": {
    "os_hint": "<节点名或系统>",
    "requirements": "<requirements.txt 是否存在；有没有写死关键版本>",
    "env_vars": {"CUDA_VISIBLE_DEVICES": "<值>"},
    "hardware": "<GPU 型号 × 数量 / 内存>"
  },
  "seeds": {
    "python_seed": "<值>",
    "note": "<重复次数与统计口径>"
  },
  "commands": [
    "<数据准备命令，逐字取自材料>",
    "<训练命令，逐字取自材料>",
    "<评测命令>"
  ],
  "checkpoint": "<权重路径>",
  "data_files": ["<训练/验证/测试文件路径>"]
}
```

## 四项判据的细节

| 项 | 合格标准 | 常见不达标 |
|---|---|---|
| 版本 | 至少框架与 CUDA 有值，且逐字来自材料 | 只写"最新版"；版本号来自记忆 |
| 环境 | 硬件 + 依赖来源（requirements / 镜像） | 只写"A100"不写数量与显存 |
| 种子 | 有具体数值 | 写"固定随机种子"但不给值 |
| 命令 | 材料里出现过的命令，能直接粘到终端跑 | 命令是"应该这样跑"的推测 |

## 两条硬规矩

1. **命令必须是材料里出现过的字符串**，`repro_command_not_in_material` 会做子串核对；自己补的命令不算复现依据。
2. **`requirements.txt` 没写死 CUDA 版本时，正文必须说明"以日志记录为准（需作者确认）"** —— 不要把日志里的版本当成 requirements 的承诺。

## 与其他文件的关系

- `params.tsv` 是"参数取值"，`repro.json` 是"怎么跑起来"，两者不重复。
- `elements.json` 的 `repro` 要素 `evidence` 应指向 `repro.json` 与本节正文段落。
- 缺项一律进 `gaps.json`，`severity` 至少 `high`。
