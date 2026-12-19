#!/usr/bin/env python3
"""clean_forensics.py —— 存储/编码故障的**取证式**检测（确定性，检测本身绝不改数据）。

三条原则（对应题面「不得静默修复」「每条故障必须带证据」）
----------------------------------------------------------
1. **证据优先**：每条故障都带 `line`（1 起算的行号）+ `byte_offset` + `evidence_hex`
   （原始字节）+ `evidence_repr`（字符上下文）。没有证据的猜测不写进 findings，
   只写进 `uncertain`。
2. **检测 ≠ 修复**：`detect()` 是只读的。修复必须由 `decisions.json` 显式声明
   （`repairs`），由 `clean_assemble.py` 落进 `change_log.json`（rule_id=R11，
   带 inverse 可回退）。未声明的故障保持原样，只报告。
3. **不敢判断就说不确定**：结构性故障（引号不配对、行被截断、非法字节）无法从
   文本无损恢复，标 `repairable=false` + `uncertain=true`，绝不"顺手修好"。

检测项
------
bom_utf8 / bom_utf16le / bom_utf16be   文件头 BOM
invalid_utf8_bytes                     无法按 UTF-8 解码的字节（混编码的主要信号）
encoding_mismatch_declared             声明编码与实际字节不符
mixed_encoding                         同一份数据里既有合法 UTF-8 非 ASCII 又有非法字节
codec_guess                            整份字节按 cp1252/latin-1 能解（说明可能不是 UTF-8）
decode_replacement                     文本里出现 U+FFFD（解码已经丢过信息）
mojibake                               UTF-8 被当 cp1252/latin-1 读（`Î¼` → `µ`）
mojibake_gbk                           同上的 GBK 变体（`锛`/`銆`/`鈥` 等），只报告不猜
control_char                           NUL 等控制字符
line_ending_mixed / line_ending_crlf   行尾混乱 / 纯 CRLF
csv_quote_unbalanced                   某行引号数为奇数（行式解析器无法处理）
truncated_row                          字段数少于表头
field_count_mismatch                   字段数多于表头
delimiter_semicolon / delimiter_ambiguous  分隔符可疑
header_duplicate_field / header_empty_field
missing_final_newline                  末行缺行尾
empty_file                             空输入
"""

from __future__ import annotations

import os
import re
import sys
import unicodedata

# 与解析器共用同一套 CSV 记录切分（RFC4180）。取证若用另一套规则，
# 就会出现"解析器认为是 1 条记录、取证认为是 2 行"的错位（V11 的幽灵行就是这么来的）。
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clean_kit as K  # noqa: E402

SEVERITY_ORDER = {"high": 3, "medium": 2, "low": 1, "info": 0}

# GBK/GB18030 侧被当 UTF-8 读时出现的典型"乱码汉字"，只用来**提示**，不自动替换
GBK_MOJIBAKE_MARKERS = "锛銆鈥锟閿鐨涓鏄鍜闂杩涓鏂囦"

MOJIBAKE_HINT = re.compile(r"[^\x00-\x7f]{2,}")


# ---------------------------------------------------------------- 基础工具


def _hex(b: bytes, limit: int = 48) -> str:
    """原始字节的十六进制（空格分隔），超长截断。"""
    return b[:limit].hex(" ") if b else ""


def _repr(s: str, limit: int = 60) -> str:
    """字符上下文的可读形式：可见字符照原样（`Î¼` 就是 `Î¼`），
    只把 \\r \\n \\t 与控制字符转义成 `\\xNN`，BOM 写成 `\\ufeff`。"""
    if len(s) > limit:
        s = s[:limit] + "…"
    out = []
    for ch in s:
        if ch in "\r\n\t" or ord(ch) < 0x20:
            out.append(ch.encode("unicode_escape").decode("ascii"))
        elif ch == "\ufeff":
            out.append("\\ufeff")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def split_lines(raw: bytes):
    """按 CRLF / CR / LF 切行，保留每行的原始字节、行长与行尾类型。

    byte_offset 是该行首字节在文件中的绝对偏移，供证据引用。
    """
    lines = []
    i, n, ln = 0, len(raw), 0
    while i < n:
        start = i
        while i < n and raw[i] not in (0x0A, 0x0D):
            i += 1
        body = raw[start:i]
        eol = "NONE"
        if i < n:
            if raw[i] == 0x0D and i + 1 < n and raw[i + 1] == 0x0A:
                eol, i = "CRLF", i + 2
            elif raw[i] == 0x0D:
                eol, i = "CR", i + 1
            else:
                eol, i = "LF", i + 1
        ln += 1
        lines.append({"line": ln, "body": body, "eol": eol, "byte_offset": start})
    return lines


def _recover_mojibake(run: str):
    """判断一段非 ASCII 文本是不是「UTF-8 字节被按单字节编码读」的产物。

    做法：把这段文本按 cp1252 / latin-1 编回字节，再按 UTF-8 严格解码；
    能解出且与原串不同 → 说明原串确实是 UTF-8 字节被错读的产物。
    这是可验证的判定，不是模式匹配 guessing。
    """
    for enc in ("cp1252", "latin-1"):
        try:
            b = run.encode(enc)
        except UnicodeEncodeError:
            continue
        try:
            t = b.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if t and t != run and not any("\ud800" <= c <= "\udfff" for c in t):
            return enc, t
    return None, None


def _delimiter(header_line: str) -> str:
    return "\t" if header_line.count("\t") > header_line.count(",") else ","


def _split_cells(line: str, delim: str):
    cells, cur, q = [], [], False
    for ch in line:
        if ch == '"':
            q = not q
        elif ch == delim and not q:
            cells.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    cells.append("".join(cur))
    return cells


# ---------------------------------------------------------------- 主检测


def detect(raw: bytes, source: str = "", declared_encoding: str = None) -> dict:
    """对一份原始字节做取证。返回结构与 findings 列表（每条带证据）。"""
    findings = []
    uncertain = []

    def add(kind, severity, detail, line=None, byte_offset=None, evidence=b"",
            evidence_text="", repairable=None, repair=None, confidence="high"):
        # repairable 默认由「有没有明确的修复协议」推出：没有 repair 就不可能执行修复。
        # 这样不会出现"声明可修、实现不可达"的自相矛盾（V4 的根因）。
        if repairable is None:
            repairable = bool(repair)
        rec = {
            "id": f"F{len(findings) + 1:02d}",
            "kind": kind,
            "severity": severity,
            "source": source,
            "line": line,
            "byte_offset": byte_offset,
            "evidence_hex": _hex(evidence),
            "evidence_repr": _repr(evidence_text) if evidence_text else "",
            "detail": detail,
            "repairable": bool(repairable),
            "repair": repair,
            "confidence": confidence,
            "uncertain": not repairable and kind in (
                "csv_quote_unbalanced", "truncated_row", "field_count_mismatch",
                "invalid_utf8_bytes", "decode_replacement", "mixed_encoding",
                "mojibake_gbk"),
            "repaired": False,
            "rule_id": "R11",
        }
        findings.append(rec)
        return rec

    out = {
        "source": source,
        "byte_length": len(raw),
        "declared_encoding": declared_encoding,
        "detected_encoding": None,
        "line_count": 0,
        "eol_counts": {},
        "findings": findings,
        "uncertain": uncertain,
        "clean": True,
    }

    if not raw:
        add("empty_file", "high", "输入为空：没有任何字节可检测", line=None, byte_offset=0,
            evidence=b"", evidence_text="")
        out["clean"] = False
        return out

    utf16_bom = raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff")
    utf16_text = None
    audit_raw = raw
    if utf16_bom:
        try:
            utf16_text = raw.decode("utf-16")
            # UTF-16 的 BOM 与代码单元交错产生的 NUL 是容器层，不是数据里的控制字符。
            # 统一转成 UTF-8 代理字节后，后续“解码后审计”沿用同一套行号/CSV 规则。
            audit_raw = utf16_text.encode("utf-8")
            out["detected_encoding"] = "utf-16-le" if raw.startswith(b"\xff\xfe") else "utf-16-be"
            out["audit_basis"] = "utf-16-decoded"
        except UnicodeDecodeError:
            utf16_text = None

    # ---------- BOM
    bom = None
    if raw.startswith(b"\xef\xbb\xbf"):
        bom = ("bom_utf8", 3, "UTF-8 BOM (EF BB BF)")
    elif raw.startswith(b"\xff\xfe"):
        bom = ("bom_utf16le", 2, "UTF-16 LE BOM (FF FE)")
    elif raw.startswith(b"\xfe\xff"):
        bom = ("bom_utf16be", 2, "UTF-16 BE BOM (FE FF)")
    if bom:
        bom_detail = (f"文件头有 {bom[2]}：存储层故障。多数解析器会把它并入首列名，"
                      "使第一列无法映射")
        if utf16_bom and utf16_text is not None:
            bom_detail += "；本包先按 UTF-16 解码再做解码后审计，不把 NUL 误报成控制字符"
        else:
            bom_detail += "（本包用 utf-8-sig 读入后不致污染，但故障仍按原样记录，不静默丢弃）"
        add(bom[0], "high", bom_detail,
            line=1, byte_offset=0, evidence=raw[:bom[1]],
            evidence_text="\\ufeff" if utf16_bom else raw[:bom[1]].decode("utf-8", "replace"),
            repairable=True, repair={"op": "strip_bom", "to": ""})

    # ---------- 真编码判定
    text_strict = None
    if utf16_bom and utf16_text is not None:
        text_strict = utf16_text
        if declared_encoding and not str(declared_encoding).lower().replace("_", "-").startswith("utf-16"):
            add("encoding_mismatch_declared", "high",
                f"case.json 声明编码 {declared_encoding}，但原始字节是 UTF-16（带 BOM）；"
                "按 UTF-16 解码后审计",
                line=None, byte_offset=0, evidence=raw[:16])
    else:
        try:
            text_strict = raw.decode("utf-8-sig")
            out["detected_encoding"] = "utf-8"
        except UnicodeDecodeError as e:
            out["detected_encoding"] = None
            before = raw[:e.start]
            # 行号要把 CR、LF、CRLF 都算进去：只数 \n 会把混了 CR 的文件数错行
            line_no = (before.count(b"\n") + before.count(b"\r")
                       - before.count(b"\r\n")) + 1
            add("invalid_utf8_bytes", "high",
                f"偏移 {e.start} 处字节不是合法 UTF-8（{e.reason}）：文件不是纯 UTF-8，"
                "或混入了其它编码的片段",
                line=line_no, byte_offset=e.start,
                evidence=raw[max(0, e.start - 4):e.start + 8],
                evidence_text=raw[max(0, e.start - 4):e.start + 8].decode("utf-8", "replace"))
            for enc in ("cp1252", "gb18030", "latin-1"):
                try:
                    raw.decode(enc)
                except UnicodeDecodeError:
                    continue
                out["detected_encoding"] = f"{enc} (猜测)"
                add("codec_guess", "medium",
                    f"整份字节按 {enc} 可完整解码：可能原本就是 {enc}，也可能是 UTF-8 被错读",
                    line=None, byte_offset=0, evidence=raw[:16],
                    evidence_text=raw[:16].decode(enc, "replace"), confidence="medium")
                break
            if declared_encoding:
                add("encoding_mismatch_declared", "high",
                    f"case.json 声明编码 {declared_encoding}，但字节不满足该编码（先按 UTF-8 试解失败）",
                    line=None, byte_offset=0, evidence=raw[:16])

    if declared_encoding and text_strict is not None and not utf16_bom:
        norm = declared_encoding.lower().replace("_", "-")
        if norm not in ("utf-8", "utf8", "utf-8-sig"):
            try:
                raw.decode(declared_encoding)
            except Exception:
                add("encoding_mismatch_declared", "high",
                    f"声明编码 {declared_encoding} 无法解码这份字节；实际可按 UTF-8 解",
                    line=None, byte_offset=0, evidence=raw[:16])

    if text_strict is None:
        text = audit_raw.decode("utf-8-sig", errors="replace")
    else:
        text = text_strict

    lines = split_lines(audit_raw)
    out["line_count"] = len(lines)
    if utf16_bom and utf16_text is not None:
        out["note"] = ("输入是 UTF-16 BOM：先按 UTF-16 解码，再在解码文本上做审计；"
                       "行号与字符证据对应解码文本，BOM 仍作为输入存储故障记录")

    # ---------- 行尾
    eol_counts = {}
    for ln in lines:
        eol_counts[ln["eol"]] = eol_counts.get(ln["eol"], 0) + 1
    out["eol_counts"] = eol_counts
    kinds = [k for k in eol_counts if k != "NONE"]
    if len(kinds) > 1:
        minority = min(kinds, key=lambda k: eol_counts[k])
        rows = [ln["line"] for ln in lines if ln["eol"] == minority]
        eol_bytes = {"CRLF": b"\r\n", "CR": b"\r", "LF": b"\n"}.get(minority, b"")
        add("line_ending_mixed", "medium",
            f"行尾不统一：{eol_counts}；{minority}（{eol_bytes!r}）出现在第 {rows[:6]} 行"
            f"{' 等' if len(rows) > 6 else ''}",
            line=rows[0] if rows else None,
            byte_offset=(lines[rows[0] - 1]["byte_offset"]
                         + len(lines[rows[0] - 1]["body"])) if rows else None,
            evidence=eol_bytes, evidence_text=minority,
            repairable=True, repair={"op": "normalize_eol", "to": "LF"})
    elif kinds == ["CRLF"]:
        add("line_ending_crlf", "low",
            f"全文 CRLF（{eol_counts.get('CRLF')} 行）：跨平台后处理前建议统一为 LF",
            line=1, byte_offset=None, evidence=b"\r\n", evidence_text="\\r\\n",
            repairable=True, repair={"op": "normalize_eol", "to": "LF"})

    if audit_raw and audit_raw[-1:] not in (b"\n", b"\r"):
        last = lines[-1]
        add("missing_final_newline", "info",
            f"末行（第 {last['line']} 行）没有行尾符：某些解析器会丢最后一行",
            line=last["line"], byte_offset=last["byte_offset"],
            evidence=last["body"][-12:], evidence_text=last["body"][-12:].decode("utf-8", "replace"),
            repairable=True, repair={"op": "append_newline", "to": "\\n"})

    # ---------- 逐行：控制字符 / 非法字节 / mojibake / 引号
    has_utf8_nonascii = False
    has_invalid = any(f["kind"] == "invalid_utf8_bytes" for f in findings)
    header_cells = None
    delim = ","

    for ln in lines:
        body = ln["body"]
        no = ln["line"]
        line_text = body.decode("utf-8", "replace")

        # 控制字符（NUL 等）：可**逐单元格**修复 —— repair 里给出待删除的字符本身，
        # 让 assemble 能在该行的规范字段里定位并删除它（V4：原来是 repairable=True 却没有 from，
        # 结构上永远执行不了）。
        for idx, byte in enumerate(body):
            if byte < 0x20 and byte not in (0x09,):
                ch = bytes([byte]).decode("utf-8", "replace")
                add("control_char", "high",
                    f"第 {no} 行第 {idx} 个字节是控制字符 0x{byte:02x}：存储层故障，"
                    "会让该单元格内容被下游工具截断或报错",
                    line=no, byte_offset=ln["byte_offset"] + idx,
                    evidence=body[idx:idx + 1],
                    evidence_text=f"0x{byte:02x}",
                    repair={"op": "strip_control", "from": ch, "to": ""})
                break

        # 解码已丢信息
        if "\ufffd" in line_text:
            pos = line_text.index("\ufffd")
            add("decode_replacement", "high",
                f"第 {no} 行出现替换字符 U+FFFD（位于字符 {pos}）：解码时已有字节被丢弃，"
                "原值无法从文本恢复，必须回原始字节 + 正确编码重解",
                line=no, byte_offset=ln["byte_offset"],
                evidence=body[max(0, pos):pos + 8],
                evidence_text=line_text[max(0, pos - 4):pos + 12])

        # mojibake
        for m in MOJIBAKE_HINT.finditer(line_text):
            run = m.group(0)
            if "\ufffd" in run:
                continue
            has_utf8_nonascii = True
            enc, fixed = _recover_mojibake(run)
            if fixed:
                add("mojibake", "high",
                    f"第 {no} 行 {m.start()}–{m.end()} 处的 {_repr(run)} 是 UTF-8 字节被按 "
                    f"{enc} 读的结果；还原为 {_repr(fixed)}（协议：{run!r} → {fixed!r}）",
                    line=no, byte_offset=ln["byte_offset"] + m.start(),
                    evidence=body[m.start():m.end()],
                    evidence_text=run,
                    repairable=True,
                    repair={"op": "replace_text", "from": run, "to": fixed})
                continue
            markers = [c for c in run if c in GBK_MOJIBAKE_MARKERS]
            if markers:
                add("mojibake_gbk", "medium",
                    f"第 {no} 行 {_repr(run)} 含 GBK 侧乱码特征字 {markers[:4]}："
                    "疑似 UTF-8 被按 GBK 读；不自动替换（可能是有意的外文/术语），"
                    "需对照原文确认",
                    line=no, byte_offset=ln["byte_offset"] + m.start(),
                    evidence=body[m.start():m.end()],
                    evidence_text=run, confidence="medium")
                uncertain.append(f"第 {no} 行 {_repr(run)}：疑似 GBK 乱码但未自动还原")
            elif any(ord(c) > 0x7F for c in run):
                has_utf8_nonascii = True

    # ---------- CSV 结构（**按逻辑记录**核，不按物理行核）
    # V11：`"line one\nline two"` 是一条合法记录（RFC4180），按行核会把它误判成
    # 「引号不配对 + 截断行」，解析侧还会多造一条幽灵记录。这里与解析器共用同一套记录切分。
    phys = [(ln["line"], ln["body"].decode("utf-8", "replace")) for ln in lines]
    byte_at = {ln["line"]: ln["byte_offset"] for ln in lines}
    recs = K.scan_csv_records(phys)
    header_cells = None
    delim = ","
    if recs:
        head = recs[0]
        head_text = head["text"]
        delim = K.csv_delimiter(head_text)
        header_cells = K.split_csv_cells(head_text, delim)
        head_ln = lines[head["start_line"] - 1]["body"]
        if head_text.count(";") > max(head_text.count(","), head_text.count("\t")):
            add("delimiter_semicolon", "medium",
                f"表头是分号分隔（';' {head_text.count(';')} 个，',' "
                f"{head_text.count(',')} 个）：解析器已按分号读取，交付 CSV 统一为逗号；"
                "原始分隔符作为格式/存储取证记录",
                line=head["start_line"], byte_offset=byte_at.get(head["start_line"], 0),
                evidence=head_ln[:40], evidence_text=head_text[:40])
        dup = [c for c in header_cells if header_cells.count(c) > 1]
        if dup:
            add("header_duplicate_field", "medium",
                f"表头有重复列名 {sorted(set(dup))}：后一列会覆盖前一列",
                line=head["start_line"], byte_offset=byte_at.get(head["start_line"], 0),
                evidence=head_ln[:60], evidence_text=head_text[:60])
        if any(not str(c).strip() for c in header_cells):
            add("header_empty_field", "medium",
                "表头存在空列名：该列无法映射，值会被丢弃或错位",
                line=head["start_line"], byte_offset=byte_at.get(head["start_line"], 0),
                evidence=head_ln[:60], evidence_text=head_text[:60])

    for rec in recs[1:]:
        no = rec["start_line"]
        body = lines[no - 1]["body"]
        text = rec["text"]
        if rec["unterminated"]:
            span = len(rec["lines"])
            add("csv_quote_unbalanced", "high",
                f"从第 {no} 行开始的记录引号未闭合（引号数为奇数），一直延续到第 "
                f"{rec['end_line']} 行仍未闭合（共 {span} 个物理行）：按 RFC4180 这些行是"
                "同一条记录的一个字段；不冒充行边界、不拆出幽灵行，"
                "该记录按字段数不足/超出来处理",
                line=no, byte_offset=byte_at.get(no, 0),
                evidence=body[:80], evidence_text=text[:80])
        cells = K.split_csv_cells(text, delim)
        if len(cells) < len(header_cells):
            add("truncated_row", "high",
                f"第 {no} 行起的记录只有 {len(cells)} 个字段（表头 {len(header_cells)} 个）："
                f"记录被截断，缺的列（{header_cells[len(cells):]}）不填补",
                line=no, byte_offset=byte_at.get(no, 0),
                evidence=body[-40:], evidence_text=text[-60:])
        elif len(cells) > len(header_cells):
            add("field_count_mismatch", "medium",
                f"第 {no} 行起的记录有 {len(cells)} 个字段（表头 {len(header_cells)} 个）："
                "多出的字段可能来自未转义的分隔符",
                line=no, byte_offset=byte_at.get(no, 0),
                evidence=body[:80], evidence_text=text[:80])

    # ---------- 混编码总结论
    if has_invalid and has_utf8_nonascii:
        add("mixed_encoding", "high",
            "同一份数据里既有合法 UTF-8 非 ASCII 文本，又有无法按 UTF-8 解码的字节："
            "典型的混合编码存储故障（多来源拼接 / 二次转码）",
            line=None, byte_offset=0, evidence=raw[:16])

    out["clean"] = not findings
    out["summary"] = summarize(findings)
    return out


def summarize(findings) -> dict:
    by_kind = {}
    for f in findings:
        by_kind[f["kind"]] = by_kind.get(f["kind"], 0) + 1
    by_sev = {}
    for f in findings:
        by_sev[f["severity"]] = by_sev.get(f["severity"], 0) + 1
    return {
        "total": len(findings),
        "by_kind": by_kind,
        "by_severity": by_sev,
        "repairable": sum(1 for f in findings if f["repairable"]),
        "uncertain": sum(1 for f in findings if f["uncertain"]),
    }


def format_evidence(f) -> str:
    """一行式证据串：行号 + 原始字节 + 字符上下文。"""
    parts = []
    if f.get("line"):
        parts.append(f"L{f['line']}")
    if f.get("byte_offset") is not None:
        parts.append(f"@{f['byte_offset']}")
    if f.get("evidence_hex"):
        parts.append(f"bytes[{f['evidence_hex']}]")
    if f.get("evidence_repr"):
        parts.append(f"text={f['evidence_repr']}")
    return " ".join(parts) if parts else "(无证据)"
