# Demo（示例夹具，不是正式案例结果）

本目录所有内容都是合成的接口示例，用于展示“输入 → 调用 → 示意输出”的完整形态；不包含真实实验数据、真实文献或正式测试案例答案。

## 调用

```bash
# 1) 索引（--input 指向本目录，--work 用临时目录）
python scripts/pw_prep.py --input examples/demo --work /tmp/demo-pw-work

# 2) 把示例计划放到 work
cp examples/demo/plan.json /tmp/demo-pw-work/plan.json

# 3) 渲染 -> 核验 -> 组装
python scripts/pw_draft.py --work /tmp/demo-pw-work
python scripts/pw_check.py --work /tmp/demo-pw-work
python scripts/pw_assemble.py --input examples/demo --work /tmp/demo-pw-work --out /tmp/demo-pw-out
```

## 示意输出（示例，不是正式结果）

- `manuscript.md`：`## Results` 下两段；第一段带 `[S1]`，第二段引用缺失页的 Table 2。
- `result.json` 关键形态（省略长字段，数值为示例）：

```json
{
  "case_id": "demo-paperwrite-001",
  "status": "partial",
  "summary": {"n_sections": 1, "n_paragraphs": 2, "n_claims": 2,
              "n_supported": 1, "n_unsupported": 0, "n_not_verified_claims": 1},
  "unsupported_claims": [],
  "not_verified": [
    {"type": "input_gap", "missing_id": "M2", "reason": "missing_page"},
    {"type": "claim_not_verified", "claim_id": "C2", "code": "missing_evidence",
     "evidence_id": "M2", "reason": "missing_page"}
  ],
  "claims": [
    {"claim_id": "C1", "status": "supported", "severity": "none",
     "locators": [{"path": "demo_notes.md", "page": 2}]},
    {"claim_id": "C2", "status": "not_verified", "severity": "amber",
     "reasons": [{"code": "missing_evidence", "reason": "missing_page"}]}
  ],
  "checks": {"status": "pass", "hard_failures": []}
}
```

- `report.md` 会含“论断—证据映射表”“红色未支持论断（不得作为结论）”“not_verified（缺失页/数据/全文或定位）”等小节。

**注意**：以上 JSON 是接口示意（手写摘录），不是本包对本夹具运行结果的逐字复制；实际字段以运行输出为准，且本目录不是正式测试案例。
