# paper-latex

把一份 LaTeX 工程改到「编译得通、改得对、交得可用、复现得了」，并且每一步都留下可逐条回查的证据。
面向学术写作场景的 LaTeX 写作与编译 Skill。

## 它解决什么

| 场景 | 没有 Skill 时 | 有这个 Skill 时 |
|---|---|---|
| 编译失败 | 从几百行日志里逐条猜位置 | 环 1 直接给文件与行号级问题清单，环 5 真编译并解析日志 |
| 只看正文、漏掉材料里别的东西 | 数据文件、编译日志、代码、附录全靠记性 | 环 2 把 9 类来源逐条抄成带行号的事实（`sampling.json`） |
| 结构靠人预置 | 骨架与材料无关，写着写着就跑偏 | 环 3 用材料自己的导言区与真实 `\section` 生成骨架，每节留来源与 TODO |
| 交叉引用/表格/公式对不上 | 反复编译、反复肉眼核对 | 静态核验先清点编号、列数、`\cite` 与 bib 条目一致性 |
| 汇报修了什么 | 只有一句话"修好了" | 每条改动带 `before`/`after`/`reason`/`source`，可回查 |
| 换台机器复现 | 靠记忆敲命令 | `compile_plan.json` 记下引擎、轮次与命令；`environment/resources.yaml` 声明运行时 |

## 目录

```
SKILL.md                 五环链路的说明与调用方式（Skill 入口）
README.md                本文件
environment/
  resources.yaml         资源入口：脚本、参考、示例、预装运行时、输入输出位置
scripts/
  texkit.py              共用核：工程解析、编号清点、日志解析、简写与转义处理
  tex_prep.py            环 1-2：静态核验 + 九类采样 → structure.md / issues.jsonl / sampling.json / sampling.md
  make_skeleton.py       环 3：机器骨架 → skeleton.tex / skeleton.json
  tex_assemble.py        环 5a：核验 + 真编译（含 \input 包含树 staging）+ 导出 → output/
  answer_contract.py     环 5b：合同字段交付成内容 + 16 项核验 → verification.json
  selfcheck.py           自检：五环真跑 + 故障注入，26 项断言
references/
  log-parsing.md         编译日志的错误分类与定位规则
  verification-rules.md  核验的口径、判据与降级路径
examples/
  minimal-call.md        最小调用示例
  sample_project/        最小可跑示例工程（main.tex / sections/method.tex / references.bib / factsheet.md）
execution/
  results/selfcheck.json 最近一次自检报告（由 scripts/selfcheck.py 生成，可重跑复现）
```

## 快速开始

材料相对路径按「case 目录 → 当前目录 → `/app/work` → `/input` → `/app`」依次解析；
平台把材料放在 `/app/work`、`case.json` 放在 `/input` 时，下面这样直接跑即可。

```bash
# 环 1-2
python scripts/tex_prep.py    --case examples/sample_project/case.json --out /tmp/work
# 环 3
python scripts/make_skeleton.py --work /tmp/work
# 环 4：Agent 读 /tmp/work/sampling.md、structure.md、skeleton.tex，写六份交付物到 /tmp/work
# 环 5
python scripts/tex_assemble.py    --case examples/sample_project/case.json --work /tmp/work --out /tmp/out
python scripts/answer_contract.py --case examples/sample_project/case.json --out /tmp/out
```

示意输出（**示例，不是正式案例结果**）：

```json
{"compile_status": "ok", "case_status": "complete", "checks_passed": 16, "checks_total": 16}
```

## 两个状态

- `compile_status`（`ok` / `failed` / `not_attempted`）：来自真编译，没引擎就是 `not_attempted`。
- `case_status`（`complete` / `incomplete` / `blocked` / `failed`）：来自 16 项核验，缺必填项不开绿灯。

其中两项是这一版新加的"过程核验"：`sampling_recorded`（采样清单必须真的登记过，且每类写了"用了没 + 理由"）
与 `skeleton_from_material`（骨架由材料生成，且不含材料之外的新数字）。

## 自检

```bash
python scripts/selfcheck.py --json execution/results/selfcheck.json
```

会在临时目录真跑五环并注入故障：A 基线 14 项、B 对照 3 项（完整采样 vs 只读正文的事实条数与类别数必须严格更多）、
C 反例 5 项（采样不写理由 / 骨架塞材料外数字 / 删交付稿 / 伪造来源引文 / 诊断留高危项，都必须让对应核验变红）、
D 降级 4 项（缺 case / 无 `.tex` / 缺采样 / 产物目录不存在 → 退出码 2）。

## 退出码

| 码 | 含义 |
|---|---|
| 0 | 正常完成（`status` 可能是 `ok` 或 `partial`） |
| 2 | 材料不可用（无 case / 无材料 / 空 / 读不出 / 无 `.tex`）或交付稿缺失、缺采样 |

## 版本与维护

- 版本：`texkit/answer/1.0`（2026-12-01）。
- 维护：改动 `scripts/` 后请重跑 `python scripts/selfcheck.py`（26 项断言），再跑装配与交付两步确认端到端。
- 兼容性：Python ≥3.9（仅标准库）；TeX Live 2022+ / MiKTeX 22+。

## 已知限制

- 只处理文本型 LaTeX 工程；`.cls`/`.sty` 内部逻辑不重写，只报冲突。
- 不代装宏包/字体（可能触碰权限），只给命令与替代方案。
- 版式美观属人工判断，本 Skill 只给规范检查结果。
- 编译成功不等于学术内容正确。

## 来源

- 仓库：见 `GITHUB_URL.txt`
- 许可与复用：脚本与文档可整体复制到其他 LaTeX 工程使用，保留本文件即可。
