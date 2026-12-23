# 最小调用示例（example · 非正式案例结果）

> ⚠️ 本目录里的 `example-audit.json` 是**示意输出**（`work/audit.json` 的写法示例），
> 用来演示接口与完整使用流程，**不是**平台固定 3 个案例的结果。

## 输入

见 `manuscript.md`（2 段、1 条引用 [1]，文献表缺 [2] 的条目以演示"引而未列"）。

## 调用

```bash
python scripts/audit_prep.py --input examples/minimal --out /tmp/work
# （Agent 读 /tmp/work/plan.json，写 /tmp/work/audit.json —— 写法见 example-audit.json）
python scripts/audit_assemble.py --work /tmp/work --out /tmp/out
```

## 示意输出（节选）

```json
{"status": "ok",
 "findings": [{"category": "citation_support", "severity": "major",
   "location": {"section": "结果", "para_id": "p002"},
   "quote": "本方法使产率提升 30%[1]",
   "claim_id": "CL002",
   "citation_record": {"kind": "resolved", "ref_number": "1", "support_level": "partially_supported"},
   "detail": "引文只报告 15% 提升，与 30% 不符",
   "suggestion": "把 30% 改为引文实际报告值，或将论断降级为定性表述"}],
 "citation_parse": {"cited_but_missing_in_bib": ["2"], "in_bib_but_never_cited": []}}
```

完整示意见同目录 `example-audit.json`（按它实跑：`prep rc=0` → `assemble rc=0` → `status=ok`、11/11 checks 通过）。
