#!/usr/bin/env python3
"""按 case.json 的 output_contract 交付结果：把断言/证据真正写进 result.json 根上，
跑 7 项核验，并把「抽取得怎样」和「这个案例能不能用」拆成两个状态。

用法：
  python scripts/answer_contract.py --case /input/case.json --work /app/output --out /app/output
  python scripts/answer_contract.py --case case.json --work out --out out --answers answers.json

设计要点（不做的事）：
  * 不查外部网络，不猜原文；一切证据都回到 work/sources.json 的页面正文做逐字比对。
  * 合同字段一律填**真实内容**（断言是断言、证据是证据），不填文件名、不填 null。
  * 判断类字段（explain/why/summary 之类）必须由 Agent 在 answers.json 里写，
    缺了就记 missing_information + case_status=blocked，绝不臆造。
"""

import argparse
import json
import os
import re
import sys

VERSION = "nanokit/answer/1.0"

# 合同字段 → 由哪个产物填（先按名字精确匹配，再按语义组长匹配）
EXACT = {
    "assertions": "assertions",
    "records": "assertions",
    "claims": "assertions",
    "items": "assertions",
    "assertion": "assertions",
    "nanopublications": "nanopublications",
    "nanopubs": "nanopublications",
    "nanopub": "nanopublications",
    "np": "nanopublications",
    "evidence": "evidence",
    "evidences": "evidence",
    "evidence_index": "evidence",
    "quote": "evidence",
    "quotes": "evidence",
    "check": "check",
    "checks": "check",
    "validation": "check",
    "qc": "check",
    "metrics": "check",
    "review": "review",
    "review_list": "review",
    "unresolved": "review",
    "table": "table",
    "rows": "table",
    "tsv": "table",
    "count": "count",
    "n": "count",
    "assertion_count": "count",
    "n_assertions": "count",
    "total": "count",
    "paper": "paper",
    "title": "paper",
    "authors": "paper",
    "year": "paper",
    "doi": "paper",
    "source": "paper",
    "sources": "sources",
    "pages": "pages",
    "page_count": "pages",
}

# 判断题：必须有人（Agent）作答，脚本不代劳
QUESTION_KEYS = re.compile(
    r"(answer|question|qa|claim_judgement|verdict|judge|explain|why|reason|rationale|"
    r"summary|summarize|conclusion|critique|review_note|comment|assessment)$",
    re.I,
)

STRUCTURAL_SKIP = {"schema", "case_id", "status", "primary_result", "evidence_kind",
                   "uncertainty", "artifacts", "change_log", "contract", "version"}

NUMBER_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?")


# ---------------------------------------------------------------- 小工具

def norm_hard(s):
    """去空白与常见标点差异，便于逐字比对。"""
    if not isinstance(s, str):
        s = "" if s is None else str(s)
    return re.sub(r"[\s\u3000]+", "", s).replace("–", "-").replace("—", "-").lower()


def numbers_in(value):
    out = set()
    for chunk in _walk_strings(value):
        for m in NUMBER_RE.findall(chunk):
            out.add(m.rstrip("%"))
    return out


def _walk_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _walk_strings(v)
    elif isinstance(value, dict):
        for v in value.values():
            yield from _walk_strings(v)


def read_json(path, default=None):
    if not path or not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def read_assertions(path):
    """同时容忍 JSON 数组与 JSONL。"""
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        raw = f.read().strip()
    if not raw:
        return []
    if raw.startswith("{"):
        try:
            doc = json.loads(raw)
        except Exception:
            doc = None
        if isinstance(doc, dict):
            for key in ("assertions", "records", "items"):
                if isinstance(doc.get(key), list):
                    return list(doc[key])
        if isinstance(doc, list):
            return list(doc)
    recs = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("//"):
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if isinstance(obj, dict):
            recs.append(obj)
    return recs


def write_json(path, doc):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load_vocab(work):
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(work, "relation_vocab.json"),
                 os.path.join(here, "..", "references", "relation_vocab.json")):
        doc = read_json(cand, None)
        if isinstance(doc, dict):
            rel = doc.get("relations") or doc
            if isinstance(rel, dict) and rel:
                return rel
    return {}


# ---------------------------------------------------------------- 装配

def contract_keys(contract):
    keys = []
    for spec in (contract or {}):
        if spec in STRUCTURAL_SKIP:
            continue
        keys.append(spec)
    return keys


def kind_of(key):
    low = key.lower()
    if low in EXACT:
        return EXACT[low]
    for token, kind in EXACT.items():
        if len(token) >= 4 and token in low:
            return kind
    return None


def build_bundles(records, sources, check, review_items, metrics, doc):
    """把断言记录整理成合同可能索取的几种形态。"""
    assertions = []
    nanopubs = []
    evidence = []
    rows = []
    for rec in records:
        a = rec.get("assertion") or {}
        ev = rec.get("evidence") or {}
        pv = rec.get("provenance") or {}
        val = rec.get("validation") or {}
        np_id = rec.get("nanopub_id") or ""
        item = {
            "nanopub_id": np_id,
            "statement": a.get("statement"),
            "subject": a.get("subject"),
            "relation": a.get("relation"),
            "object": a.get("object"),
            "polarity": a.get("polarity"),
            "quantifier": a.get("quantifier"),
            "conditions": a.get("conditions"),
            "evidence": {
                "src_id": ev.get("src_id"),
                "quote": ev.get("quote"),
                "directness": ev.get("directness"),
                "page": pv.get("page"),
                "section": pv.get("section"),
            },
            "provenance": pv,
            "confidence": rec.get("confidence"),
            "validation": val,
        }
        assertions.append(item)
        nanopubs.append({
            "nanopub_id": np_id,
            "assertion": a,
            "evidence": ev,
            "provenance": pv,
            "validation": val,
        })
        evidence.append({
            "nanopub_id": np_id,
            "src_id": ev.get("src_id"),
            "page": pv.get("page"),
            "section": pv.get("section"),
            "quote": ev.get("quote"),
            "char_start": ev.get("char_start"),
            "char_end": ev.get("char_end"),
            "directness": ev.get("directness"),
            "verified": bool(val.get("evidence_verified")),
        })
        rows.append({
            "nanopub_id": np_id,
            "src_id": ev.get("src_id"),
            "page": pv.get("page"),
            "section": pv.get("section"),
            "subject": a.get("subject"),
            "relation": a.get("relation"),
            "object": a.get("object"),
            "statement": a.get("statement"),
            "quote": ev.get("quote"),
            "validation": val.get("status"),
        })
    paper = {
        "title": (doc.get("paper_title") if isinstance(doc, dict) else None),
        "authors": (doc.get("authors") if isinstance(doc, dict) else None),
        "year": (doc.get("year") if isinstance(doc, dict) else None),
        "doi": (doc.get("doi") if isinstance(doc, dict) else None),
    }
    pages = []
    for src in (sources or {}).values():
        pages.append({"page": src.get("page"), "section": src.get("section"),
                      "kind": src.get("kind"), "chars": src.get("chars")})
    pages.sort(key=lambda p: (p.get("page") or 0))
    return {
        "assertions": assertions,
        "nanopublications": nanopubs,
        "evidence": evidence,
        "check": metrics,
        "review": {"status": None, "items": review_items},
        "table": rows,
        "count": len(assertions),
        "paper": paper,
        "sources": sorted(sources.keys()) if isinstance(sources, dict) else [],
        "pages": pages,
    }


# ---------------------------------------------------------------- 核验

def verify(records, bundles, sources, vocab, contract, answers, extraction_status):
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "status": "pass" if ok else "fail",
                       "detail": detail})

    # 0 有没有东西可交付（空的断言列表不能算"全部通过"）
    add("assertions_present", bool(bundles["assertions"]),
        f"{len(bundles['assertions'])} 条断言" if bundles["assertions"]
        else "没有任何断言记录：先跑 nanoextract.py 与 nanoassemble.py")

    # 1 断言必填字段
    missing = []
    for i, a in enumerate(bundles["assertions"]):
        blank = [k for k in ("statement", "subject", "relation", "object")
                 if not str(a.get(k) or "").strip()]
        if blank:
            missing.append({"index": i, "nanopub_id": a.get("nanopub_id"), "missing": blank})
    add("required_fields_present", not missing,
        f"{len(missing)} 条断言缺必填字段" if missing else f"{len(bundles['assertions'])} 条断言字段齐备",
        )
    checks[-1]["missing"] = missing[:20]

    # 2 合同覆盖
    unanswered = []
    for key in contract_keys(contract):
        if key in answers:
            continue
        unanswered.append(key)
    add("contract_coverage", not unanswered,
        "未交付：" + ", ".join(unanswered) if unanswered else
        f"{len(contract_keys(contract))} 个合同字段全部有内容")
    checks[-1]["unanswered"] = unanswered

    # 3 证据逐字
    bad_quote = []
    for ev in bundles["evidence"]:
        src = (sources or {}).get(ev.get("src_id"))
        if not src:
            bad_quote.append({"nanopub_id": ev.get("nanopub_id"), "reason": "src_id 不在 sources.json"})
            continue
        needle = norm_hard(ev.get("quote"))
        if not needle:
            bad_quote.append({"nanopub_id": ev.get("nanopub_id"), "reason": "quote 为空"})
        elif needle not in norm_hard(src.get("text", "")):
            bad_quote.append({"nanopub_id": ev.get("nanopub_id"), "reason": "quote 在原文中找不到"})
    add("quote_verbatim", not bad_quote,
        f"{len(bad_quote)} 条证据无法逐字回查" if bad_quote else
        f"{len(bundles['evidence'])} 条证据全部可回原文逐字核对")
    checks[-1]["failed_quotes"] = bad_quote[:20]

    # 4 断言里的数字必须在证据里
    untraceable = []
    for a in bundles["assertions"]:
        stmt_nums = numbers_in(a.get("statement"))
        if not stmt_nums:
            continue
        quote_nums = numbers_in((a.get("evidence") or {}).get("quote"))
        lost = sorted(stmt_nums - quote_nums)
        if lost:
            untraceable.append({"nanopub_id": a.get("nanopub_id"), "numbers": lost})
    add("number_traceable", not untraceable,
        f"{len(untraceable)} 条断言的数字不在证据里" if untraceable else "断言中的数字均出现在证据片段中")
    checks[-1]["untraceable"] = untraceable[:20]

    # 5 关系在受控词表
    out_of_vocab = []
    if vocab:
        for a in bundles["assertions"]:
            rel = str(a.get("relation") or "")
            if rel and rel not in vocab:
                out_of_vocab.append({"nanopub_id": a.get("nanopub_id"), "relation": rel})
    add("relation_in_vocab", not out_of_vocab,
        f"{len(out_of_vocab)} 条断言用了词表外的关系" if out_of_vocab else
        ("关系全部在受控词表内" if vocab else "未提供词表，跳过"))
    checks[-1]["out_of_vocab"] = out_of_vocab[:20]

    # 6 来源元数据
    incomplete_prov = []
    for a in bundles["assertions"]:
        pv = a.get("provenance") or {}
        need = [k for k in ("page", "source_sha256") if not pv.get(k)]
        if not (pv.get("paper_title") or (a.get("evidence") or {}).get("src_id")):
            need.append("paper_or_src")
        if need:
            incomplete_prov.append({"nanopub_id": a.get("nanopub_id"), "missing": need})
    add("provenance_complete", not incomplete_prov,
        f"{len(incomplete_prov)} 条断言来源元数据不全" if incomplete_prov else
        "每条断言都能追溯到页/来源指纹")
    checks[-1]["incomplete"] = incomplete_prov[:20]

    # 7 问题已声明
    invalid = [a.get("nanopub_id") for a in bundles["assertions"]
               if (a.get("validation") or {}).get("status") not in (None, "ok", "pass")]
    declared = {r.get("nanopub_id") for r in bundles["review"]["items"]}
    undeclared = [n for n in invalid if n not in declared]
    add("missing_declared", not undeclared,
        f"{len(undeclared)} 条有问题的断言没有进入待复核清单" if undeclared else
        (f"{len(invalid)} 条问题断言都已在 review 中列出" if invalid else "没有需要声明的缺失项"))
    checks[-1]["undeclared"] = undeclared[:20]

    hard = {"assertions_present", "required_fields_present", "contract_coverage",
            "quote_verbatim", "relation_in_vocab", "provenance_complete"}
    failed_hard = [c["check"] for c in checks if c["status"] == "fail" and c["check"] in hard]
    failed_any = [c["check"] for c in checks if c["status"] == "fail"]
    if extraction_status == "failed":
        case_status = "failed"
    elif failed_hard:
        case_status = "blocked" if "contract_coverage" in failed_hard else "incomplete"
    elif failed_any or extraction_status == "partial":
        case_status = "incomplete"
    else:
        case_status = "complete"
    return checks, case_status, failed_any


# ---------------------------------------------------------------- 主流程

def main(argv=None):
    ap = argparse.ArgumentParser(description="按 output_contract 交付断言与证据，并跑 7 项核验")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/work", help="含 sources.json 的工作目录")
    ap.add_argument("--out", default="/app/output", help="nanoassemble.py 的输出目录（就地更新 result.json）")
    ap.add_argument("--answers", default=None, help="Agent 写的判断类字段答案")
    ap.add_argument("--json", action="store_true", help="只打印一行 JSON 摘要")
    args, _unknown = ap.parse_known_args(argv)

    import paperkit as pk  # 同目录

    _case, ctx = pk.load_case(args.case)
    contract = ctx.get("contract") if isinstance(ctx.get("contract"), dict) else {}
    work = args.work
    out = args.out

    sources_doc = read_json(os.path.join(work, "sources.json"), {}) or {}
    sources = {s.get("src_id"): s for s in (sources_doc.get("sources") or [])
               if isinstance(s, dict)}
    records = read_assertions(os.path.join(out, "assertions.jsonl"))
    if not records:
        records = read_assertions(os.path.join(out, "assertions.json"))
    check = read_json(os.path.join(out, "check.json"), {}) or {}
    metrics = check.get("metrics") or {}
    extraction_status = str(check.get("status") or
                            ("ok" if records else "failed"))
    review_items = check.get("unresolved") or []
    answers_doc = read_json(args.answers, {}) if args.answers else None
    answers_doc = answers_doc or {}
    agent_answers = answers_doc.get("answers") if isinstance(answers_doc, dict) else None
    agent_answers = agent_answers if isinstance(agent_answers, dict) else {}

    bundles = build_bundles(records, sources, check, review_items, metrics, sources_doc)
    vocab = load_vocab(work)

    # 合同字段 → 真实内容
    delivered = {}
    unmapped = []
    for key in contract_keys(contract):
        kind = kind_of(key)
        if kind and kind in bundles:
            delivered[key] = bundles[kind]
        elif key in agent_answers:
            delivered[key] = agent_answers[key]
        elif QUESTION_KEYS.search(key):
            continue  # 交给下面的缺答处理
        else:
            unmapped.append(key)

    # 判断题缺答 → 声明缺失
    uncertainties = []
    missing_answers = []
    for key in contract_keys(contract):
        if key in delivered:
            continue
        if QUESTION_KEYS.search(key) or key in unmapped:
            reason = ("question_not_answered" if QUESTION_KEYS.search(key)
                      else "no_artifact_maps_to_field")
            missing_answers.append({"field": key, "reason": reason})
    for item in missing_answers:
        uncertainties.append({
            "item": f"合同字段 `{item['field']}` 未给出答案",
            "reason": item["reason"],
            "impact": "该字段需要人或 Agent 依据证据作答；本脚本拒绝以猜测填充",
        })
    if unmapped:
        uncertainties.append({"item": "无产物可映射的合同字段：" + ", ".join(unmapped),
                              "impact": "已保留在 answers 缺失清单里，请人工补"})

    checks, case_status, failed_any = verify(records, bundles, sources, vocab,
                                             contract, delivered, extraction_status)

    primary = dict(bundles["assertions"] and {"assertions": bundles["assertions"]} or {})
    primary.update({
        "assertion_count": len(bundles["assertions"]),
        "extraction_status": extraction_status,
        "case_status": case_status,
        "verification": checks,
        "check": metrics,
        "sources_index": bundles["pages"],
    })

    uncertainty = list(uncertainties)
    for u in (read_json(os.path.join(out, "result.json"), {}) or {}).get("uncertainty") or []:
        if isinstance(u, dict) and u.get("item") not in {x.get("item") for x in uncertainty}:
            uncertainty.append(u)
    if extraction_status == "failed":
        uncertainty.append({"item": "抽取得彻底失败：本轮没有可用断言",
                            "impact": "见 check.json 的 unresolved 与 sources 摘要"})

    evidence = [{"nanopub_id": e["nanopub_id"], "page": e["page"],
                 "src_id": e["src_id"], "verified": e["verified"]}
                for e in bundles["evidence"][:200]]

    result = {
        "schema": VERSION,
        "case_id": ctx.get("case_id") or "case",
        "status": extraction_status,
        "extraction_status": extraction_status,
        "case_status": case_status,
        "primary_result": primary,
        "verification": checks,
        "verification_summary": {
            "checks": len(checks),
            "passed": sum(1 for c in checks if c["status"] == "pass"),
            "failed": failed_any,
        },
        "evidence": evidence,
        "uncertainty": uncertainty,
        "missing_information": missing_answers,
        "artifacts": _artifact_list(out),
        "contract_fields": sorted(delivered.keys()),
    }
    # 合同字段在根上镜像一份，评审核对时不必展开 primary_result
    for key, value in delivered.items():
        if key in ("status", "case_id", "schema", "primary_result"):
            continue
        result[key] = value

    write_json(os.path.join(out, "result.json"), result)
    write_json(os.path.join(out, "verification.json"), {
        "schema": VERSION,
        "case_id": result["case_id"],
        "extraction_status": extraction_status,
        "case_status": case_status,
        "checks": checks,
        "missing_information": missing_answers,
    })

    summary = {
        "schema": VERSION,
        "case_id": result["case_id"],
        "extraction_status": extraction_status,
        "case_status": case_status,
        "assertions": len(bundles["assertions"]),
        "contract_fields": len(delivered),
        "checks_passed": result["verification_summary"]["passed"],
        "checks_total": len(checks),
        "failed_checks": failed_any,
        "missing_information": [m["field"] for m in missing_answers],
    }
    print(json.dumps(summary, ensure_ascii=True))
    return 0 if case_status in ("complete", "incomplete") else 2


def _artifact_list(out):
    keep = ("assertions.jsonl", "assertions.tsv", "nanopublications.md",
            "check.json", "review.md", "verification.json")
    found = []
    for name in keep:
        path = os.path.join(out, name)
        if os.path.exists(path):
            found.append({"path": name, "bytes": os.path.getsize(path)})
    return found


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    sys.exit(main())
