"""auditkit.py —— 引用与事实核验的原语（确定性）。

判据（对应题面六类问题与三条"做对"标准）
----------------------------------------
* 每条发现必须能指到**具体原文位置**（章节 + 段号 + 逐字片段）。
* 引用类发现必须能**解析到参考文献表**；解析不到的引用本身就是一个发现。
* 严重度必须与缺陷性质匹配（major / minor / info），不许一律写"重大"。
* 修改建议必须**可执行**（说清补什么证据、改哪一句、把哪个结论降级），不许 "建议加强论证"。
* 判断不了的条目标 `no_judgement` 并进待复核，**不凭空补结论**。
"""

from __future__ import annotations

import json
import os
import re
import unicodedata

VERSION = "auditkit/1.0"

CATEGORIES = ["citation_support", "fact_source", "method_design",
              "statistics", "argument_chain", "norms", "other"]
SEVERITIES = ["major", "minor", "info"]
SUPPORT_LEVELS = ["fully_supported", "partially_supported", "not_supported", "no_judgement"]

# 六类问题的判据词（用于给"候选发现"打标签，不用于下结论）
CATEGORY_HINTS = {
    "citation_support": [r"引用", r"\[(\d+)\]", r"\(([A-Za-z]+),\s*\d{4}\)", r"文献", r"et al"],
    "fact_source": [r"来源", r"预印本", r"撤稿", r"更正", r"版本", r"数据库", r"登记号", r"批号"],
    "method_design": [r"随机", r"对照", r"盲法", r"样本量", r"分组", r"终点", r"设计"],
    "statistics": [r"P\s*[=<>]", r"置信区间", r"CI", r"方差", r"检验", r"效应量", r"多重比较"],
    "argument_chain": [r"因此", r"表明", r"证明", r"导致", r"说明", r"支持", r"结论"],
    "norms": [r"伦理", r"知情同意", r"利益冲突", r"数据可得", r"作者贡献", r"基金"],
}

# 不可执行/空泛建议（会被判 suggestions_executable 失败）
VAGUE_SUGGESTIONS = [
    "建议加强论证", "建议补充论证", "建议完善", "建议加强逻辑", "建议进一步研究",
    "建议补充说明", "建议改进", "建议优化", "有待完善", "需进一步探讨",
]
# 冒称：没做却说做了
FORBIDDEN = [
    "已联网核实全部引用", "全部引用均真实存在", "已完成全文审查", "逐字核对了全部参考文献",
    "已核实所有事实", "已确认无学术不端",
]
NEG_BEFORE = ("未", "不", "非", "无", "没有", "不得", "不能", "尚未", "无法")

ACTION_VERBS = ["补充", "补上", "给出", "改写", "降级", "删除", "改为", "标注", "报告",
                "替换", "核对", "查证", "限定", "缩小", "增加", "说明", "撤回"]

CITE_BRACKET_RE = re.compile(r"\[(\d+(?:\s*[,–-]\s*\d+)*)\]")
CITE_AUTHOR_RE = re.compile(r"\(([A-Z][A-Za-z\-]+(?:\s*(?:et al\.?|&|and)\s*[A-Za-z\-]*)?),\s*(\d{4})\)")
CITE_LATEX_RE = re.compile(r"\\cite\{([^}]+)\}")
REF_ENTRY_RE = re.compile(r"^\s*\[?(\d+)\]?[\.\)]\s*(.+)$")
DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:a-z0-9]+", re.I)


def norm(s: str) -> str:
    t = unicodedata.normalize("NFKC", s or "").lower()
    t = re.sub(r"[\s\u3000]+", "", t)
    t = re.sub(r"[，。；：、！？,.;:!?'\"“”‘’（）()\[\]{}—\-…·/\\]+", "", t)
    return t


def split_sections(text: str):
    lines = (text or "").replace("\r\n", "\n").split("\n")
    sections, name, buf = [], "body", []
    for ln in lines:
        m = re.match(r"^(#{1,4})\s+(.+)$", ln.strip())
        if m:
            body = "\n".join(buf).strip()
            if body:
                sections.append({"section": name, "body": body})
            name, buf = m.group(2).strip(), []
        else:
            buf.append(ln)
    body = "\n".join(buf).strip()
    if body:
        sections.append({"section": name, "body": body})
    if not sections:
        sections = [{"section": "body", "body": text or ""}]
    for s in sections:
        paras = [p.strip() for p in re.split(r"\n\s*\n", s["body"]) if p.strip()] or [s["body"]]
        s["paragraphs"] = [{"para_id": f"p{i:03d}", "text": p} for i, p in enumerate(paras, 1)]
    return sections


def split_sentences(text: str):
    t = unicodedata.normalize("NFKC", text or "")
    t = re.sub(r"(?<=\d)\.(?=\d)", "\x00", t)
    parts = [p.strip().replace("\x00", ".") for p in re.split(r"(?<=[。！？])|(?<=[.!?])(?=\s)", t)]
    return [p for p in parts if p]


def extract_citations(text: str):
    """返回 [{raw, kind, ids|keys|author_year}]"""
    out = []
    for m in CITE_BRACKET_RE.finditer(text or ""):
        ids = []
        for chunk in re.split(r"[,]", m.group(1)):
            chunk = chunk.strip()
            if re.match(r"^\d+$", chunk):
                ids.append(chunk)
            else:
                rng = re.match(r"^(\d+)\s*[–-]\s*(\d+)$", chunk)
                if rng:
                    a, b = int(rng.group(1)), int(rng.group(2))
                    ids += [str(x) for x in range(a, min(b, a + 50) + 1)]
        out.append({"raw": m.group(0), "kind": "numeric", "ids": ids})
    for m in CITE_AUTHOR_RE.finditer(text or ""):
        out.append({"raw": m.group(0), "kind": "author_year",
                    "key": f"{m.group(1)} {m.group(2)}".lower()})
    for m in CITE_LATEX_RE.finditer(text or ""):
        out.append({"raw": m.group(0), "kind": "latex",
                    "ids": [k.strip() for k in m.group(1).split(",") if k.strip()]})
    return out


def parse_bibliography(text: str):
    """参考文献表：按 [n] / n. / n) 解析；返回 {num: entry_text} 与 {dois}"""
    entries, order = {}, []
    for ln in (text or "").replace("\r\n", "\n").split("\n"):
        m = REF_ENTRY_RE.match(ln.strip())
        if m:
            entries[m.group(1)] = m.group(2).strip()
            order.append(m.group(1))
    if not entries:
        for i, ln in enumerate([l.strip() for l in (text or "").split("\n") if l.strip()], 1):
            entries[str(i)] = ln
            order.append(str(i))
    dois = {k: (DOI_RE.search(v).group(0) if DOI_RE.search(v) else None) for k, v in entries.items()}
    return {"entries": entries, "order": order, "dois": dois}


def claims_with_citations(sections):
    """把带引用的句子提成"候选主张"：{claim_id, section, para_id, sentence, citations}"""
    out = []
    n = 0
    for sec in sections:
        for p in sec["paragraphs"]:
            for sent in split_sentences(p["text"]):
                cites = extract_citations(sent)
                if not cites:
                    continue
                n += 1
                out.append({
                    "claim_id": f"CL{n:03d}",
                    "section": sec["section"],
                    "para_id": p["para_id"],
                    "sentence": sent,
                    "citations": cites,
                })
    return out


def category_hints(text: str):
    hits = []
    for cat, pats in CATEGORY_HINTS.items():
        if any(re.search(p, text or "") for p in pats):
            hits.append(cat)
    return hits


def quote_in(quote: str, text: str) -> bool:
    q, t = norm(quote), norm(text)
    return bool(q) and q in t


def forbidden_hits(text: str, window: int = 14):
    """冒称检测；跳过否定语境（'未联网核实全部引用' 是诚实表述）。"""
    hits = []
    for p in FORBIDDEN:
        start = 0
        while True:
            i = text.find(p, start)
            if i < 0:
                break
            ctx = text[max(0, i - window):i]
            if not any(neg in ctx for neg in NEG_BEFORE):
                hits.append(p)
            start = i + len(p)
    return hits


def suggestion_is_executable(s: str):
    """可执行 = 有动作动词 且 不是空泛套话 且 有一定长度。"""
    s = (s or "").strip()
    if len(s) < 10:
        return False, "too_short"
    if any(v in s for v in VAGUE_SUGGESTIONS) and len(s) < 24:
        return False, "vague"
    if not any(v in s for v in ACTION_VERBS):
        return False, "no_action_verb"
    return True, "ok"


def read_json(path, default=None):
    try:
        with open(path, "rb") as f:
            return json.loads(f.read().decode("utf-8-sig", errors="replace"))
    except Exception:
        return default


def read_text(path):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8-sig", errors="replace")
    except Exception:
        return ""


def write_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def find_file(input_dir: str, names):
    for n in names:
        for base in ("materials", ""):
            p = os.path.join(input_dir, base, n) if base else os.path.join(input_dir, n)
            if os.path.exists(p):
                return p
    for base in ("materials", ""):
        d = os.path.join(input_dir, base) if base else input_dir
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                low = f.lower()
                for n in names:
                    if n.split(".")[0] in low:
                        return os.path.join(d, f)
    return None
