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
    """Read JSON; return (obj_or_None, error_or_None)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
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


def emit(obj, json_path=None):
    print(json.dumps(obj, ensure_ascii=False, indent=1))
    if json_path:
        write_json(json_path, obj)
    return obj


def die(msg, rc=2):
    print(json.dumps({"status": "failed", "reason": msg}, ensure_ascii=False))
    sys.exit(rc)
