# 回复信模板（可直接改成目标期刊格式）

> 生成器：`scripts/revision_assemble.py` 会按 `response.json` 自动产出 `response-letter.md`。
> 下面这份是"手改版"模板，供需要贴合期刊格式时使用。

## 结构

```
Response to Reviewers · <稿件编号/版本>

Dear Editor and Reviewers,

We thank the reviewers for their careful reading. Below we respond point by point.
Our changes are located in the revised manuscript by section and paragraph;
quotations of the original and revised text are given for each change.

## Reviewer comment 1
> <原意见摘要（逐字，不得改写）>

**Decision**: accept / partial / reject
**Response**: <一句话结论；partial/reject 必须给理由>
**Changes**:
- <章节 / 段> ："<原文>" → "<改后>"
**Supporting evidence**: <kind / status / pointer>

（重复 per comment；子要求用 1.1、1.2 编号回应）

---

## Notes on limitations
- 未补做的项目：<列出 not_possible 的条目及原因与替代处理>

## Declarations
- 本回复未声称补做实验、未声称编辑部决定；未能补做的部分已在上述 Notes 中说明。
```

## 写作要点

1. **逐字引用意见**：改写意见措辞会被视为答非所问（工具也会扫"引号里的话能不能在意见摘要里找到"）。
2. **一处改动一行**：`原文 → 改后` 必须都能在指定版本里定位；跨节改动拆成两行。
3. **不要"感谢式回应"**：先给决策，再给动作，最后给证据；感谢只出现在开头一段。
4. **不可补做项集中放 Notes**：编排上单独列出，比分散在每条里更容易被编辑接受。
5. **版本身份写清**：回复信标题写清稿件编号与版本（如 `v2`），避免与上一轮混淆。
