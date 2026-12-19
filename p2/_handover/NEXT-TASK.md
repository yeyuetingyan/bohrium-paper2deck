# 当前指令（唯一入口）

**这条文件就是"现在该干什么"。以后每轮只更新这里，不用每次贴新的路径。**

---

## 现在要做的事

**读 ohrium\status\TASK-mda-FIX-2026-12-19.md，按 §1 的三处改动修 p2/mda：**

1. scripts/mda_case.py _extract_datasets()（L182-189）：**显式声明（case.json）的数据文件不再被
   is_documentation_file() 跳过** —— 现在文件名含 	ask/notes/meta/schema 任一 token 就被跳过，
   把 ok 打成 locked。保留 meta_names（case.json/task.md）与目录自动发现的过滤。
2. **快照"未产出/未核"与"哈希不符"分开**（mda_manifest.py:55-104 · mda_guard.py:45 ·
   mda_verify.py:430-465 · un_analysis.py:950-967）：环境/路径导致没产出快照 → unknown/soft、
   aw_snapshot.verification="not_verified"，**不降 status**；只有"快照存在但 sha 不符"才 fail。
   （对齐 ppt/ppt2/p2ppt 已经改好的 P5/P6/P7 语义。）
3. 顺手补两个洞：un_analysis.py:983-987 给 igures_rel 补 "role": ch.get("role")；
   mda_verify V8 增加 manifest.inputs[].sha256 == snapshot_sha256 交叉核对（关掉源变化假绿）。

## 交付（改完**先报读数，不要提交**）

`
① tests/selftest.py 读数（≥55，rc=0）
② 包体预检：文件数 / 总字节 / 最大单文件 / 无 __pycache__ 无二进制无软链
③ repo-sync 逐文件 MD5 一致 + 已推 GitHub（给 commit）
④ 干跑 --dry-run：rc + bundle_bytes + bundle_sha256
⑤ 三处改动各自的 before/after 证据（declared_docname 改前 blocked→改后 ok；
   snapshot_dir_collision 改前 partial→改后 ok；snapshot_tamper 仍 partial）
⑥ 一句"这一版比 170492 强在哪、且为什么是可被评分的强"
`

## 口径（不许含糊）

- **不许宣称"必涨"**：这是**防边界事故**，不是解释 −6.67。三类 UCI 正常路径上 R1/R2 产物逐字节相同。
- 榜面保 78，这一笔**下界无损、上界是单题前 5（78.33 那条线）**。
- 改完等 lead 复核读数；**复核通过才交**，交后给 attempt id + contest_upload_quota，更新 ledger。
- 硬约束照旧：S06 冻结、G04 封存、stats 暂缓、不盲交、包体预检、token 不落盘。
