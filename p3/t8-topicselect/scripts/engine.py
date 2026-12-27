#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Topic selection & innovation assessment engine: problem definition, evidence matrix, novelty and feasibility."""
from __future__ import annotations

import csv
import os
import re

import common as C

CONTROL = {"case.json", "task.md", "task.txt", "requirement.md", "instructions.md",
           "resources.yaml", "resources.yml", "environment/resources.yaml", "environment/resources.yml"}


def _rows_from_file(rel, path):
    ext = os.path.splitext(rel)[1].lower()
    rows = []
    if ext == ".json":
        obj = C.read_json(path, default=None)
        if isinstance(obj, list):
            rows = [x for x in obj if isinstance(x, dict)]
        elif isinstance(obj, dict):
            for key in ("records", "papers", "literature", "evidence", "items", "documents", "works", "data"):
                if isinstance(obj.get(key), list):
                    rows.extend([x for x in obj[key] if isinstance(x, dict)])
                    break
            else:
                if any(k in obj for k in ("title", "doi", "abstract", "filename")):
                    rows = [obj]
    elif ext in (".jsonl", ".ndjson"):
        rows = C.jsonl_read(path)
    elif ext in (".csv", ".tsv"):
        try:
            with open(path, "r", encoding="utf-8-sig", newline="") as fh:
                sample = fh.read(4096)
                fh.seek(0)
                dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|") if sample.strip() else csv.excel
                for row in csv.DictReader(fh, dialect=dialect):
                    rows.append({k: v for k, v in row.items() if k})
        except Exception:
            rows = []
    return rows


def _list_str(v):
    if not v:
        return []
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    return [x.strip() for x in re.split(r"[;\n]", str(v)) if x.strip()]


def _tokens(text):
    low = str(text or "").lower()
    words = set(re.findall(r"[a-z0-9]{3,}", low))
    zh = re.findall(r"[\u4e00-\u9fff]{2,}", str(text or ""))
    words.update(zh)
    return words


def _first_line(text):
    for raw in (text or "").splitlines():
        s = raw.strip()
        if s and not s.startswith("#"):
            return s[:240]
    for raw in (text or "").splitlines():
        s = re.sub(r"^#+\s*", "", raw.strip())
        if s:
            return s[:240]
    return ""


def _stance(row):
    explicit = str(row.get("stance") or row.get("position") or "").lower()
    if any(k in explicit for k in ("contradict", "oppose", "refute", "negative", "不支持", "相反", "反对")):
        return "contradicts"
    if any(k in explicit for k in ("support", "consistent", "confirm", "支持", "一致")):
        return "supports"
    if any(k in explicit for k in ("mixed", "partial", "混合")):
        return "mixed"
    if row.get("contradicts"):
        return "contradicts"
    if row.get("supports") is True:
        return "supports"
    low = (str(row.get("conclusion") or "") + " " + str(row.get("abstract") or "")).lower()
    if any(k in low for k in ("contradict", "no significant", "fail", "limitation", "however", "相反", "局限")):
        return "mixed"
    return "unknown"


def analyze(input_dir, work, out):
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    case = C.read_json(os.path.join(input_dir, "case.json"), default={}) or {}
    if not isinstance(case, dict):
        case = {}
    task_text = ""
    for name in ("task.md", "task.txt", "requirement.md", "instructions.md"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            task_text = C.read_text(p)
            break
    resources_path = None
    for cand in ("environment/resources.yaml", "environment/resources.yml", "resources.yaml"):
        if os.path.exists(os.path.join(input_dir, cand)):
            resources_path = cand
            break
    files = C.list_input_files(input_dir)
    sources, records, failures = [], [], []
    for rel, path in files:
        base = os.path.basename(rel).lower()
        if rel in CONTROL or base in CONTROL or (base.startswith("subscription") and base.endswith(".json")):
            continue
        try:
            sha, size = C.sha256_file(path), os.path.getsize(path)
        except Exception as exc:
            failures.append({"stage": "inventory", "path": rel, "reason": "permission_or_io",
                             "detail": "%s:%s" % (type(exc).__name__, str(exc)[:160])})
            continue
        sources.append({"path": rel, "sha256": sha, "bytes": size})
        ext = os.path.splitext(rel)[1].lower()
        rows = _rows_from_file(rel, path) if ext in (".json", ".jsonl", ".ndjson", ".csv", ".tsv") else []
        if rows:
            for i, r in enumerate(rows):
                rr = dict(r)
                rr["_source_file"] = rel
                rr["_source_sha256"] = sha
                rr["_row_index"] = i + 1
                records.append(rr)
        elif ext in (".md", ".txt"):
            # task/notes text is kept as context, not treated as fabricated evidence records
            continue
        else:
            failures.append({"stage": "inventory", "path": rel, "reason": "unsupported_file_type"})
    for key in ("records", "papers", "literature", "evidence", "items"):
        if isinstance(case.get(key), list):
            for i, r in enumerate(case[key]):
                if isinstance(r, dict):
                    rr = dict(r)
                    rr["_source_file"] = "case.json#" + key
                    rr["_source_sha256"] = None
                    rr["_row_index"] = i + 1
                    records.append(rr)

    question = str(case.get("research_question") or case.get("question") or case.get("title") or
                   _first_line(task_text) or "").strip()
    topic = str(case.get("topic") or case.get("title") or question[:120] or "").strip()
    # Problem definition: five required elements; never invent variables/results.
    pd_in = case.get("problem_definition") if isinstance(case.get("problem_definition"), dict) else {}
    def _pd(key, aliases):
        for src in (pd_in, case):
            for k in [key] + aliases:
                if src.get(k) not in (None, "", []):
                    return src[k], "material:" + k
        return None, "missing"
    obj, obj_src = _pd("object", ["research_object", "subject"])
    variables, var_src = _pd("variables", ["key_variables"])
    baseline, base_src = _pd("baseline", ["comparator", "control"])
    expected, exp_src = _pd("expected_conclusion", ["hypothesis", "expected"])
    falsifiable, fal_src = _pd("falsifiable_conditions", ["falsification_conditions"])
    missing_pd = [k for k, v in (("object", obj), ("variables", variables), ("baseline", baseline),
                                 ("expected_conclusion", expected),
                                 ("falsifiable_conditions", falsifiable)) if not v]
    if not obj and question:
        obj, obj_src = "question object: " + question[:120], "derived_from_question (assumption, needs confirmation)"
        missing_pd = [x for x in missing_pd if x != "object"] if "object" in missing_pd else missing_pd
    problem_definition = {
        "question": question,
        "object": obj, "object_source": obj_src,
        "variables": variables if isinstance(variables, list) else ([] if variables is None else [variables]),
        "variables_source": var_src,
        "baseline": baseline, "baseline_source": base_src,
        "expected_conclusion": expected, "expected_conclusion_source": exp_src,
        "falsifiable_conditions": falsifiable if isinstance(falsifiable, list) else
        ([] if falsifiable is None else [falsifiable]),
        "falsifiable_conditions_source": fal_src,
        "complete": not missing_pd,
        "missing_elements": missing_pd,
        "assumption_note": "缺失要素保持 null/空并列入 missing_elements；仅 object 可标注为从问题派生待确认，不补造变量/基线/结论。",
    }

    # Evidence matrix rows.
    rows = []
    for i, r in enumerate(records):
        title = str(r.get("title") or "").strip()
        authors = r.get("authors") or r.get("author")
        if isinstance(authors, str):
            authors = [x.strip() for x in authors.replace(";", ",").split(",") if x.strip()]
        year = r.get("year") or (str(r.get("published_date") or r.get("date") or "")[:4] or None)
        doi, arxiv = C.norm_doi(r.get("doi")), C.norm_arxiv(r.get("arxiv_id") or r.get("arxiv"))
        locator = r.get("locator") or r.get("page") or r.get("section") or ("%s#row%d" % (
            r.get("_source_file") or "input", r.get("_row_index") or i + 1))
        quote = str(r.get("quote") or r.get("evidence") or "")[:600]
        miss = []
        for k, v in (("title", title), ("authors", authors), ("year", year),
                     ("identifier", doi or arxiv), ("conclusion", r.get("conclusion") or r.get("result")),
                     ("method", r.get("method")), ("data", r.get("data") or r.get("dataset")),
                     ("evaluation", r.get("evaluation") or r.get("metrics"))):
            if not v:
                miss.append(k)
        excluded_reason = None
        if not title:
            excluded_reason = "missing_title"
        elif str(r.get("exclude") or "").lower() in ("true", "1", "yes") or r.get("excluded") is True:
            excluded_reason = str(r.get("exclusion_reason") or "marked_excluded")
        elif str(r.get("relevance") or "").lower() in ("out_of_scope", "irrelevant", "excluded"):
            excluded_reason = str(r.get("relevance_reason") or "out_of_scope")
        else:
            # relevance: must have at least one topical token match OR explicit relevance flag
            q_tokens = _tokens(question + " " + topic)
            r_tokens = _tokens(title + " " + str(r.get("abstract") or "") + " " + str(r.get("keywords") or ""))
            overlap = sorted(q_tokens & r_tokens)
            if r.get("relevant") is False:
                excluded_reason = "marked_irrelevant"
            elif q_tokens and r_tokens and not overlap and not r.get("relevant"):
                excluded_reason = "no_topic_overlap_with_question"
        text_all = " ".join(str(r.get(k) or "") for k in ("title", "abstract", "conclusion", "result",
                                                          "claims", "method", "data", "keywords"))
        row = {
            "ref_id": "L%03d" % (i + 1),
            "title": title or None, "authors": authors if authors else None,
            "year": str(year) if year else None, "venue": r.get("venue") or r.get("journal"),
            "doi": doi, "arxiv_id": arxiv,
            "task": r.get("task") or r.get("research_task"),
            "method": r.get("method") or r.get("methods"),
            "data": r.get("data") or r.get("dataset"),
            "evaluation": r.get("evaluation") or r.get("metrics"),
            "conclusion": r.get("conclusion") or r.get("result") or r.get("findings"),
            "claims": r.get("claims") or r.get("contribution"),
            "stance": _stance(r),
            "contradicts": bool(r.get("contradicts")),
            "included": excluded_reason is None,
            "exclusion_reason": excluded_reason,
            "evidence_locator": locator,
            "quote": quote or None,
            "source_file": r.get("_source_file"),
            "source_sha256": r.get("_source_sha256"),
            "missing_fields": miss,
            "relevance_reason": ("与问题词项交集: %s" % ", ".join(sorted(_tokens(question + " " + topic) &
                                                               _tokens(text_all)))[:240]) if text_all else "缺少文本",
            "filter_reason": "included: 有标题且与问题范围相关" if excluded_reason is None else
                             "excluded: " + excluded_reason,
            "_text": text_all,
        }
        rows.append(row)

    included = [x for x in rows if x["included"]]
    # Innovation claims and coverage against provided materials only.
    raw_claims = []
    for key in ("innovation_claims", "claims", "contributions", "innovations"):
        val = case.get(key)
        if isinstance(val, list):
            raw_claims = val
            break
        if isinstance(val, str) and val.strip():
            raw_claims = _list_str(val)
            break
    claims = []
    for i, c in enumerate(raw_claims):
        if isinstance(c, dict):
            stmt = str(c.get("statement") or c.get("claim") or c.get("text") or "").strip()
            ctype = c.get("type") or c.get("innovation_type")
        else:
            stmt, ctype = str(c).strip(), None
        if not stmt:
            continue
        toks = _tokens(stmt)
        matched = []
        for row in included:
            overlap = sorted(toks & _tokens(row["_text"]))
            if overlap:
                matched.append({"ref_id": row["ref_id"], "overlap_terms": overlap[:8],
                                "evidence_locator": row["evidence_locator"]})
        if not ctype:
            low = stmt.lower()
            if any(k in low for k in ("method", "algorithm", "model", "框架", "方法")):
                ctype = "方法创新"
            elif any(k in low for k in ("dataset", "benchmark", "data", "数据")):
                ctype = "数据创新"
            elif any(k in low for k in ("application", "scenario", "场景", "应用")):
                ctype = "场景迁移"
            elif any(k in low for k in ("contradict", "revise", "修正", "推翻")):
                ctype = "结论修正"
            else:
                ctype = "未分类"
        claims.append({
            "claim_id": "I%02d" % (len(claims) + 1), "statement": stmt, "innovation_type": ctype,
            "covered_by": matched,
            "coverage_status": ("covered_in_provided_materials" if matched else
                                "not_found_in_provided_materials"),
            "boundary": ("已有提供的文献中命中 %d 条；仅限提供材料，不宣称全球新颖性" % len(matched)
                         if matched else "提供的材料中未发现覆盖；不宣称全球尚无人研究"),
            "source": "case." + ("innovation_claims" if raw_claims and isinstance(raw_claims[0], (str, dict)) else "claims"),
        })
    if not claims:
        claims.append({"claim_id": "I01", "statement": "材料未显式给出创新陈述（claims 为空，无法判定覆盖）",
                       "innovation_type": "未分类", "covered_by": [],
                       "coverage_status": "insufficient_claims",
                       "boundary": "不把材料缺失写成新颖性结论", "source": "missing"})
    closest = []
    q_toks = _tokens(question + " " + topic)
    for row in included:
        closest.append({"ref_id": row["ref_id"], "title": row["title"],
                        "overlap_count": len(q_toks & _tokens(row["_text"])),
                        "missing_dimensions": [k for k in ("task", "method", "data", "evaluation", "conclusion")
                                               if not row.get(k)]})
    closest.sort(key=lambda x: (-x["overlap_count"], x["ref_id"]))
    prior_work = {
        "comparison_dimensions": ["task", "method", "data", "evaluation", "conclusion"],
        "rows": [{k: row.get(k) for k in ("ref_id", "title", "authors", "year", "venue", "doi", "task",
                                           "method", "data", "evaluation", "conclusion", "evidence_locator")}
                 for row in included],
        "closest_works": closest[:5],
        "incomparable_reasons": [{"ref_id": row["ref_id"], "missing_fields": [
            k for k in ("task", "method", "data", "evaluation", "conclusion") if not row.get(k)]}
            for row in included if any(not row.get(k) for k in ("task", "method", "data", "evaluation", "conclusion"))],
    }

    # Feasibility prerequisites: only what materials state; unknown/missing explicit.
    feas_in = case.get("feasibility") if isinstance(case.get("feasibility"), dict) else {}
    resources_in = case.get("resources") if isinstance(case.get("resources"), dict) else {}
    prereq_defs = [
        ("data", ["data", "data_access", "dataset"]),
        ("compute", ["compute", "gpu", "cpu", "算力"]),
        ("experimental_conditions", ["experimental_conditions", "lab", "equipment", "实验条件"]),
        ("time_window", ["time_window", "time", "duration", "时间"]),
        ("personnel", ["personnel", "people", "capability", "人员"]),
    ]
    prerequisites, failure_risks, conditions = [], [], []
    for dim, keys in prereq_defs:
        val, src = None, "missing"
        for container, cname in ((feas_in, "case.feasibility"), (resources_in, "case.resources"), (case, "case")):
            for k in keys:
                if container.get(k) not in (None, "", []):
                    val, src = container.get(k), cname + "." + k
                    break
            if val is not None:
                break
        if val is not None:
            st = "provided"
            conditions.append("%s: %s" % (dim, val))
        else:
            st = "unknown_or_missing"
            failure_risks.append("%s 条件未在材料中给出，可行性需补充确认" % dim)
        prerequisites.append({"dimension": dim, "value": val, "status": st, "source": src,
                              "risk": "none_from_material" if st == "provided" else "missing_evidence"})
    feasibility = {
        "prerequisites": prerequisites,
        "conditions": conditions,
        "failure_risks": failure_risks,
        "conclusion": ("feasible_under_provided_conditions" if not failure_risks else
                       "conditional_or_unverified_due_to_missing_conditions"),
        "conclusion_basis": "逐项检查 materials 中给出的数据/算力/实验/时间/人员前提；缺失项不假设成立",
    }

    conflicts = []
    for row in rows:
        if row["included"] and row["stance"] in ("contradicts", "mixed"):
            conflicts.append({"ref_id": row["ref_id"], "title": row["title"],
                              "stance": row["stance"], "evidence_locator": row["evidence_locator"],
                              "quote": row["quote"],
                              "tradeoff": "保留冲突证据；不把它静默平均成支持性结论"})
    gaps = []
    if isinstance(case.get("research_gap"), (str, list)):
        gaps = case["research_gap"] if isinstance(case["research_gap"], list) else [case["research_gap"]]
    for c in claims:
        if c["coverage_status"] == "not_found_in_provided_materials":
            gaps.append("提供的材料中未找到对创新陈述「%s」的覆盖（仅材料边界，不是全球空白证明）" %
                        c["statement"][:100])
    if not gaps:
        gaps.append("提供的证据未给出可确认的研究空白；不把检索不到写成尚无人研究")
    comprehensive = {
        "claims": [{"claim_id": c["claim_id"], "statement": c["statement"],
                    "coverage_status": c["coverage_status"], "boundary": c["boundary"]} for c in claims],
        "evidence_count": len(included),
        "contradictory_count": len(conflicts),
        "conclusion": ("四件交付齐全（问题定义/已有工作比较/创新点识别/可行性判断）；结论仅限提供的材料范围"
                       if problem_definition["complete"] else
                       "部分交付：问题定义缺少要素 %s，结论仅限提供的材料范围" % problem_definition["missing_elements"]),
    }
    if not rows:
        failures.append({"stage": "evidence", "reason": "no_literature_records",
                         "detail": "input contained no literature records"})
    status = "ok" if rows and not failures else "partial"
    omissions = [
        {"kind": "空窗口", "where": "provided literature", "what": "提供的材料没有文献记录" if not rows
         else "提供了 %d 条文献记录（非空）" % len(rows), "why": "输入盘点结果",
         "impact": "无文献时不能评估已有工作/创新覆盖" if not rows else "无"},
        {"kind": "无结果", "where": "provided literature", "what": "未找到可额外补充的文献证据" if included
         else "未找到纳入证据", "why": "仅使用输入材料", "impact": "不推论全球无人研究"},
        {"kind": "来源未覆盖", "where": "/input", "what": "仅覆盖输入中提供的文献材料；未实时检索数据库/全文",
         "why": "离线 Skill 不发起网络请求", "impact": "未提供的文献、版本或补充材料可能改变覆盖判断"},
        {"kind": "权限失败", "where": "/input", "what": "未报告权限失败" if not any(f.get("reason") == "permission_or_io" for f in failures)
         else "存在读取/权限失败：%s" % [f.get("path") for f in failures], "why": "按实际读取结果记录",
         "impact": "失败材料未纳入证据矩阵"},
        {"kind": "接口失败", "where": "/input", "what": "未报告解析/接口失败" if not [f for f in failures if f.get("reason") != "permission_or_io"]
         else "存在解析/接口失败：%s" % [f.get("path") for f in failures], "why": "按实际解析结果记录",
         "impact": "未解析材料未纳入证据，不补造"},
    ]
    selection_basis = {
        "query": question,
        "scope": "研究问题与检索范围：topic=%s；来源=%s；仅针对输入提供的文献记录" % (topic, ",".join(s["path"] for s in sources)),
        "sources": [s["path"] for s in sources],
        "criteria": [
            {"name": "相关性", "rule": "标题/摘要/关键词与问题词项有交集或材料显式 relevant；否则 excluded"},
            {"name": "纳排规则", "rule": "缺标题或显式 excluded/irrelevant 排除；其余纳入证据矩阵（缺失字段保留 null）"},
            {"name": "证据回链", "rule": "每条记录带 source_file、source_sha256、evidence_locator/quote"},
            {"name": "新颖性边界", "rule": "只判断提供的材料中是否覆盖，不宣称全球新颖性"},
        ],
        "ranking_rule": "候选按问题词项重叠数降序、ref_id 升序；rank 从 1 连续编号，可复算",
        "candidates": [],
    }
    ranked = sorted(rows, key=lambda r: (-len(q_toks & _tokens(r["_text"])), r["ref_id"]))
    for i, r in enumerate(ranked):
        score = round(len(q_toks & _tokens(r["_text"])) / max(1, len(q_toks)), 4)
        selection_basis["candidates"].append({
            "work_id": r["ref_id"], "title": r["title"], "included": r["included"],
            "rank": i + 1, "score": score,
            "relevance_reason": r["relevance_reason"],
            "filter_reason": r["filter_reason"],
        })

    result = {
        "case_id": C.case_id_of(case),
        "status": status,
        "summary": {"n_records": len(rows), "n_included": len(included), "n_conflicts": len(conflicts),
                    "n_claims": len(claims), "n_covered_claims": sum(1 for c in claims if c["covered_by"]),
                    "question": question},
        "研究产物": {
            "问题定义": problem_definition,
            "已有工作比较": prior_work,
            "创新点识别": {"claims": claims, "global_novelty_claimed": False,
                       "boundary": "仅基于提供的材料；未提供材料/检索空白不写成新颖性结论"},
            "可行性判断": feasibility,
            "研究空白": gaps,
            "综合结论": comprehensive,
        },
        "证据矩阵": {
            "查询与范围": {"question": question, "topic": topic, "sources": [s["path"] for s in sources]},
            "纳排规则": selection_basis["criteria"],
            "文献证据": rows,
            "对比矩阵": prior_work,
            "证据回链": [{"ref_id": r["ref_id"], "source_file": r["source_file"],
                       "source_sha256": r["source_sha256"], "evidence_locator": r["evidence_locator"],
                       "quote": r["quote"]} for r in rows],
        },
        "不确定性": {
            "冲突证据": conflicts,
            "偏倚": ["仅输入材料可能存在选择/发表偏倚；未做系统检索与偏倚定量评估"],
            "空白": gaps,
            "无法确定项": [{"item": k, "reason": "材料缺失"} for k in problem_definition["missing_elements"]] +
                        [{"item": c["claim_id"], "reason": c["coverage_status"]} for c in claims
                         if c["coverage_status"] != "covered_in_provided_materials"] +
                        [{"item": "feasibility:" + x["dimension"], "reason": "missing_condition"}
                         for x in prerequisites if x["status"] != "provided"],
            "limitations": [
                "未进行实时检索/全文获取；所有结论仅限 /input 提供材料。",
                "创新覆盖判断基于词项/陈述比对，不是全球新颖性检索；缺失字段/空白不补造。",
                "研究问题缺失要素保持 null/空并标注假设，不伪造变量或预期结论。",
            ],
            "failures": failures,
            "missing_fields": [{"ref_id": r["ref_id"], "missing": r["missing_fields"]} for r in rows if r["missing_fields"]],
            "unsupported_claims": [],
        },
        "selection_basis": selection_basis,
        "omissions": omissions,
        "reproducible_basis": {
            "script_version": C.VERSION,
            "protocol": "inventory -> problem definition -> evidence matrix -> prior-work matrix -> novelty coverage -> feasibility -> conflict/omission audit",
            "search_query": question, "inclusion_criteria": selection_basis["criteria"],
            "scoring": "score=question-token overlap / question-token count（仅用于排序，可复算）",
            "rerun": "python /skills/weekly-skill/scripts/run_all.py",
            "input_hashes": sources,
        },
        "sources": sources,
        "change_records": [
            {"change": "problem_definition", "detail": "五要素定义；缺失要素 null/空并列入 uncertainty"},
            {"change": "evidence_matrix", "detail": "对 %d 条记录抽取 task/method/data/evaluation/conclusion 与定位" % len(rows)},
            {"change": "novelty", "detail": "创新陈述仅与提供材料比对覆盖率；不宣称全球新颖性"},
            {"change": "feasibility", "detail": "逐项核对数据/算力/实验/时间/人员前提；缺失条件标为风险"},
        ],
    }
    result = C.mirror_contract(case, result)
    C.write_json(os.path.join(out, "result.json"), result)
    C.write_json(os.path.join(out, "evidence_matrix.json"), {
        "case_id": result["case_id"], "rows": rows, "prior_work": prior_work,
        "conflicts": conflicts, "missing_fields": result["不确定性"]["missing_fields"]})
    lines = ["# 科研选题与创新性评估报告（实际产物）", "",
             "- case_id: %s" % result["case_id"], "- status: %s" % status,
             "- 研究问题: %s" % (question or "（材料未给出）"),
             "- 文献记录: %d；纳入: %d；冲突: %d；创新陈述: %d" % (
                 len(rows), len(included), len(conflicts), len(claims)),
             "", "## 问题定义", ""]
    for k in ("object", "variables", "baseline", "expected_conclusion", "falsifiable_conditions"):
        lines.append("- %s: %s" % (k, problem_definition.get(k)))
    lines += ["", "## 创新点识别", ""]
    for c in claims:
        lines.append("- [%s] %s -> %s (%s)" % (c["claim_id"], c["statement"],
                                               c["coverage_status"], c["innovation_type"]))
    lines += ["", "## 可行性", ""]
    for p in prerequisites:
        lines.append("- %s: %s (%s)" % (p["dimension"], p["value"], p["status"]))
    lines += ["", "## 冲突证据", ""]
    for c in conflicts:
        lines.append("- %s: %s at %s" % (c["ref_id"], c["stance"], c["evidence_locator"]))
    lines += ["", "## 局限性", ""] + ["- " + x for x in result["不确定性"]["limitations"]]
    with open(os.path.join(out, "evaluation_report.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    trace = [
        {"step": "prep", "status": "ok", "artifact": "result.json", "detail": "input inventoried", "n_sources": len(sources)},
        {"step": "define", "status": "ok" if problem_definition["complete"] else "partial",
         "artifact": "result.json#研究产物.问题定义", "detail": "five-element problem definition"},
        {"step": "evidence", "status": status, "artifact": "evidence_matrix.json",
         "detail": "matrix + prior work + conflicts", "n_records": len(rows)},
        {"step": "assess", "status": status, "artifact": "result.json",
         "detail": "novelty coverage + feasibility + omissions"},
    ]
    C.jsonl_write(os.path.join(out, "trace.jsonl"), trace)
    return result
