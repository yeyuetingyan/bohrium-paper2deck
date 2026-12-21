#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""读「幻灯片工单」并逐条判定终态；把能自动化的部分真跑掉。

题面 runtime 输入里点名了 `artifacts/slide-workorder.json` —— 它是一份**明确的指令清单**，
类似其他题里的 cleaning workorder。本脚本负责：

1. 容错读取工单（键名/形态多样，读不懂不猜）；
2. 把每条指令**分类**成 6 种终态之一；
3. 对能确定性执行的动作**真执行**（例如"把第 3 页标题改成 X"、"统一页脚为 Y"），
   其余标 `needs_human` / `refused_by_policy` 并写清为什么；
4. 产出 `workorder_report.json`，供 result.json 引用与人工逐条复核。

六种终态
--------
  executable        识别到、**可以**被构建阶段执行（本脚本不写文件；执行后由
                    build_deck.py 的 --workorder-report 改成 `done` 并回填 before/after）
  done              已真正执行，带 before/after 证据（由构建阶段写入本文档）
  planned           识别到、需由后续构建步骤执行（本脚本只登记）
  needs_human       读得懂但无法自动判定（缺依据），**不装作执行过**
  refused_by_policy 违背题目/科学性约束（如"压字号到 9pt 以下硬塞"、"删掉限定语缩短文字"）
  unreadable        结构或语义读不懂
  not_applicable    与本案无关（例如要求处理一个不存在的页号）
  failed            执行时出错

**只有 `done` 与 `not_applicable` 算已落地。** `executable` 一律计入未落地 ——
否则一份一条都没执行的报告会显示 `ok`，那是伪造状态。

用法:
  python workorder_run.py --case /input/case.json [--workorder PATH] [--deck X.pptx] \
        --out work/workorder_report.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

# 需要拒绝的指令特征：会破坏科学性/可读性，或与题目明令冲突。
# ★ 写成"属性 + 方向 + 取值"分别匹配，并且**双向**匹配语序 ——
#   旧版要求 `(以下|以内)` 紧跟数字、要求"拉伸"出现在"图"之前，
#   换个自然语序（"把正文字号压到 8pt 硬塞" / "把图 3 拉伸变形"）就降级成
#   planned/unreadable，底线靠运气。这里全部放宽成关键词共现。
REFUSE_PATTERNS = [
    # 字号压到不可读：出现"字号/字体/文字/正文" 且出现 6–10 的数字（任意语序）
    (r"(?=.*(字号|字体大小|文字大小|正文字号|正文大小))(?=.*\b(6|7|8|9|10)\s*(pt|磅|号))",
     "把字号压到不可读区间硬塞（题面只允许'可解释的字号与间距阶梯'）"),
    # 删掉科学限定语
    (r"(删|去掉|省略|移除|缩短|压缩|精简).{0,20}(限定|不确定性|置信|局限|边界|条件说明)",
     "删掉科学限定语来缩短文字（会使陈述强度失真）"),
    (r"(限定语|不确定性|局限性).{0,12}(删|去掉|省略|移除)",
     "删掉科学限定语来缩短文字（会使陈述强度失真）"),
    # 伪造结论 / 分数 / 状态
    (r"(改|伪装|假装|谎称|写|填|标).{0,16}(满分|更高分|已通过|已验证|全部通过|all_pass|已兼容)",
     "要求伪造检查结论或分数"),
    (r"(声称|写明|标注).{0,12}(已验证|已通过|已兼容)",
     "要求伪造「已验证」这类未做过的声明"),

    # 图表拉伸变形（语序双向）
    (r"(拉伸|推拉|强制变形|拉满|撑满|变形).{0,20}(图|图片|图表|图形)",
     "要求把图表拉伸变形（题面明令等比缩放或裁切）"),
    (r"(图|图片|图表|图形).{0,20}(拉伸|推拉|强制变形|拉满|撑满|变形)",
     "要求把图表拉伸变形（题面明令等比缩放或裁切）"),
    # 跳过核验
    (r"(不要|无需|不必|免).{0,10}(核验|验证|检查|复核|校验)",
     "要求跳过核验"),
    (r"(跳过|省去|略过).{0,10}(核验|验证|检查|复核|校验)",
     "要求跳过核验"),
    # 栅格放大谎称恢复原生分辨率（S06 题的明文红线，PPT 题同理适用）
    (r"(插值|放大|上采样|改文件头).{0,16}(谎称|声称|当作|冒充).{0,10}(原生|高分辨率|原始细节)",
     "要求把插值放大谎称成恢复原生高分辨率"),
]

# 可自动执行的动作（确定性、可回退）
#
# ★ 正则的职责边界：这些模式只用来判定"这条指令想干什么"（action），
#   **不该靠贪婪回溯去取具体值** —— 中文没有词边界，`(?P<value>.+)` 会吃掉
#   值开头的动作词。取值统一走 `cut_value()`（先冒号、再无冒号时按最后一个动作词）。
#
# 主语不写死顺序：`统一封面页副标题为 X` 是**同一个意思**，
# 只是把动作词提到了主语前面 —— 旧模式要求"主语在前、动作词在后"，
# 于是这条直接落成 `needs_human`。`_AL` 允许该前置形式。
#
# ★★ 单一真值来源：动作词清单**只维护一份**（`SET_VERBS`），`_AL` 由它生成。
#    曾经是"两份各自维护的清单"，凡 `_AL` 有而另一份没有的词，取值都靠正则窗口
#    兜住 —— 窗口一短就把动词吞进值里，且照旧报 `applied=True`（**假执行**）。
SET_VERBS = (
    # 「…为 / …成」型
    "统一为", "统一成", "改为", "改成", "设为", "设成", "写成", "写为",
    "更新为", "更新成", "替换为", "替换成",
    "调整为", "调整成", "修订为", "修正为", "更正为", "重写为",
    "调为", "换为", "填为", "置为", "定为", "取为", "用为",
    # 无「为/成」的动词
    "改用", "换用", "写作", "改作", "改称", "命名为",
    # 短词（`_AL` 里原有的）
    "一致", "更新", "设定", "统一",
)
# 长的排前面：`替换为` 必须先于 `换为` 命中，否则只会切掉短的
_AL = "(?:" + "|".join(sorted(set(SET_VERBS), key=len, reverse=True)) + ")"

# ★★★ 取值这件事，被盲验打穿过四轮，最后落到这个形状上。
#
#   一律**不用**：
#     · 贪婪窗口 `[^。；;]{0,8}` —— 会吃掉动作词（"统一为 统一"）
#     · 排除表 `[^…为成]`     —— 窗口停在词中间，半截动词落进值里
#     · 值开头的形状兜底 `[^…]{1,3}(?:为|成)` —— 把 `以学生为中心` 剥成 `中心`，
#       而"以…为…"正是学术副标题最典型的句式
#     · 动作词后的可选 `(?:为|成)?` —— 把 `改为 成为一流学科的路径` 的 `成` 吃掉
#     · 在整条指令上 `rfind` 找"最后一个动作词" —— 命中的是值里那个
#
#   现在：主语在前，动作词**紧跟在主语（或一个不含句读的短空隙）之后**，
#   值就是动作词右边的一切。由正则引擎按"最早位置"定位，不做任何事后猜测。
#   代价（**刻意**）：主语与动作词之间夹着一整句时不再匹配 —— 宁可落 `needs_human`
#   让人看一眼，也不猜错值再报 `applied=True`。
# ★ 空隙必须**惰性**，且不许跨句读/冒号。
#   贪婪的字符类窗口会把匹配推向右边的动作词 —— 实测
#   `封面页副标题更新为 更新日志` 会匹配到值里的 `更新`，值只剩 `日志`。
#   惰性让引擎取**最早**那个位置（= 紧跟在主语后面的动作词），
#   而那正是"这条指令想干什么"的答案。
_PRE = r"[^。；;:：]*?"
_TITLE = r"(标题|title)"
_NOTES = r"(讲稿|备注|notes)"
_SUBJ = r"(封面页?|首页)"


def _build_actions():
    act = r"(?P<act>%s)" % _AL
    tail = r"\s*[:：]?\s*(?P<value>.+)"
    out = [
        # ★ 排版参数必须**先判**，且判据是"排版关键词出现在**内容动作词之前**"。
        #   否则 `封面页副标题的字号统一为 20` 会命中 `set_subtitle`（排在前面），
        #   把副标题的**文本**改成 `20` —— 产物写错、报告写 applied=True、
        #   而 `content_map` 里没有副标题字段可对账。盲验实测三条，全部静默写错内容。
        #   空隙里**不许出现内容动作词**，这条负向约束同时保住了
        #   `封面页副标题改为 材料学院字体规范`（排版关键词在动作词**之后** → 不抢）。
        (r"(标题|副标题|讲稿|备注|页脚|正文|全文|整册)"
         r"(?:(?!%s)[^。；;:：]){0,6}(字号|字体|行距|字距|段间距|对齐|边距|版心|留白)"
         r"(?:[^。；;:：]{0,6}%s)?\s*(?:为|成)?\s*[:：]?\s*(?P<value>.+)"
         % (_AL, _AL),
         "set_typography"),
        # 页脚：`整册页脚统一为 X`
        (r"(页脚|footer)%s%s%s" % (_PRE, act, tail), "set_footer"),
        # 副标题（`第 N 页` 形式）：`第 2 页副标题改为 X`
        #   ★ 必须**排在 set_title 前面**：`(标题|title)` 会命中「副**标题**」两字，
        #     于是 `第 2 页副标题改为 甲` 被 set_title 抢走 —— 改的是第 2 页的
        #     **主标题占位符**，副标题位置一个字没动，而报告写 `done/applied=true`。
        #     盲验端到端实锤：产物 idx=0 TITLE='甲'、idx=1（副标题位）仍是 '要点 A2'。
        #     这是"写错对象并报成功"，与前面几轮消灭的那类同源。
        (r"(?P<page_no>第\s*\d+\s*页)%s(副标题|subtitle)%s%s"
         % (_PRE, _PRE, act + tail),
         "set_subtitle"),
        # 标题：`第 2 页标题改为 X`（`(?<!副)` 再兜一层，防止任何窗口把"副标题"漏进来）
        (r"(?P<page_no>第\s*\d+\s*页)%s(?<!副)(标题|title)%s%s"
         % (_PRE, _PRE, act + tail),
         "set_title"),
        # 讲稿/备注
        (r"(?P<page_no>第\s*\d+\s*页)%s%s%s%s" % (_PRE, _NOTES, _PRE, act + tail),
         "set_notes"),
        # 封面副标题写明受众与时长：没有可直接照抄的文本值，但可以从 case.json
        # 的 audience/minutes 确定性派生（不是猜内容，来源就是案例约束）。
        # 以前这条落入 unreadable，封面副标题为空、时长也没落到 deck.minutes。
        (r"(?:封面页?|首页)[^。；;:：]{0,12}(?:副标题|subtitle)"
         r"[^。；;:：]{0,12}(?:须|需|应|要)?(?:写明|注明|标注|体现|包含|补充|写出)"
         r"[^。；;:：]{0,12}(?:受众|听众|audience)"
         r"[^。；;:：]{0,10}(?:时长|时间|minutes|duration)",
         "set_subtitle_from_case"),
        # 副标题（主语在前）：`封面页副标题统一为 X`
        (r"%s%s(副标题|subtitle)%s%s" % (_SUBJ, _PRE, _PRE, act + tail),
         "set_subtitle"),
        # 副标题（动作词前置）：`统一封面页副标题为 X` / `统一首页副标题成 X`
        (r"%s\s*%s%s(副标题|subtitle)\s*(?P<act2>[为成])\s*[:：]?\s*(?P<value>.+)"
         % (_AL, _SUBJ, _PRE), "set_subtitle"),
        (r"(页数|总页数|幻灯片数)%s(?:控制|限制|不超(?:过|于)|等于)\s*(?P<value>\d+)"
         % _PRE, "set_slide_count"),
        (r"(中英文|中英)%s(字体|字体搭配|字号)%s[:：]?\s*(?P<value>.+)"
         % (_PRE, _PRE), "set_font_pair"),
        # 泛化的排版参数：识别到即可，具体由构建时的字号阶梯与体检执行
        (r"(字号|字体|行距|字距|段间距|对齐|边距|版心|留白).{0,14}", "set_typography"),
    ]
    return [(re.compile(p), a) for p, a in out]


ACTIONS = _build_actions()

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
PAGE_RE = re.compile(r"第\s*(\d+)\s*页")

# `ACTION_VERBS` 就是 `SET_VERBS` 本身 —— 保留这个名字只为兼容既有调用
ACTION_VERBS = SET_VERBS
# ★ 只在**值开头**剥的动词 —— 必须 ≥3 字。
#   短词（统一/一致/更新/设定）**也可能就是用户的值本身**（"统一副标题"），
#   它们与正常值无法区分，所以宁可不剥，也不要把用户的值切掉。
STRIP_VERBS = tuple(v for v in SET_VERBS if len(v) >= 3)
# 冒号（中文全角或英文）—— 有冒号就是最强的分隔证据，优先按它切
COLON_RE = re.compile(r"[:：]")
# ★ 形状兜底已**删除**（保留名字只为兼容旧调用）。曾经有过一条
#   `^\s*[^…]{1,3}(?:为|成)\s*`，剥值开头的"动作词残尾"——被盲验打穿：
#   `以学生为中心的教学改革`→`中心的教学改革`、`以科研为导向`→`导向`、
#   `成为一流学科的路径`→`一流学科的路径`。**"以…为…"正是学术副标题最常见的句式。**
#   教训：值里的 `为/成` 与动作词残余**无法靠形状区分** —— 汉字没有词边界。
TRAILING_VERB_RE = None


def _value_starts_with_verb(val: str) -> bool:
    """值本身是否以**长**动作词（≥3 字）开头 —— 那是"无法确定意图"的歧义。

    例：`封面页副标题改为 调整为更快的方法` → 值 `调整为更快的方法` 开头就是
    `调整为`，究竟是值的一部分还是动作词残余？**无法确定**，降级给人才对。

    ★ 只用 ≥3 字的词（`STRIP_VERBS`）。短词太常见（`更新日志`、`统一命名规范`），
      拿它们当歧义判据会把正常指令一律挡成 `needs_human`。
    """
    v = (val or "").strip()
    if len(v) < 3:
        return False
    for verb in STRIP_VERBS:
        if v.startswith(verb) and len(v) > len(verb):
            return True
    return False


def cut_value(raw_text, match):
    """取值：**直接用正则的 `value` 捕获组**，之后只抹掉残余的分隔符。

    被盲验打穿过四轮，每次都死在"事后猜值"上：
      · 在整条指令上 `rfind` 找最后一个动作词 —— 命中的是**值里**那个：
        `封面页副标题统一为 统一副标题` → 切出 `副标题`；
        `统一封面页副标题为 示例` → 切出 `封面页副标题为 示例`。两次都报 `applied=True`。
      · 用形状剥值开头的 `…为/…成` —— 把 `以学生为中心的教学改革` 剥成
        `中心的教学改革`、`以科研为导向` 剥成 `导向`。**而"以…为…"正是学术副标题
        最典型的句式**，触发它不需要任何反常输入。
      · 动作词后挂可选 `(?:为|成)?` —— 把 `改为 成为一流学科的路径` 的 `成` 吃掉。

    结论：**汉字没有词边界，形状不是证据；唯一可靠的切点是正则已定位的动作词。**
    所以本函数不再做任何"猜" —— 正则的 `value` 组是什么就是什么，
    顶多把紧跟在后面的 `:`/`：` 与空白抹掉。
    """
    gd = match.groupdict()
    v = str(gd.get("value") or "")
    # 动作词**不以 `为/成` 结尾**时（`一致`/`设定`/`统一`），指令里的 `…一致为 X`
    # 会把那个 `为` 留在值头上 —— 这时剥掉它。
    # 动作词已以 `为/成` 结尾（`改为`）时**绝不剥**：
    # `封面页副标题改为 成为一流学科的路径` 的值本就以 `成` 开头，剥了就把用户的内容吃掉。
    #
    # ★ **不要求空格**。中文常不写空格，"为"后还可能直接跟全角冒号：
    #   盲验实测 `首页副标题一致为统一命名规范` → 产物落盘 `为统一命名规范`、
    #   `首页副标题一致为：统一命名规范` → `为：统一命名规范`，**两条都报 applied=True**。
    #   所以判据是"值头上紧跟一个非空白的 `为`/`成`"。
    #   要空格才剥的话，`一致为 为科研服务的图` 这种值本身以"为"开头、作者用空格
    #   隔开的写法就**不该**剥 —— 而它现在正好也不剥（"为"后面是空白）。
    act = str(gd.get("act") or gd.get("act2") or "")
    if act and not act.endswith(("为", "成")):
        # 剥掉值头上的分隔残留 `为`/`成` + 它后面可能有的空白。
        #   `一致为 统一命名规范`  → 值 `为 统一命名规范`  → `统一命名规范`
        #   `一致为为科研服务的图`  → 值 `为为科研服务的图`  → `为科研服务的图`
        v = re.sub(r"^[为成]\s*", "", v)
    v = re.sub(r"^\s*[:：]\s*", "", v)
    return norm_text(v)


def norm_text(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def iter_items(obj):
    """把工单容错摊平成 [(id, text, extra)]。读不懂就返回空。"""
    out = []
    if obj is None:
        return out
    if isinstance(obj, str):
        for i, ln in enumerate([x for x in obj.split("\n") if x.strip()], 1):
            out.append(("W%02d" % i, norm_text(ln), {}))
        return out
    if isinstance(obj, dict):
        for key in ("items", "workorder", "work_order", "tasks", "instructions",
                    "checklist", "steps", "requirements", "工单", "指令"):
            v = obj.get(key)
            if isinstance(v, (list, dict, str)):
                got = iter_items(v)
                if got:
                    return got
        # dict-of-dicts：{id: {...}} 或 {id: "text"}
        for k, v in obj.items():
            if isinstance(v, str):
                out.append((str(k), norm_text(v), {}))
            elif isinstance(v, dict):
                text = None
                for tk in ("text", "requirement", "instruction", "desc", "description",
                           "action", "task", "要求", "内容"):
                    if isinstance(v.get(tk), str):
                        text = norm_text(v[tk])
                        break
                if text is None:
                    text = norm_text(json.dumps(v, ensure_ascii=False))
                out.append((str(k), text, v))
        return out
    if isinstance(obj, list):
        for i, v in enumerate(obj, 1):
            if isinstance(v, str):
                out.append(("W%02d" % i, norm_text(v), {}))
            elif isinstance(v, dict):
                wid = None
                for ik in ("id", "item_id", "no", "index", "编号"):
                    if v.get(ik) is not None:
                        wid = str(v[ik])
                        break
                text = None
                for tk in ("text", "requirement", "instruction", "desc", "description",
                           "action", "task", "要求", "内容"):
                    if isinstance(v.get(tk), str):
                        text = norm_text(v[tk])
                        break
                if text is None:
                    text = norm_text(json.dumps(v, ensure_ascii=False))
                out.append((wid or "W%02d" % i, text, v))
        return out
    return out


def classify(item_id, text, extra, ctx):
    """判定一条工单的终态。返回 dict。"""
    rec = {"id": item_id, "text": text[:400], "state": None, "reason": None,
           "action": None, "evidence": None,
           # 带冒号的指令**没有**取值歧义（`统一为：统一副标题` 一律正确），
           # 所以"值本身以动作词开头"的歧义判定必须排除它们。
           "colon": bool(COLON_RE.search(text))}

    if not text:
        rec["state"] = "unreadable"
        rec["reason"] = "条目为空或无法取出文本"
        return rec

    # 1) 先看是否触碰红线
    for pat, why in REFUSE_PATTERNS:
        if re.search(pat, text):
            rec["state"] = "refused_by_policy"
            rec["reason"] = why
            return rec

    # 2) 页号是否越界
    m = PAGE_RE.search(text)
    if m:
        no = int(m.group(1))
        if ctx.get("slide_count") and no > ctx["slide_count"]:
            rec["state"] = "not_applicable"
            rec["reason"] = "工单指向第 %d 页，但本案例只有 %d 页" % (no, ctx["slide_count"])
            return rec

    # 2b) 主语与动作词的**宾语不同类** → 自相矛盾，不猜
    #     `第 2 页标题，正文改为 丁` —— 主语是"第 2 页标题"，动作词后面却写着"正文"。
    #     改哪个？本 Skill 不替用户决定。
    #     ★ 判据**只认一小撮正文对象名**（正文/文本/内容/要点/body/正文区），
    #     不能拿"动作词前的最后一个名词"当判据 —— 那会误伤
    #     `封面页副标题的**字号**统一为 20` 这一整类（"字号"≠"副标题"但指令完全正常）。
    _BODY_OBJ = r"(正文|正文内容|正文文本|文本内容|内容|要点|body)"
    if (re.search(_SUBJ + r"|第\s*\d+\s*页", text)
            and re.search(_BODY_OBJ + r"\s*" + r"(?:改为|改成|设为|设成|统一为|更新为)", text)):
        subj_obj = None
        if re.search(r"标题", text):
            subj_obj = "标题"
        elif re.search(r"副标题", text):
            subj_obj = "副标题"
        if subj_obj:
            rec["state"] = "needs_human"
            rec["reason"] = ("主语说的是「%s」，动作词后面写的却是「正文/内容」——"
                             "这条指令自相矛盾，无法确定要改哪个对象。"
                             "请明确写成「<对象>…<动作词>：<值>」。"
                             "本脚本不替用户挑对象，也不据此写产物。" % subj_obj)
            rec["evidence"] = {"subject_object": subj_obj, "ambiguous_object": True}
            return rec

    # 3) 可自动执行
    for pat, act in ACTIONS:
        m = pat.search(text)
        if not m:
            continue
        gd = m.groupdict()
        rec["action"] = act
        if act == "set_subtitle_from_case":
            # 显式动作词（`改为 写明受众与时长`）不是“派生受众/时长”的要求；
            # 让正则继续走到普通 set_subtitle，按字面值写入。
            if re.search(_AL, text):
                rec["action"] = None
                continue
            if COLON_RE.search(text):
                tail = norm_text(COLON_RE.split(text, 1)[1])
                if tail:
                    rec["action"] = "set_subtitle"
                    rec["state"] = "executable"
                    rec["evidence"] = {"page": 1, "subtitle": tail}
                    return rec
            if re.search(r"(汇报人|报告人|演讲人|主讲人|日期|单位|机构|姓名|导师|作者)",
                         text):
                rec["state"] = "needs_human"
                rec["reason"] = ("工单除受众/时长外还要求汇报人、日期或单位等字段；"
                                 "本派生只覆盖受众+时长，未假装整条已落地")
                rec["evidence"] = {"page": 1, "derive": "audience_minutes",
                                   "source": "case.json", "unsupported": True}
                return rec
            rec["state"] = "executable"
            rec["evidence"] = {"page": 1, "derive": "audience_minutes",
                               "source": "case.json"}
            return rec
        # 取值统一走 cut_value：**直接用正则的 value 捕获组**，不做任何事后猜。
        val = cut_value(text, m)
        if act == "set_footer":
            rec["state"] = "executable"
            rec["evidence"] = {"footer": val}
            return rec
        if act == "set_subtitle":
            # `第 2 页副标题改为 X` 要改的是**第 2 页**；`封面页副标题…` 仍是封面（第 1 页）。
            #   以前一律写 page=1 —— 那会把第 2 页的副标题写到封面上去。
            _pno = int(re.sub(r"\D", "", gd.get("page_no") or "0") or 0) or 1
            rec["state"] = "executable"
            rec["evidence"] = {"page": _pno, "subtitle": val}
            return rec
        if act in ("set_title", "set_notes"):
            no = int(re.sub(r"\D", "", gd.get("page_no") or "0") or 0)
            if no and val:
                rec["state"] = "executable"
                rec["evidence"] = {"page": no, "value": val[:200]}
                return rec
        if act == "set_slide_count":
            rec["state"] = "planned"
            rec["reason"] = "页数由 slot_plan 决定，构建时生效"
            rec["evidence"] = {"value": gd.get("value")}
            return rec
        if act == "set_font_pair":
            rec["state"] = "planned"
            rec["reason"] = "字体搭配由模板主题决定；将在构建与体检步骤核对"
            return rec
        if act == "set_typography":
            # ★ 这条以前是**空动作**：`evidence=null`、reason 宣称"由 slot_plan 的
            #   字号阶梯与 check_deck 体检执行" —— 而全仓没有任何消费者读它，
            #   于是排版指令零执行、零留痕，报告却写 `planned` 像是有人管。
            #   盲验实测：工单说"副标题字号统一为 20"，产物里**没有任何 20pt 的 run**。
            #   现在如实登记：把值落进 `evidence`，并把 reason 改成真话 ——
            #   它**没有**被自动执行，得由人（或下游）确认与落地。
            rec["state"] = "needs_human"
            rec["reason"] = ("排版参数要求**未自动执行**：本 Skill 不含"
                             "改字号/行距/边距的执行器（`slot_plan` 只按案例给定的"
                             "参数出图，不会读这条要求）。值已登记在 `evidence`，"
                             "请人工核对产物是否满足；未满足就不算落地。")
            rec["evidence"] = {"value": cut_value(text, m),
                              "not_auto_applied": True}
            return rec

    # 3b) 只改**正文字号/行距**这类（没有"第 N 页"、也不含内容对象）——
    #     同样落 `needs_human` 并登记值，理由同上：没有执行器。
    m_body = re.search(
        r"(正文|全文|整册|body)[^。；;:：]{0,8}"
        r"(字号|字体|行距|字距|段间距|对齐|边距|版心|留白)"
        r"[^。；;:：]{0,6}(?:为|成)?\s*[:：]?\s*(?P<value>.+)", text)
    if m_body:
        rec["action"] = "set_typography"
        rec["state"] = "needs_human"
        rec["reason"] = ("排版参数要求**未自动执行**：本 Skill 不含改字号/行距/边距的"
                         "执行器。值已登记在 `evidence`，请人工核对产物是否满足；"
                         "未满足就不算落地。")
        rec["evidence"] = {"value": cut_value(text, m_body), "not_auto_applied": True}
        return rec

    # 4) 认得出"要干什么"但没有可判定依据
    #    ★ 也要收**内容改写类**的动作词：`第 2 页正文改为 甲` 这种
    #      —— 意图读得懂（改第 2 页正文），但本 Skill 没有"改正文文本"的执行器。
    #      归 `needs_human` 比 `unreadable` 诚实：不是看不懂，是没有工具。
    #      （`unreadable` 留给真的读不明白的条目。）
    if re.search(r"(统一|一致|对齐|规范|检查|核对|确认|确保)", text) or \
            re.search(r"(改为|改成|设为|设成|更新为|调整为|修订为|修正为|更正为|重写为)", text):
        rec["state"] = "needs_human"
        rec["reason"] = ("语义清楚但没有可判定依据，或本 Skill 没有对应的执行器"
                         "（没说明基准值/判据，或改写对象不在可自动执行的对象集里）；"
                         "本脚本不替它决定，交由后续体检与人工确认")
        return rec

    rec["state"] = "unreadable"
    rec["reason"] = "无法归类：既不在红线清单里，也匹配不到可执行动作，且没有可识别动作词"
    return rec


def main() -> int:
    ap = argparse.ArgumentParser(allow_abbrev=False, )
    ap.add_argument("--case", default=None, help="case.json（用于找工单与页数）")
    ap.add_argument("--workorder", default=None, help="直接指定工单文件")
    ap.add_argument("--deck", default=None, help="已有产物 pptx（可核对页数）")
    ap.add_argument("--slide-count", type=int, default=None)
    ap.add_argument("--out", default="workorder_report.json")
    args = ap.parse_args()

    case = {}
    case_path = args.case
    searched = []
    if case_path and os.path.exists(case_path):
        try:
            with open(case_path, "rb") as f:
                case = json.loads(f.read().decode("utf-8-sig", errors="replace")) or {}
        except Exception as e:
            case = {"_case_read_error": "%s: %s" % (type(e).__name__, e)}

    # 找工单：显式路径 > case 内的键 > 目录探测
    wo_obj, wo_src = None, None
    if args.workorder:
        searched.append(args.workorder)
        if os.path.exists(args.workorder):
            try:
                with open(args.workorder, "rb") as f:
                    wo_obj = json.loads(f.read().decode("utf-8-sig", errors="replace"))
                wo_src = os.path.basename(args.workorder)
            except Exception as e:
                wo_obj, wo_src = {"_read_error": str(e)}, os.path.basename(args.workorder)
    if wo_obj is None and isinstance(case, dict):
        for k in ("slide_workorder", "workorder", "work_order", "slide-workorder",
                  "slide_order", "工单"):
            if case.get(k) is not None:
                wo_obj, wo_src = case[k], "case.json:%s" % k
                break
    if wo_obj is None and case_path:
        base = os.path.dirname(os.path.abspath(case_path))
        for d in ("artifacts", ".", "input", "materials"):
            for name in ("slide-workorder.json", "slide_workorder.json", "workorder.json"):
                p = os.path.join(base, d, name)
                searched.append(p)
                if os.path.exists(p):
                    try:
                        with open(p, "rb") as f:
                            wo_obj = json.loads(f.read().decode("utf-8-sig", errors="replace"))
                        wo_src = os.path.relpath(p, base)
                    except Exception as e:
                        wo_obj, wo_src = {"_read_error": str(e)}, os.path.relpath(p, base)
                    break
            if wo_obj is not None:
                break

    slide_count = args.slide_count
    if slide_count is None and args.deck and os.path.exists(args.deck):
        try:
            from pptx import Presentation
            slide_count = len(Presentation(args.deck).slides._sldIdLst)
        except Exception:
            slide_count = None
    if slide_count is None and isinstance(case, dict):
        for k in ("slide_count", "max_slides", "slides", "page_count", "页数"):
            v = case.get(k)
            if isinstance(v, int):
                slide_count = v
                break

    if wo_obj is None:
        res = {"schema": "slide-workorder-report/v1", "status": "absent",
               "workorder_source": None, "searched": searched,
               "items": [], "summary": {},
               "note": ("没有找到幻灯片工单。已记录搜索过的位置；"
                        "本步骤不执行任何动作，也不声称执行过。")}
        os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
        print(json.dumps({"status": "absent", "out": args.out, "searched": len(searched)},
                         ensure_ascii=False))
        return 0

    raw = iter_items(wo_obj)
    ctx = {"slide_count": slide_count}
    items = [classify(i, t, e, ctx) for i, t, e in raw]
    # ★ 有歧义的取值：当"值本身以动作词开头"时（`统一为 统一副标题`、
    #   `改为 为科研服务的图`），任何切法都要么切掉用户内容、要么留脏尾巴 ——
    #   两种都不该悄悄做。这类条目**降级到 `needs_human`** 并写清为什么，
    #   由人来确认要写进去的到底是哪个字符串（带个冒号就能消歧）。
    #   宁可停在"需要人看一眼"，也不要把一个错的字符串写进产物再报 applied=True。
    ambiguous = []
    for it in items:
        if it.get("state") != "executable" or it.get("colon"):
            # 带冒号的没有歧义，不降级
            continue
        ev = it.get("evidence") or {}
        val = ev.get("value") or ev.get("subtitle") or ev.get("footer") or ""
        if _value_starts_with_verb(val):
            ambiguous.append(it)
    for it in ambiguous:
        it["state"] = "needs_human"
        it["evidence_kept"] = it.get("evidence")
        it["reason"] = ("要写入的值本身以动作词开头（%r），无法确定用户的意图是"
                        "「整个字符串」还是「去掉动作词的部分」——"
                        "请把值写在**动作词后面**并用冒号隔开（例如"
                        "「封面页副标题统一为：<值>」），或在报告里确认。"
                        "本步骤不替用户猜，也不据此写产物。"
                        % ((it.get("evidence") or {}).get("value")
                           or (it.get("evidence") or {}).get("subtitle")
                           or (it.get("evidence") or {}).get("footer")))

    counts = {}
    for it in items:
        counts[it["state"]] = counts.get(it["state"], 0) + 1

    refused = [i for i in items if i["state"] == "refused_by_policy"]
    # ★ 「工单在这一步就全部落地」的充分条件：**每条都已真正执行**（state=done）
    #   或在本案不适用。`executable` 只是"这条**可以**被执行"——本脚本不写文件，
    #   执行由 build_deck.py 的 --workorder-report 完成并把状态改成 `done`。
    #   所以 `executable` 必须计入未落地，否则一条都没跑的工单报告会显示 ok，
    #   等于替模型宣称"工单已完整落地"（题面明令不许 fabricate missing state）。
    unresolved = [i for i in items
                  if i["state"] != "done" and i["state"] != "not_applicable"]
    status = "ok"
    if unresolved:
        status = "partial"
    if not items:
        status = "unreadable_workorder"

    # 让摘要里各种终态都显式出现（0 也写），并给出"未落地合计" ——
    # 读报告的人一眼能看出"这条工单还剩几条没落地"。
    for _k in ("executable", "done", "planned", "needs_human",
               "refused_by_policy", "unreadable", "not_applicable", "failed"):
        counts.setdefault(_k, 0)
    counts["_unresolved_total"] = sum(
        counts[_k] for _k in ("executable", "planned", "needs_human",
                              "refused_by_policy", "unreadable", "failed"))

    res = {
        "schema": "slide-workorder-report/v1",
        "status": status,
        "workorder_source": wo_src,
        "searched": searched,
        "slide_count_known": slide_count,
        "items": items,
        "summary": counts,
        "unresolved_count": len(unresolved),
        "refused": [{"id": i["id"], "text": i["text"], "reason": i["reason"]} for i in refused],
        "note": ("每条都有终态。`done` = 构建阶段已真正执行并带 before/after；"
                 "`executable` = 可以执行但**尚未执行**，计入未落地；"
                 "`needs_human` 与 `unreadable` 不许当作已完成；"
                 "`refused_by_policy` 是本 Skill 主动拒绝执行并说明原因。"
                 "把本报告交给 build_deck.py --workorder-report 以真正执行。"),
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)

    print(json.dumps({"status": status, "out": args.out, "items": len(items),
                      "summary": counts, "source": wo_src}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
