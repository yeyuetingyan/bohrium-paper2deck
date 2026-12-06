# SUBMISSION.md

## 好任务

**面向的任务**：**审稿回复与返修**——把「意见清单 + 指定版本稿件」变成可直接交编辑部的三件套：改好的稿子、逐条回复信、每处改动的定位（外加"补不了"的证据清单）。

**适用对象与场景**：收到 major/minor revision 的作者；第二轮返修要核对"上一轮答应的改了没"；需要向编辑交代"改在哪儿"的场合。

**典型输入**：`materials/manuscript-baseline.md`（基线稿）、`materials/reviewer-comments.md`（意见摘要）、`case.json`（合同字段）。
**期望产出**：`revised.md`、`response-letter.md`、`change_log.json`、`evidence-gaps.json`、`result.json`、`verification.json`。

**明确不处理**：PDF/LaTeX 排版、图件重绘、文献真实性联网核验、学术判断对错。

**为什么值得做**：返修最容易翻车的地方不是"写得不好看"，而是三件事：
① **答一半**（一条意见里有 3 个子要求，只答 1 个）；
② **说了没改**（回复信写"已修改"，稿子里那段其实没变）；
③ **冒称**（"我们已补做实验"——其实没做）。
这三件事全都能被机器核验（子要求编号、`quote_before`/`quote_after` 双向逐字、禁用话术扫描），所以值得做成带核验的流水线。

## 好作品

| 部分 | 职责 |
|---|---|
| `scripts/revkit.py` | 原语：意见拆条与子要求切分、类型/严重度判定、稿件分节分段、引文逐字比对、冒称话术表 |
| `scripts/revision_prep.py` | 预处理：拆意见 → `C01.1…`、切稿件 → 节/段/偏移、读合同、生成待补证据骨架 |
| `scripts/revision_assemble.py` | 十三项核验 + 生成回复信/变更记录/证据清单 + 状态判定（`blocked` 时 rc2） |
| `references/comment-taxonomy.md` | 意见分类法与决策/语气对照表 |
| `references/response-template.md` | 回复信模板（可直接改成别的期刊格式） |
| `examples/` | 合成案例：基线稿 + 3 条意见 + 改后稿 + 回复样例（**不是**固定案例答案） |
| `tests/selftest.py` | 25 项断言真跑全流程 |
| `demos/fail_demo.py` | 30 秒现场抓错演示 |

**主要判断规则**：

1. **子要求全覆盖**：`plan.json` 拆出 `C01.1/C01.2…`，`response.json` 少一个就判 `subs_covered` 失败。
2. **双向逐字**：`quote_before` 必须在**基线**里存在，`quote_after` 必须在**修订稿指定章节**里存在——一个证明"原来长这样"，一个证明"真的改了"。
3. **改动必须真变**：前后完全一致 → 软伤 `changes_real`（防止"声称改了没改"）。
4. **禁冒称**：扫 `已补做实验 / 已全部完成修改 / 编辑部已接受 / 审稿人写道…` 一类话术；引用审稿人原话时必须能在意见摘要里找到。
5. **证据三态**：`provided`（要有出处）/ `partial` / `not_possible`（要有原因，可附替代说明）。

## 好效果

**做过的验证**（可复跑）：

- `python tests/selftest.py` → **25 项断言全过**。
- 合成案例：3 条意见 → 6 个子要求全部有决策；4 处改动全部定位成功；1 条证据 `not_possible` 进清单；十三项核验全过，`status=ok`。
- 九组"故意做错"的回复都被抓到：
  1. 漏答一条意见 → `comments_covered` 失败、`blocked`、rc2；
  2. 漏一个子要求 → `subs_covered` 失败；
  3. 决策写成 `maybe` → `decisions_valid` 失败；
  4. 声称改了但修订稿里找不到 → `actions_located` 失败；
  5. `quote_before` 基线里没有 → `quote_before_in_baseline` 失败；
  6. 伪造审稿人原话 → `no_fabricated_quotes` 失败；
  7. 写"我们已补做实验" → `no_forbidden_claims` 失败；
  8. `not_possible` 不写原因 → `evidence_valid` 失败；
  9. 声称改了的段落前后一模一样 → 软伤 `partial`。
- 两条降级：没有稿件/意见 → `no_manuscript` rc2；没有预处理产物 → `no_plan` rc2。

**仍会失败或有限制的地方**（如实写）：

- **不联网核文献**：新增引用的真实性需要人工确认，工具只在 `uncertainties` 里提示。
- **意见摘要里的"子要求"是靠分隔符与列表标记切的**：一条意见用长从句列了 4 个要求时可能切少（切少只会少要求，不会伪造）。
- **不做学术判断**：回复说得对不对、反驳站不站得住，工具不评价。
- **跨轮历史台账**：只核验本轮"改动 ↔ 修订稿"，多轮承诺追溯需要把上一轮 `change_log.json` 一并给出。
- 没有在真实期刊返修材料上做过对照实验；本包不含固定案例答案。
