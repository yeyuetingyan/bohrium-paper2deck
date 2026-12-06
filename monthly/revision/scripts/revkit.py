"""revkit.py —— 审稿回复与返修的原语（确定性）。

三条底线
--------
1. **不许冒称**：不得伪造审稿人逐字原话、不得声称补做了实验、不得声称编辑部已接收。
2. **声称的修改必须真落地**：回复信里每处"已修改"都要能在修订稿里找到（quote_after 逐字存在），
   且原文（quote_before）确实存在于基线里 —— 否则就是"说了没改"。
3. **做不到要说清**：补实验/补数据/补文献做不到时，写 `not_possible` + 原因 + 替代说明，
   而不是糊过去。
"""

from __future__ import annotations

import json
import os
import re
import unicodedata

VERSION = "revkit/1.0"

DECISIONS = ["accept", "partial", "reject"]
TONES = ["accept", "clarify", "rebut", "appeal"]
EVIDENCE_STATUS = ["provided", "partial", "not_possible"]
COMMENT_TYPES = ["method", "data", "writing", "format", "ethics", "other"]

SEVERITY_RE = re.compile(r"(major|minor|major revision|minor revision|重大|次要|必须|建议|应|宜)", re.I)
SUB_SPLIT_RE = re.compile(r"[；;]|(?<=\S)\s*\((?:\d+|[a-z])\)\s*|\s*、\s*|"
                          r"(?<=[。.!?])\s*(?=[①-⑳])|(?<=[，,])\s*(?:并且|同时|另外|还需|此外)")
NUM_MARK_RE = re.compile(r"^\s*(?:[（(]?\d+[)）.、]|[①-⑳]|[-*•])\s*")

# 不该出现在回复信里的话（冒称/过度承诺）
FORBIDDEN_PHRASES = [
    "审稿人写道", "审稿人表示", "我们已补做", "已补充实验", "已重新实验", "已全部完成修改",
    "编辑部已接受", "已录用", "已证明该结论", "百分百", "完全解决",
]
HEDGE_SAFE = ["我们已按意见修改", "已修改", "已在正文中修改", "部分采纳", "未采纳"]

QUOTE_RE = re.compile(r"[“\"「『]([^”\"」』]{6,200})[”\"」』]")


def norm(s: str) -> str:
    t = unicodedata.normalize("NFKC", s or "").lower()
    t = re.sub(r"[\s\u3000]+", "", t)
    t = re.sub(r"[，。；：、！？,.;:!?'\"“”‘’（）()\[\]{}—\-…·/\\]+", "", t)
    return t


# ---------------------------------------------------------------- 材料解析


def split_paragraphs(text: str):
    blocks = [b.strip() for b in re.split(r"\n\s*\n", (text or "").replace("\r\n", "\n")) if b.strip()]
    return [{"para_id": f"p{i:03d}", "text": b} for i, b in enumerate(blocks, 1)]


def split_sections(text: str):
    """按 Markdown 标题切节；没有标题时整篇算 "body"。返回 [{section, paragraphs:[...]}]。"""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    sections, cur_name, cur_lines = [], "body", []
    for ln in lines:
        m = re.match(r"^(#{1,4})\s+(.+)$", ln.strip())
        if m:
            body = "\n".join(cur_lines).strip()
            if body:
                sections.append({"section": cur_name, "body": body})
            cur_name, cur_lines = m.group(2).strip(), []
        else:
            cur_lines.append(ln)
    body = "\n".join(cur_lines).strip()
    if body:
        sections.append({"section": cur_name, "body": body})
    if not sections:
        sections = [{"section": "body", "body": text or ""}]
    for s in sections:
        s["paragraphs"] = split_paragraphs(s["body"])
        # 行号：全篇累加，便于"定位到行"
        s["chars"] = len(s["body"])
    # 计算每段在全文中的起始偏移，便于给出 line 提示
    offset = 0
    for s in sections:
        for p in s["paragraphs"]:
            p["offset_hint"] = offset
            offset += len(p["text"]) + 1
    return sections


def parse_comments(text: str):
    """把意见摘要拆成条目 + 子要求。返回 [{cid, text, type, severity, subs:[{sid,text}]}]"""
    lines = [l.rstrip() for l in (text or "").replace("\r\n", "\n").split("\n")]
    items, cur = [], None
    for ln in lines:
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        mark = NUM_MARK_RE.match(s)
        is_new = bool(mark) or bool(re.match(r"^(审稿意见|意见|Comment)\s*\d+", s, re.I))
        if is_new:
            body = NUM_MARK_RE.sub("", s)
            body = re.sub(r"^(审稿意见|意见|Comment)\s*\d+[:：]?\s*", "", body, flags=re.I)
            cur = {"text": body.strip(), "subs": []}
            items.append(cur)
        elif cur is not None:
            cur["text"] = (cur["text"] + " " + s).strip()
    if not items:
        for b in split_paragraphs(text):
            items.append({"text": b["text"], "subs": []})
    out = []
    for i, it in enumerate(items, 1):
        text_i = it["text"]
        subs = [x.strip() for x in SUB_SPLIT_RE.split(text_i) if x and len(x.strip()) >= 4]
        if len(subs) <= 1:
            subs = [text_i.strip()]
        sev = "major" if re.search(r"major|重大|必须|应|required", text_i, re.I) else "minor"
        ctype = "other"
        for kw, t in ((r"实验|样本|统计|方法|模型|对照|重复", "method"),
                      (r"数据|数据集|原始数据|可获取|补充表", "data"),
                      (r"文献|引用|相关工作|引用不足", "writing"),
                      (r"格式|排版|图|表|标点|字数|格式要求", "format"),
                      (r"伦理|知情同意|审批|利益冲突", "ethics")):
            if re.search(kw, text_i):
                ctype = t
                break
        out.append({
            "cid": f"C{i:02d}",
            "text": text_i,
            "type": ctype,
            "severity": sev,
            "subs": [{"sid": f"C{i:02d}.{j}", "text": s} for j, s in enumerate(subs, 1)],
        })
    return out


def quote_in(quote: str, text: str) -> bool:
    q, t = norm(quote), norm(text)
    return bool(q) and q in t


def find_section(text: str, needle: str):
    """在稿件里找某个片段落在哪一节哪一段。返回 {section, para_id} 或 None。"""
    for sec in split_sections(text):
        for p in sec["paragraphs"]:
            if quote_in(needle, p["text"]):
                return {"section": sec["section"], "para_id": p["para_id"]}
    return None


# ---------------------------------------------------------------- IO


def read_text(path):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8-sig", errors="replace")
    except Exception:
        return ""


def read_json(path, default=None):
    try:
        with open(path, "rb") as f:
            return json.loads(f.read().decode("utf-8-sig", errors="replace"))
    except Exception:
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def find_material(input_dir: str, names):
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
