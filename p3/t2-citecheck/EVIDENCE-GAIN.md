# EVIDENCE-GAIN · 同输入对照与可复现证据

> 对应评分项「使用增益 25 分」：质量增益 15 · 效率增益 5 · **增益可验证性 5**（同输入、同工具权限下证明改善）。
> 全部证据可用本包文件复跑；原始输出路径见下。

## 1. 我们实测到的"质量控制"证据（可直接复跑）

| # | 证据 | 复跑命令 | 结果 |
|---|---|---|---|
| 1 | 11 项 Validation（9 硬 + 2 软）签名为硬/软两档，硬伤即 `blocked` + `rc=2`；`contract_fields_present` 当前恒通过（见 BLIND-T2-merge-2026-12-23） | `python tests/selftest.py --json tests/selftest-report.json` | **24/24 通过，rc=0** |
| 2 | 10 组"故意做错的审查单"全部被抓：定位不存在 · 引文对不上 · 类别越界 · 严重度越界 · 缺引用记录 · 编号不在文献表 · 空泛建议 · 冒称联网核实 · 诚实否认不误报 · 严重度失真 | 同上（断言逐条打印） | 10/10 命中 |
| 3 | 2 条降级路径（缺稿件 → `rc=2 no_manuscript`；硬伤 → `blocked`） | 同上 | 2/2 按预期 |
| 4 | 脚本回原文**逐字核验** `quote`，不靠模型自证 | `audit_assemble.py` → `output/verification.json` | 逐条落盘 |

**证据文件**：`tests/selftest-report.json`（生成物，随包）· 运行日志可重跑得到。

## 2. 质量增益的"机制"证据（为什么比裸 Agent 强）

裸 Agent 做引用核验的典型失败：给一段总体评价、不指原文、不查文献表编号、建议空洞、冒称已核实。
本包把这五件事都变成**机器可判的检查**：

```
findings_located        location 必须指向真实存在的段（para_id ∈ plan.json）
quotes_verbatim         quote 必须在该段逐字命中（脚本回原文，不信模型自述）
citations_valid         引用类发现必须 resolved 到文献表编号，或 unresolved 给原因
suggestions_executable  建议必须含动作动词；"建议加强论证"直接判失败
no_forbidden_claims     不许冒称（否定语境不误报）
```

⇒ 相同输入、相同工具权限下，**加载本 Skill 的输出受硬门约束**（不达标就 `blocked` 不交），
裸 Agent 的输出没有这道约束 —— 这就是"质量增益"的可验证机制。

## 3. 效率增益的证据

- 预处理 + 核验装配是**纯脚本**；Agent 只出一遍审查单（`work/audit.json`），不做逐条回查
- 自检从零到跑完：见 `tests/selftest-report.json` 与运行耗时；脚本仅用标准库、无安装步骤
- 一键产出 6 个文件（result.json / findings.md / findings.csv / citation-audit.json / report.md / verification.json）

## 4. 尚未测量（如实写，不冒称）

- **未在真实基础 Agent 上做同案例盲测**（无 Skill 的裸跑 vs 加载 Skill 的跑）——需要平台容器与基础 Agent；
  建议测法：同一份 `case.json` + `manuscript.md`，A 组不给 Skill、B 组加载 Skill，
  比较（召回 · 定位精度 · 误报数 · 人工返工条目 · 耗时）。
- 以上第 1–3 节是**机制与结构证据**；第 4 节是**边界声明**。
