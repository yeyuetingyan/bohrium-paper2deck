#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for the paper2deck pipeline.

Everything here is side-effect free except the explicit file writers.
No container-absolute path is hard-coded: paths arrive as arguments or are
discovered from the case files at runtime.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys

try:  # a GBK console would mangle CJK in the JSON summary lines
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover - older interpreters
    pass

# ---------------------------------------------------------------- io helpers


def read_text(path):
    """Read a text file tolerantly; return (text, encoding_or_None, error_or_None)."""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read(), enc, None
        except UnicodeDecodeError:
            continue
        except OSError as e:
            return "", None, f"read_error: {e}"
    return "", None, "decode_error: no working encoding"


def read_json(path):
    """Read JSON; return (obj_or_None, error_or_None).  Tolerates a UTF-8 BOM."""
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f), None
    except FileNotFoundError:
        return None, "not_found"
    except json.JSONDecodeError as e:
        return None, f"json_error: {e}"
    except OSError as e:
        return None, f"read_error: {e}"


def write_json(path, obj):
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    return path


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_facts(path):
    """Small provenance record for a file; never raises on a missing file."""
    if not path or not os.path.exists(path):
        return {"path": path, "exists": False}
    return {
        "path": os.path.basename(path),
        "exists": True,
        "bytes": os.path.getsize(path),
        "sha256": sha256_file(path),
    }


# ---------------------------------------------------------------- discovery

#: Container paths the platform may hand over without naming them in case.json.
DEFAULT_TEMPLATE_PATHS = (
    "/input/target-template.pptx",
    "/input/template.pptx",
    "/input/target_template.pptx",
)
DEFAULT_STARTING_PATHS = (
    "/input/starting-deck.pptx",
    "/input/starting_deck.pptx",
    "/input/starting.pptx",
    "/input/base-deck.pptx",
)
_LOCAL_TEMPLATE_NAMES = ("target-template.pptx", "template.pptx")
_LOCAL_STARTING_NAMES = ("starting-deck.pptx", "starting_deck.pptx", "starting.pptx")
DEFAULT_WORKORDER_PATHS = (
    "/input/artifacts/slide-workorder.json",
    "/input/slide-workorder.json",
    "/input/workorder.json",
)
_WORKORDER_LOCAL_NAMES = ("slide-workorder.json", "slide_workorder.json", "workorder.json")
_WORKORDER_CASE_KEYS = ("slide_workorder", "workorder", "work_order",
                        "slide-workorder", "工单")


def _as_str(v):
    if isinstance(v, str) and v.strip():
        return v.strip()
    if isinstance(v, dict):
        for k in ("path", "file", "filename", "name"):
            if isinstance(v.get(k), str) and v[k].strip():
                return v[k].strip()
    return None


def resolve_first(candidates, base_dirs=()):
    """Return (absolute_path, source) for the first existing candidate.

    `candidates` is [(raw_path, source_label), ...].  A relative path is tried
    as given (cwd) and then against each base dir (case.json dir, plan dir, ...).
    Missing candidates are skipped; (None, None) means nothing was found.
    """
    for raw, src in candidates:
        p = os.path.expanduser(raw)
        if not p:
            continue
        if os.path.isabs(p):
            tries = [p]
        elif src == "arg":
            tries = [p] + [os.path.join(b, p) for b in base_dirs if b]
        else:
            # a path named inside case.json / plan.json belongs next to that file
            tries = [os.path.join(b, p) for b in base_dirs if b] + [p]
        for t in tries:
            if os.path.isfile(t):
                return os.path.abspath(t), src
    return None, None


def _base_dirs(case_path=None, plan_path=None):
    out = []
    for p in (case_path, plan_path):
        if p:
            d = os.path.dirname(os.path.abspath(p))
            if d and d not in out:
                out.append(d)
    return out


def discover_template(explicit=None, plan=None, case=None, case_path=None,
                      plan_path=None, default_paths=DEFAULT_TEMPLATE_PATHS):
    """Find the template pptx without requiring --template.

    Order: explicit --template → plan.deck.template → case.json
    template/template_path/template_file → /input/target-template.pptx.
    Returns (path_or_None, source_label_or_None).  An explicit path is returned
    even when it does not exist (source='arg'), so the builder can report
    `template_missing` honestly instead of silently using another file.
    """
    base = _base_dirs(case_path, plan_path)
    if explicit:
        got, src = resolve_first([(explicit, "arg")], base)
        return (got, src) if got else (explicit, "arg")

    cands = []
    deck = (plan or {}).get("deck") if isinstance(plan, dict) else None
    if isinstance(deck, dict):
        for k in ("template", "template_path", "template_file"):
            v = _as_str(deck.get(k))
            if v:
                cands.append((v, "plan.deck." + k))
    if isinstance(case, dict):
        for k in ("template", "template_path", "template_file",
                  "template_pptx", "target_template"):
            v = _as_str(case.get(k))
            if v:
                cands.append((v, "case." + k))
    for name in _LOCAL_TEMPLATE_NAMES:
        cands.append((name, "case_dir:" + name))
    for d in default_paths:
        cands.append((d, "default:" + d))
    return resolve_first(cands, base)


def discover_starting_deck(explicit=None, plan=None, case=None, case_path=None,
                           plan_path=None, default_paths=DEFAULT_STARTING_PATHS):
    """Optional starting deck: explicit → plan.deck.* → case.* → /input/*.

    Returns (path_or_None, source_label_or_None).  An explicit missing path is
    returned with source='arg' so the caller can record `starting_deck_missing`.
    """
    base = _base_dirs(case_path, plan_path)
    if explicit:
        got, src = resolve_first([(explicit, "arg")], base)
        return (got, src) if got else (explicit, "arg")

    cands = []
    deck = (plan or {}).get("deck") if isinstance(plan, dict) else None
    if isinstance(deck, dict):
        for k in ("starting_deck", "starting_deck_path", "starting_pptx", "base_deck"):
            v = _as_str(deck.get(k))
            if v:
                cands.append((v, "plan.deck." + k))
    if isinstance(case, dict):
        for k in ("starting_deck", "starting_deck_path", "starting-deck",
                  "starting_pptx", "base_deck"):
            v = _as_str(case.get(k))
            if v:
                cands.append((v, "case." + k))
    for name in _LOCAL_STARTING_NAMES:
        cands.append((name, "case_dir:" + name))
    for d in default_paths:
        cands.append((d, "default:" + d))
    return resolve_first(cands, base)


def inline_workorder(case):
    """Return (obj, key) when case.json embeds the workorder instead of a path."""
    if not isinstance(case, dict):
        return None, None
    for k in _WORKORDER_CASE_KEYS:
        v = case.get(k)
        if isinstance(v, (dict, list)):
            return v, k
    return None, None


def discover_workorder(explicit=None, case=None, case_path=None,
                       default_paths=DEFAULT_WORKORDER_PATHS):
    """Find a slide workorder file: explicit → case path → case_dir → /input/*."""
    base = _base_dirs(case_path, None)
    if explicit:
        got, src = resolve_first([(explicit, "arg")], base)
        return (got, src) if got else (explicit, "arg")
    if isinstance(case, dict):
        for k in _WORKORDER_CASE_KEYS:
            v = case.get(k)
            if isinstance(v, str) and v.strip():
                got, src = resolve_first([(v.strip(), "case." + k)], base)
                if got:
                    return got, src
    cands = []
    for d in ("artifacts", "."):
        for name in _WORKORDER_LOCAL_NAMES:
            cands.append((os.path.join(d, name),
                          "case_dir:" + os.path.join(d, name)))
    for d in default_paths:
        cands.append((d, "default:" + d))
    return resolve_first(cands, base)


# ---------------------------------------------------------------- text helpers

_WS = re.compile(r"\s+")


def norm(s):
    """Whitespace-normalised form used for every grounding comparison.

    Full-width and half-width punctuation are NOT merged here on purpose:
    merging them would make a wrong citation look grounded. Only whitespace
    and the various dash/quote codepoints that PDF extraction mangles are
    normalised, because those provably split one word into two.
    """
    if s is None:
        return ""
    s = str(s)
    for a, b in (
        ("\u2010", "-"), ("\u2011", "-"), ("\u2012", "-"), ("\u2013", "-"),
        ("\u2014", "-"), ("\u2212", "-"), ("\u00a0", " "), ("\u3000", " "),
        ("\u2018", "'"), ("\u2019", "'"), ("\u201c", '"'), ("\u201d", '"'),
    ):
        s = s.replace(a, b)
    return _WS.sub(" ", s).strip()


def cjk_len(s):
    """Information-weighted length: CJK chars count 1, ASCII letters 0.5."""
    if not s:
        return 0.0
    cjk = alnum = other = 0
    for ch in s:
        o = ord(ch)
        if 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF or 0x3000 <= o <= 0x303F \
                or 0xFF00 <= o <= 0xFFEF:
            cjk += 1
        elif ch.isalnum() or ch in "%.-+/":
            alnum += 1
        elif not ch.isspace():
            other += 1
    return cjk + 0.5 * alnum + 0.5 * other


_ALLWS = re.compile(r"\s+")


def compact(s):
    """Whitespace-free form for CJK grounding.

    A PDF wraps a Chinese sentence across lines; once the line breaks are read as
    spaces, a quote that was copied from the paper no longer matches it verbatim.
    Comparing a whitespace-free form restores the match without loosening anything
    else: characters still have to be identical and in order.
    """
    return _ALLWS.sub("", norm(s))


def bigrams(s):
    s = norm(s)
    s = re.sub(r"[^\w\u4e00-\u9fff%.\-]", "", s)
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def overlap_ratio(a, b):
    """Jaccard-ish overlap of a into b: |A∩B| / |A|.  0.0 when a is empty."""
    ga, gb = bigrams(a), bigrams(b)
    if not ga:
        return 0.0
    return len(ga & gb) / float(len(ga))


# ---------------------------------------------------------------- numbering

_NUM = re.compile(
    r"(?<![\w.])"
    r"([-+]?\d+(?:\.\d+)?)"          # value
    r"([\s]*)"                        # optional space
    r"(\u00d7?10(?:[-^]{1,2}\d+)?\s?)?"  # optional scientific multiplier
    r"([%]|[a-zA-Z\u03bc\u00b5/\u00b2\u00b3]+(?:-1)?)"  # unit-ish suffix
)

#: 中文单位词表。中文论文里「耗时 42 分钟」「提升 12 个百分点」「退火 30 分钟」
#: 是常态，而 `_NUM` 的单位分支只认 ASCII 字母 —— 不补这一条，
#: 数字溯源闸门对这些句子里的数字**视而不见**。
CJK_UNITS = (
    "个百分点", "毫安每平方厘米", "毫克每毫升", "毫克", "毫升", "毫伏", "毫秒",
    "纳米", "微米", "纳秒", "电子伏特", "伏特", "摄氏度", "开尔文",
    "分钟", "小时", "天", "秒", "倍", "次", "个", "项", "组", "份", "页", "篇",
    "摄氏度", "转每分", "摩尔每升",
)

#: 「数字（可带空格）紧跟一个中文单位词」。单位词按长度优先，先长后短。
_CJK_UNIT_ALT = "|".join(re.escape(u) for u in sorted(CJK_UNITS, key=len, reverse=True))
_NUM_CJK = re.compile(
    r"(?<![\w.])"
    r"([-+]?\d+(?:\.\d+)?)"          # value
    r"[\s]*"
    r"(" + _CJK_UNIT_ALT + r")"       # CJK unit, immediately after
)


def numbers_with_units(text):
    """Every (value, unit) pair in a string.  Units are kept verbatim."""
    out = []
    for m in _NUM.finditer(text or ""):
        val, unit = m.group(1), (m.group(4) or "").strip()
        out.append({"value": val, "unit": unit})
        out[-1]["how"] = "ascii"
    # 中文单位：`_NUM` 的单位分支只吃 ASCII，于是「耗时 42 分钟」「提升 12 个百分点」
    # 这类中文论文最常见的写法**连数字都扫不到** —— 溯源闸门对它们是沉默的。
    # 单独扫一遍紧跟汉字单位的情况，并如实标 how=cjk_unit。
    for m in _NUM_CJK.finditer(text or ""):
        out.append({"value": m.group(1), "unit": m.group(2).strip(), "how": "cjk_unit"})
    return out


def bare_numbers(text):
    """Just the numeric literals, used by the provenance gate."""
    out = [m.group(1) for m in _NUM.finditer(text or "")]
    # 中文单位的数字同样要算进"裸数字"：示意图守卫用 bare_numbers 判
    # "这条要点带不带数字"，漏掉它们会把带数字的主张当成无数值的主张放行。
    out += [m.group(1) for m in _NUM_CJK.finditer(text or "")]
    return out


# ---------------------------------------------------- locator identity + images
#
# 这一段原本在 build_deck.py 里，但 check_deck.py 必须用**同一份**判定去做
# "卡片写的出处 ↔ 实际嵌进去的图"对账 —— 两边各写一份，就会再次出现
# "检查用的口径和构建用的口径不一致，于是错得一致、全绿通过"。

FIG_NUM_RE = re.compile(r"^\s*(?:图|圖|Figure|Fig\.?)\s*([0-9]{1,2})", re.I)
TAB_NUM_RE = re.compile(r"^\s*(?:表|Table|Tab\.?)\s*([0-9]{1,2})", re.I)
EQ_NUM_RE = re.compile(r"^\s*(?:式|公式|Eq(?:uation)?\.?)\s*\(?\s*([0-9]{1,2})", re.I)


def locator_family(lab, kind=None):
    """这个定位标记到底是谁的编号：figure / table / equation / section。

    以前靠 `re.sub(r"\\D", "", lab)` 硬剥数字，于是 `S2`（章节）剥出 `2`
    去贴 `fig2.png`、`表1` 剥出 `1` 去贴 `fig1.png` —— 证据卡片张冠李戴。
    判定必须**按前缀**，不能按"串里有没有数字"。
    """
    if kind in ("table", "equation"):
        return kind
    if kind == "section":
        return "section"
    s = str(lab or "")
    if TAB_NUM_RE.match(s):
        return "table"
    if EQ_NUM_RE.match(s):
        return "equation"
    if FIG_NUM_RE.match(s):
        return "figure"
    if re.match(r"^S\d+$", s) or s.startswith("§"):
        return "section"
    return kind or "unknown"


def locator_page(model, label, quote=None):
    """Return the real 1-based paper page for a locator, or None when unknown.

    Resolution order: figure/table/equation/section records first, then the
    sentence that carries the quote.  Nothing is guessed: an absent page stays
    None so notes can say "页码未标注" instead of inventing a number.
    """
    label = norm(label)
    if not model or not label:
        return None
    for coll in ("figures", "tables", "equations"):
        for it in model.get(coll) or []:
            if isinstance(it, dict) and norm(it.get("label")) == label:
                p = it.get("page")
                if p not in (None, ""):
                    return p
    for sec in model.get("sections") or []:
        if isinstance(sec, dict) and norm(sec.get("id")) == label:
            p = sec.get("page")
            if p not in (None, ""):
                return p
    if quote:
        qc = compact(quote)
        for s in model.get("sentences") or []:
            if not isinstance(s, dict) or s.get("page") in (None, ""):
                continue
            tc = compact(s.get("text"))
            if qc and tc and (qc in tc or tc in qc):
                return s.get("page")
    return None


ROLE_LABELS = {
    "title": "开场", "background": "背景", "problem": "问题", "method": "方法",
    "evidence": "证据", "result": "结果", "conclusion": "结论",
    "limitation": "限制", "outlook": "展望",
}
ROLE_HINTS = {
    "background": "先交代背景与缺口，不把背景铺陈当成论文结论",
    "problem": "点出待解决的问题及原文证据，不把背景陈述当结论",
    "method": "按原文顺序交代步骤与条件，不补充未报告的参数",
    "evidence": "先读图表的坐标、单位与样本量，再说明它支持什么、不支持什么",
    "result": "把结果限定在本页证据覆盖的范围内，不外推到未测条件",
    "conclusion": "只在已展示证据范围内收束结论，不补充论文未报告的实验或数值",
    "limitation": "把限制讲成适用边界，不替作者辩护，也不弱化原文表述",
    "outlook": "把展望与已证结论分开，不把未来工作说成已经完成",
}


def notes_anchor_text(anchors):
    """Format up to two (label, page) anchors with their real page numbers."""
    parts, seen = [], set()
    for item in anchors or []:
        if isinstance(item, dict):
            label, page = item.get("label"), item.get("page")
        else:
            label, page = (item + (None,))[:2] if isinstance(item, tuple) else (item, None)
        label = norm(label)
        if not label or label in seen:
            continue
        seen.add(label)
        parts.append(f"{label}（p.{page}）" if page not in (None, "")
                     else f"{label}（页码未标注）")
        if len(parts) >= 2:
            break
    return "、".join(parts)


def fallback_notes(role, anchors, title=False):
    """Information-bearing speaker notes anchored to real locators + pages.

    Used by plan_assist for deterministic plans and by build_deck whenever a
    plan slide arrives without notes.  It deliberately does not quote the slide
    text, so the measured notes/slide overlap stays well below the 0.45 gate.
    """
    is_title = title or role == "title"
    anchor = notes_anchor_text(anchors)
    if not anchor:
        anchor = "论文正文（页码未标注）" if is_title else "页面证据卡所列定位（页码未标注）"
    if is_title:
        return ("过渡：开场先交代论文要解决的问题与主线，再按页展开；"
                "强调：全程只使用原文可核实的证据，不补充论文未报告的实验或数值；"
                "补充证据：%s，后续逐页核对。" % anchor)
    role_label = ROLE_LABELS.get(role, "内容")
    hint = ROLE_HINTS.get(role, "先讲清本页主张的原文依据，再区分事实与推断")
    return ("过渡：这一页承接上一拍，进入论文的%s；强调：%s；"
            "补充证据：%s，若被追问，翻回对应页核对条件与样本量。"
            % (role_label, hint, anchor))


IMAGE_EXT = (".png", ".jpg", ".jpeg")


def find_source_image(figure_dir, kind, lab, model=None):
    """给一个定位标记找它**自己的**图，找不到就说找不到。

    返回 (path_or_None, how)。how 是可核对的短标签：
      exact_label   文件名就是标签（`图1.png`）
      canonical_num 常规图号（`fig1.png`）
      caption_slug  图注前 12 字（保底）
      section_none  章节/公式定位**不配图**（以前这里会贴错一张别人的图）
      not_found     真没有
      none          没给图目录
    """
    fam = locator_family(lab, kind)
    if not figure_dir:
        return None, "none"
    if fam not in ("figure", "table"):
        return None, "section_none"
    cands = []
    m = (FIG_NUM_RE if fam == "figure" else TAB_NUM_RE).match(str(lab) or "")
    if m:
        n = m.group(1)
        if fam == "figure":
            cands += [("fig%s%s" % (n, e), "canonical_num") for e in IMAGE_EXT]
        else:
            cands += [("tab%s%s" % (n, e), "canonical_num") for e in IMAGE_EXT]
            cands += [("table%s%s" % (n, e), "canonical_num") for e in IMAGE_EXT]
            cands += [("表%s%s" % (n, e), "exact_label") for e in IMAGE_EXT]
    # 标签本身最精确，永远先试
    cands = ([("%s%s" % (lab, e), "exact_label") for e in IMAGE_EXT] + cands)
    for name, how in cands:
        fp = os.path.join(figure_dir, name)
        if os.path.exists(fp):
            return fp, how
    if model:
        cap = ""
        for coll in ("figures", "tables"):
            for it in model.get(coll) or []:
                if it.get("label") == lab:
                    cap = it.get("caption") or ""
        slug = re.sub(r"[^\w\u4e00-\u9fff]+", "", cap)[:12]
        if slug:
            for ext in IMAGE_EXT:
                fp = os.path.join(figure_dir, slug + ext)
                if os.path.exists(fp):
                    return fp, "caption_slug"
    return None, "not_found"


# ---------------------------------------------------------------- fonts

FONT_CANDIDATES_CJK = (
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simsun.ttc",
    r"C:\Windows\Fonts\NotoSansSC-VF.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansSC-Regular.otf",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/System/Library/Fonts/PingFang.ttc",
)
FONT_CANDIDATES_LATIN = (
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\calibri.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
)


def find_font(prefer_cjk=False, override=None):
    """Return (path, source).  source is 'arg' | 'system' | 'missing'."""
    if override:
        if os.path.exists(override):
            return override, "arg"
        return None, "missing"
    if prefer_cjk:
        for p in FONT_CANDIDATES_CJK:
            if os.path.exists(p):
                return p, "system"
        for p in FONT_CANDIDATES_LATIN:
            if os.path.exists(p):
                return p, "system"
    else:
        for p in FONT_CANDIDATES_LATIN:
            if os.path.exists(p):
                return p, "system"
        for p in FONT_CANDIDATES_CJK:
            if os.path.exists(p):
                return p, "system"
    return None, "missing"


def font_report():
    """Which script faces are actually installable on this machine."""
    cjk, _ = find_font(prefer_cjk=True)
    latin, _ = find_font(prefer_cjk=False)
    return {
        "cjk": cjk,
        "latin": latin,
        "cjk_available": bool(cjk),
        "latin_available": bool(latin),
        "checked_paths": list(FONT_CANDIDATES_CJK) + list(FONT_CANDIDATES_LATIN),
    }


# ---------------------------------------------------------------- status

def verdict(checks):
    """hard_fail > soft_fail > ok.  A check is hard unless severity says soft."""
    hard = [c for c in checks
            if c.get("status") == "fail" and c.get("severity", "hard") == "hard"]
    soft = [c for c in checks
            if c.get("status") == "fail" and c.get("severity") == "soft"]
    if hard:
        return "fail", [c.get("check") for c in hard], [c.get("check") for c in soft]
    if soft:
        return "warn", [], [c.get("check") for c in soft]
    return "pass", [], []


def apply_workorder(plan, rep):
    """Apply deterministic executable workorder items to `plan` in memory.

    Supported actions: set_title / set_notes / set_subtitle / set_footer, and
    set_slide_count when the requested count already matches the plan.  Every
    executed item becomes `done` with before/after; an executable item that
    cannot be applied is downgraded to `needs_human` with the reason recorded.
    Returns (applied, unresolved).
    """
    if not isinstance(plan, dict) or not isinstance(rep, dict):
        return [], []
    slides = plan.get("slides") or []
    by_n = {s.get("n"): s for s in slides if isinstance(s, dict)}
    applied, unresolved = [], []
    for it in rep.get("items") or []:
        st = it.get("state")
        if st != "executable":
            if st not in ("done", "not_applicable"):
                unresolved.append(it)
            continue
        act = it.get("action")
        ev = it.get("evidence") or {}
        done = False
        before = after = None
        if act == "set_footer" and ev.get("footer") is not None:
            deck = plan.setdefault("deck", {})
            before = deck.get("footer")
            deck["footer"] = str(ev.get("footer"))
            after = deck["footer"]
            done = True
        elif act == "set_subtitle" and ev.get("subtitle") is not None:
            sl = by_n.get(int(ev.get("page") or 1))
            if sl is not None:
                before = sl.get("subtitle")
                sl["subtitle"] = str(ev.get("subtitle"))
                after = sl["subtitle"]
                done = True
        elif act in ("set_title", "set_notes") and ev.get("page") and ev.get("value") is not None:
            sl = by_n.get(int(ev["page"]))
            key = "claim" if act == "set_title" else "notes"
            if sl is not None:
                before = sl.get(key)
                sl[key] = str(ev.get("value"))
                after = sl[key]
                done = True
        elif act == "set_slide_count" and ev.get("value") is not None:
            try:
                want = int(ev["value"])
            except Exception:
                want = None
            if want is not None and want == len(slides):
                before = after = len(slides)
                done = True
        if done:
            it["state"] = "done"
            it["before"] = str(before)[:200] if before is not None else None
            it["after"] = str(after)[:200] if after is not None else None
            it["applied_by"] = "workorder_apply"
            applied.append({"id": it.get("id"), "action": act,
                            "before": it.get("before"), "after": it.get("after")})
        else:
            it["state"] = "needs_human"
            it["reason"] = ((it.get("reason") or "") +
                            " [apply: action could not be applied to the plan "
                            "(page/key missing or unsupported)]").strip()
            unresolved.append(it)
    counts = {}
    for it in rep.get("items") or []:
        counts[it.get("state")] = counts.get(it.get("state"), 0) + 1
    for k in ("executable", "done", "planned", "needs_human", "refused_by_policy",
              "unreadable", "not_applicable", "failed"):
        counts.setdefault(k, 0)
    unresolved_n = sum(counts[k] for k in ("executable", "planned", "needs_human",
                                           "refused_by_policy", "unreadable", "failed"))
    counts["_unresolved_total"] = unresolved_n
    rep["summary"] = counts
    rep["unresolved_count"] = unresolved_n
    rep["status"] = "ok" if unresolved_n == 0 else "partial"
    rep["applied_by_build"] = applied
    return applied, unresolved


def emit(obj, json_path=None):
    print(json.dumps(obj, ensure_ascii=False, indent=1))
    if json_path:
        write_json(json_path, obj)
    return obj


def die(msg, rc=2):
    print(json.dumps({"status": "failed", "reason": msg}, ensure_ascii=False))
    sys.exit(rc)
