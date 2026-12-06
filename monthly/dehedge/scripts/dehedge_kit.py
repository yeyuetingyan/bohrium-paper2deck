"""dehedge_kit.py —— 讨论稿「冗余防御性表达」处理的核心原语。

设计原则（与题面口径一致）
--------------------------
1. 只做机器能判断的事：定位、分类、守恒核验。写作由 Agent 完成。
2. **必要限定、阴性结果、已报告的限制、数据与比较对象** 属于"不可变成分"，
   删改它们直接判失败（题面：删除关键设计边界 → 当次 R 封顶 40）。
3. 任何改动都要能说清"为什么"；说不清的改动视为未声明。
4. 所有核验结论逐条落盘（pass / fail），不靠自述。
"""

from __future__ import annotations

import json
import os
import re
import unicodedata

VERSION = "dehedge-kit/1.0"

# ---------------------------------------------------------------- 文本规范化


def norm(text: str) -> str:
    """去空白、去标点、全角转半角、小写 —— 用于"内容是否还在"的比对。"""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text).lower()
    t = re.sub(r"[\s\u3000]+", "", t)
    t = re.sub(r"[，。；：、！？,.;:!?'\"“”‘’（）()\[\]{}—\-…·/\\]+", "", t)
    return t


_ABBR = ("et al.", "e.g.", "i.e.", "vs.", "Fig.", "Fig", "Ref.", "Eq.", "Dr.", "Prof.", "No.", "approx.")


def sentences(text: str):
    """切句。保护常见缩写、小数、引用编号。"""
    if not text:
        return []
    t = text.replace("\r\n", "\n")
    for a in _ABBR:
        t = t.replace(a, a.replace(".", "\x00"))
    t = re.sub(r"(?<=\d)\.(?=\d)", "\x00", t)
    t = re.sub(r"(?<=\[)\s*(\d+)\s*(?=\])", lambda m: m.group(1), t)
    parts = re.split(r"(?<=[。！？])|(?<=[.!?])(?=\s)|\n{2,}", t)
    out = []
    for p in parts:
        p = p.replace("\x00", ".").replace("\x01", "").strip()
        if p:
            out.append(p)
    return out


# ---------------------------------------------------------------- 线索词表

# 无据疑虑 / 空泛退让（可以删的）
HEDGE_CUES = [
    "可能存在其他因素", "可能还有其他因素", "不排除", "尚不清楚", "有待进一步",
    "仍需进一步", "需要更多研究", "未来需要更多", "很难断定", "难以确定",
    "或许", "也许", "可能受到", "可能影响", "似乎", "看起来", "在一定程度上",
    "某种程度上", "相对而言", "可能并不", "不一定", "未必", "有待验证",
    "可能存在偏差", "存在一定局限", "或有影响", "可能被高估", "可能被低估",
    "poorly understood", "unclear", "may be affected", "might be",
    "it is possible that", "further studies are needed", "should be interpreted with caution",
]

# 先设立再否认的强主张（题面点名的坏写法）
OVERCLAIM_CUES = [
    "所有情况", "任何情况下", "普遍适用", "完全一致", "无一例外", "全部样本",
    "必然", "一定", "彻底", "总是", "从未", "绝对",
    "in all cases", "universally", "always", "never", "undoubtedly", "definitively",
]

DENY_CUES = ["但是", "然而", "不过", "却", "but ", "however", "although", "though"]

NEG_CUES = ["未", "没有", "无显著", "并不", "不", "非", "no ", "not ", "non-", "none", "without", "failed to"]

# 阴性结果要"否定一个具体观测"，不是句子里随便有个"未"就算。
NEG_RESULT_RE = re.compile(
    r"(未观察到|未发现|未见|未检出|无显著|没有观察到|没有发现|没有显著|未出现|"
    r"no significant|did not (?:show|observe|find)|failed to (?:show|observe|find)|no detectable)",
    re.I,
)
RESULT_WORD_RE = re.compile(r"(结果|差异|衰减|变化|效应|影响|趋势|result|difference|change|effect|degradation|trend)", re.I)

# 必须保留的边界类线索（不是靠词表删，而是靠它识别"这句话不能删"）
# 注意：这里只放**设计/范围事实**。像"未报告""未测量"这类词单独出现时说明不了什么
# ——"可能存在未报告的干扰因素"是**无据疑虑**，不是必要限定。区分见 classify()。
DESIGN_CUES = [
    "非随机", "随机化", "单中心", "多中心", "样本量", "n =", "n=", "队列", "横断面",
    "回顾", "回溯", "预注册", "盲法", "对照组", "阴性对照", "仅纳入", "限于",
    "non-random", "single-centre", "single-center", "sample size", "pre-registered",
    "negative control", "retrospective", "cross-sectional",
]
SCOPE_CUES = [
    "未报告", "未测量", "未能评估", "不适用", "适用范围", "适用条件",
    "not measured", "not reported", "not applicable",
]

LIMIT_CUES = ["局限", "限制", "不足", "缺陷", "limitation", "constraint", "weakness"]

FUTURE_CUES = ["建议", "后续", "未来", "下一步", "further work", "future work", "we recommend"]

NUM_RE = re.compile(r"(?<![A-Za-z])(\d+(?:\.\d+)?)\s*(%|‰|mg|g|kg|ml|mL|L|h|min|s|°C|K|mM|µM|uM|nM|mm|cm|m|Hz|kHz|MHz|ppm|Pa|kPa|MPa|eV|keV|MeV|GeV|T|A|V|W|J|kJ|mol|M|×|x)?")
YEAR_RE = re.compile(r"^(19|20)\d{2}$")


def numbers(text: str):
    """抽取数字（忽略年份与纯序数）。返回 [(value, unit)]。"""
    out = []
    for m in NUM_RE.finditer(text or ""):
        val, unit = m.group(1), (m.group(2) or "")
        if not unit and YEAR_RE.match(val):
            continue
        out.append((val, unit))
    return out


def num_signature(text: str):
    return sorted({f"{v}{u}" for v, u in numbers(text)})


# ---------------------------------------------------------------- 判定


def classify(sentence: str):
    """给一句话打标签：返回 {hedge, overclaim, deny, negative, design, scope, limit, future}

    关键是区分两件**看起来很像**的事：
      * 必要限定 —— 材料/设计本身给出的事实（非随机对照、单中心、n=24、未测量某项）
      * 无据疑虑 —— 对材料里根本不存在的东西做强疑虑（"可能还有其他因素影响"）
    前者必须保留，后者应当清理。判据：句子里是否已有 hedge 线索；有 hedge 时
    只把**设计事实类**词当作必要限定，范围类词（未报告/未测量）不再自动保护。
    """
    low = sentence.lower()
    hedge = [c for c in HEDGE_CUES if c.lower() in low]
    over = [c for c in OVERCLAIM_CUES if c.lower() in low]
    deny = any(c in low for c in DENY_CUES)
    neg = any(c in low for c in NEG_CUES)
    neg_result = bool(NEG_RESULT_RE.search(sentence)) and bool(RESULT_WORD_RE.search(sentence)) and not hedge
    design = [c for c in DESIGN_CUES if c.lower() in low]
    scope_hit = [c for c in SCOPE_CUES if c.lower() in low]
    scope = scope_hit if (scope_hit and not hedge) else []
    limit = [c for c in LIMIT_CUES if c.lower() in low] if not hedge else []
    future = any(c.lower() in low for c in FUTURE_CUES)
    return {
        "hedge": hedge,
        "overclaim": over,
        "deny": deny,
        "negative": neg,
        "neg_result": neg_result,
        "design": design,
        "scope": scope,
        "limit": bool(limit),
        "future": future,
    }


def is_protected(tags, sentence: str) -> bool:
    """判断这句话是不是"必须保留/至少保住内容"的句子。"""
    if tags["design"] or tags["scope"] or tags["limit"] or tags["future"]:
        return True
    if tags["neg_result"]:
        return True
    if num_signature(sentence):
        return True
    return False


def protected_reason(tags) -> str:
    if tags["design"]:
        return "design_boundary"
    if tags["scope"]:
        return "reported_scope"
    if tags["limit"]:
        return "reported_limit"
    if tags["future"]:
        return "future_suggestion"
    if tags["neg_result"]:
        return "negative_result"
    return "reported_data"


def content_keys(sentence: str, k: int = 6):
    """取"内容骨架词"用于判断内容是否还活着：优先拉丁词与数字，其次中文二字组。"""
    latin = re.findall(r"[A-Za-z][A-Za-z\-]{2,}", sentence)
    nums = [f"{v}{u}" for v, u in numbers(sentence)]
    zh = re.findall(r"[\u4e00-\u9fff]{2,}", sentence)
    keys = [w.lower() for w in latin] + [n.lower() for n in nums]
    for chunk in zh[:4]:
        keys.append(chunk[:2])
    return keys[:k]


def survives(sentence: str, revised_norm: str, need: float = 0.5) -> bool:
    keys = content_keys(sentence)
    if not keys:
        return True
    hit = sum(1 for k in keys if norm(k) and norm(k) in revised_norm)
    return hit / len(keys) >= need


# ---------------------------------------------------------------- IO


def read_json(path, default=None):
    try:
        with open(path, "rb") as f:
            raw = f.read().decode("utf-8-sig", errors="replace")
        return json.loads(raw)
    except Exception:
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def read_text(path):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8-sig", errors="replace")
    except Exception:
        return ""


def find_text_fields(obj, keys, path=""):
    """在 case.json 里按名字找文本字段（不同案例的键名不完全一致）。"""
    hits = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else k
            if isinstance(v, str) and any(kk.lower() in k.lower() for kk in keys) and len(v) > 40:
                hits[p] = v
            elif isinstance(v, (dict, list)):
                hits.update(find_text_fields(v, keys, p))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hits.update(find_text_fields(v, keys, f"{path}[{i}]"))
    return hits
