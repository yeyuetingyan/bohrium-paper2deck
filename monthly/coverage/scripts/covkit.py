"""covkit.py —— 检索覆盖率与遗漏分析的原语（确定性）。

三条底线（对应题面点名的四种失效）
----------------------------------
1. **分子分母必须来自冻结的参考集**，不许"以结果定义分母"（用检索结果反推应检文献）。
2. **没找到 ≠ 不相关**：未命中项要留在清单里并归类，不许直接划掉。
3. **补检必须有实质差异**：换同义词重跑不算补检；声称的新增命中必须指向参考集里原本漏掉的条目。
"""

from __future__ import annotations

import difflib
import json
import os
import re
import unicodedata

VERSION = "covkit/1.0"

MISS_CAUSES = [
    "query_term_gap",        # 查询词未覆盖同义表达
    "field_restriction",     # 检索字段限制过窄
    "time_window",           # 时间窗截断
    "source_not_indexed",    # 来源库未收录
    "identifier_anomaly",    # 记录标识异常（错号/重复/缺号）
    "metadata_missing",      # 元数据缺失无法匹配
    "unclassified",          # 待人工归类（允许，但要写明为何归不了）
]

STATUSES = ["hit", "miss"]
FORBIDDEN = [
    "覆盖全部数据库", "全库覆盖", "已实时检索", "实时覆盖", "穷尽检索",
    "无遗漏", "遗漏已全部消除", "完整覆盖全部文献",
]

DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:a-z0-9]+", re.I)


def norm(s: str) -> str:
    t = unicodedata.normalize("NFKC", s or "").lower()
    t = re.sub(r"[\s\u3000]+", "", t)
    t = re.sub(r"[，。；：、！？,.;:!?'\"“”‘’（）()\[\]{}—\-…·/\\]+", "", t)
    return t


def norm_doi(v: str):
    if not v:
        return None
    s = str(v).strip().lower()
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi:\s*", "", s)
    m = DOI_RE.search(s)
    return m.group(0).rstrip(".") if m else None


def norm_title(v: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", unicodedata.normalize("NFKC", v or "").lower())


def title_similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, norm_title(a), norm_title(b)).ratio()


def match_kind(ref: dict, result: dict):
    """返回 (kind, score)：exact_doi / title_year / fuzzy_title / none"""
    rd, gd = norm_doi(ref.get("doi")), norm_doi(result.get("doi"))
    if rd and gd and rd == gd:
        return "exact_doi", 1.0
    if norm_title(ref.get("title")) and norm_title(ref.get("title")) == norm_title(result.get("title")):
        ry, gy = str(ref.get("year") or ""), str(result.get("year") or "")
        return ("title_year", 1.0) if (ry and ry == gy) else ("fuzzy_title", 0.95)
    sim = title_similarity(ref.get("title", ""), result.get("title", ""))
    if sim >= 0.85:
        return "fuzzy_title", sim
    return "none", sim


def parse_queries(doc):
    """查询日志：兼容 [{id,query,field,year_from,year_to,source,iteration}] 或 {"00queries":[...]}"""
    if isinstance(doc, dict):
        for k in ("queries", "query_log", "iterations", "rounds", "search_log"):
            if isinstance(doc.get(k), list):
                doc = doc[k]
                break
        else:
            doc = []
    out = []
    for i, q in enumerate(doc if isinstance(doc, list) else [], 1):
        if isinstance(q, str):
            out.append({"query_id": f"Q{i:02d}", "query": q})
            continue
        out.append({
            "query_id": str(q.get("id") or q.get("query_id") or f"Q{i:02d}"),
            "query": str(q.get("query") or q.get("text") or q.get("q") or ""),
            "field": str(q.get("field") or q.get("fields") or ""),
            "year_from": q.get("year_from") or q.get("start_year") or "",
            "year_to": q.get("year_to") or q.get("end_year") or "",
            "source": str(q.get("source") or q.get("database") or ""),
            "iteration": q.get("iteration") or q.get("round") or 1,
        })
    return out


def parse_results(doc):
    """检索结果：兼容 [{id,title,year,doi,source,query_id?}] 或 {"results":[...]}"""
    if isinstance(doc, dict):
        for k in ("results", "records", "hits", "items"):
            if isinstance(doc.get(k), list):
                doc = doc[k]
                break
        else:
            doc = []
    out = []
    for i, r in enumerate(doc if isinstance(doc, list) else [], 1):
        if isinstance(r, str):
            out.append({"result_id": f"R{i:03d}", "title": r})
            continue
        out.append({
            "result_id": str(r.get("id") or r.get("result_id") or f"R{i:03d}"),
            "title": str(r.get("title") or ""),
            "year": r.get("year") or "",
            "doi": r.get("doi") or "",
            "source": str(r.get("source") or r.get("database") or ""),
            "query_id": str(r.get("query_id") or r.get("query") or ""),
        })
    return out


def parse_reference_set(doc):
    """参考集（已知相关文献）：兼容 {"items":[...]} / {"reference_set":{...}} / 裸列表"""
    if isinstance(doc, dict):
        for k in ("items", "reference_set", "known", "references", "included"):
            v = doc.get(k)
            if isinstance(v, list):
                doc = v
                break
            if isinstance(v, dict) and isinstance(v.get("items"), list):
                doc = v["items"]
                break
        else:
            doc = []
    out = []
    for i, r in enumerate(doc if isinstance(doc, list) else [], 1):
        if isinstance(r, str):
            out.append({"ref_id": f"K{i:03d}", "title": r})
            continue
        out.append({
            "ref_id": str(r.get("ref_id") or r.get("id") or f"K{i:03d}"),
            "title": str(r.get("title") or ""),
            "year": r.get("year") or "",
            "doi": r.get("doi") or "",
            "note": str(r.get("note") or ""),
        })
    return out


NEG_BEFORE = ("未", "不", "非", "无", "没有", "不得", "避免", "禁止", "拒绝", "不能", "尚未")


def forbidden_hits(text: str, window: int = 14):
    """找出冒称表述，但**跳过被否定语境**（"未声称实时覆盖""不承诺无遗漏"是诚实表述，不是冒称）。"""
    hits = []
    for p in FORBIDDEN:
        start = 0
        while True:
            i = text.find(p, start)
            if i < 0:
                break
            ctx = text[max(0, i - window):i]
            if not any(neg in ctx for neg in NEG_BEFORE):
                hits.append({"phrase": p, "context": text[max(0, i - 12):i + len(p) + 12]})
            start = i + len(p)
    return hits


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
