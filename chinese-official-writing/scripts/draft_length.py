#!/usr/bin/env python3
"""Measure draft length before substantive review."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import re
import sys
from pathlib import Path

# Resolve the packaged sibling module even when the host enables safe-path mode.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _cli_errors import (  # noqa: E402
    MAX_JSON_INPUT_BYTES,
    check_text_length,
    decode_utf8_stdin_bytes,
    format_cli_error,
    read_limited_bytes,
)
from material_diff import audit_material
from prose_lint import (
    InputReadError,
    body_lines,
    printable,
    read_text,
    scan,
    scan_docx_public_aux_parts,
    unique_findings,
)

TRIAL_NOTICE = "文后提示：本稿为拟生成稿件。"
COUNT_SCOPES = ("auto", "full")

# Unicode 17.0 assigned CJK unified/compatibility ideographs plus ideographic zero.
# Pin the repertoire rather than depending on the host Python Unicode database.
# Sources: https://www.unicode.org/Public/17.0.0/ucd/PropList.txt
#          https://www.unicode.org/Public/17.0.0/ucd/UnicodeData.txt
CJK_IDEOGRAPHS = re.compile(
    r"[\u3007\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufa6d\ufa70-\ufad9"
    r"\U00020000-\U0002a6df\U0002a700-\U0002b81d\U0002b820-\U0002cead"
    r"\U0002ceb0-\U0002ebe0\U0002ebf0-\U0002ee5d\U0002f800-\U0002fa1d"
    r"\U00030000-\U0003134a\U00031350-\U00033479]"
)


def _is_md_table_sep(line: str) -> bool:
    s = line.strip()
    if "|" not in s:
        return False
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    cells = s.split("|")
    return len(cells) >= 2 and all(
        (c := cell.strip().strip(":")) != "" and set(c) == {"-"} for cell in cells
    )


_MD_BOLD_RE = re.compile(r"(?<!\*)\*\*([^*\n]+?)\*\*(?!\*)")
_MD_BR_RE = re.compile(r"(?i)<br\s*/?>")


_BOLD_CONJ_FIXED_2CHAR = frozenset({
    "和解", "和谐", "和平", "合同", "合计", "合并", "合作", "合理", "合规", "合法", "合格", "合适", "和气", "和谈", "和顺",
    "同事", "同行", "同意", "同步", "同时", "同等", "同级", "同类", "同学", "同志", "同胞", "同仁", "同乡", "同心", "同向",
    "及时", "及早", "及格", "及其", "与会", "与其", "或者", "或许", "跟着", "跟踪",
})
_COMPOUND_SURNAMES = (
    "欧阳|司马|诸葛|上官|皇甫|端木|慕容|公孙|夏侯|东方|尉迟|长孙|司徒|司空|令狐|宇文|南宫|闻人|百里|呼延"
)
_REDACT_CONJ_SURNAME_RE = re.compile(rf"^[与和及或同跟](?:{_COMPOUND_SURNAMES}|[\u4e00-\u9fff])$")


def _is_redaction_star_span(text: str, m: re.Match[str]) -> bool:
    """Match build_docx.py redaction protection so Markdown and exported DOCX counts stay aligned."""
    inner = m.group(1)
    if not inner or inner[0] in "、，,。；;：: \t）)]】》" or inner[-1] in "、，,。；;：: \t（([【《":
        return True
    prev_ch = text[m.start() - 1] if m.start() > 0 else ""
    next_ch = text[m.end()] if m.end() < len(text) else ""
    if prev_ch.isdigit() and next_ch.isdigit():
        return True
    if prev_ch and re.match(r"[\u4e00-\u9fff0-9]", prev_ch):
        if re.match(r"^(?:公司|集团|有限|企业|单位|厂|所|院|店|村|乡|镇|路|号|楼|室|同志)[、，,；;]", inner):
            return True
        if inner not in _BOLD_CONJ_FIXED_2CHAR and _REDACT_CONJ_SURNAME_RE.fullmatch(inner):
            return True
    return False


def _strip_pipe_row_syntax(line: str) -> str:
    """Split table row into cells and <br>-delimited segments before stripping non-redaction **bold** markers."""
    placeholder = "\x00PIPE\x00"
    cells = line.replace("\\|", placeholder).split("|")
    cleaned_cells: list[str] = []
    for cell in cells:
        segs = _MD_BR_RE.split(cell)
        cleaned_segs = [
            _MD_BOLD_RE.sub(lambda m, s=seg: m.group(0) if _is_redaction_star_span(s, m) else m.group(1), seg)
            for seg in segs
        ]
        cleaned_cells.append(" ".join(cleaned_segs))
    return "".join(cleaned_cells).replace(placeholder, "|")


def _strip_md_table_syntax(text: str) -> str:
    """剔除 Markdown 管道表纯分隔行与表格竖线边框，使表格文本字数与导出 DOCX 口径一致。"""
    lines = text.splitlines()
    out: list[str] = []
    idx = 0
    total = len(lines)
    while idx < total:
        if idx + 1 < total and "|" in lines[idx] and _is_md_table_sep(lines[idx + 1]):
            out.append(_strip_pipe_row_syntax(lines[idx]))
            idx += 2
            while idx < total and "|" in lines[idx] and not _is_md_table_sep(lines[idx]):
                out.append(_strip_pipe_row_syntax(lines[idx]))
                idx += 1
            continue
        out.append(lines[idx])
        idx += 1
    return "\n".join(out)


_INVISIBLE_WS_RE = re.compile(r"[\s\u200b-\u200f\u202a-\u202e\u2060\ufeff]+")


def count_length(text: str, mode: str = "nonspace") -> int:
    """Count non-whitespace characters or CJK ideographs as a pure function."""
    if mode == "cjk":
        return len(CJK_IDEOGRAPHS.findall(text))
    if mode != "nonspace":
        raise ValueError(f"unsupported count mode: {mode}")
    return len(_INVISIBLE_WS_RE.sub("", _strip_md_table_syntax(text)))


def outline_entries(text: str, mode: str) -> list[dict]:
    """观察用：各段首句与字数占比，不判断主旨正确或篇幅是否达标。"""

    stripped = text.strip()
    if not stripped:
        return []
    base_offset = len(text) - len(text.lstrip())
    separator = re.compile(r"\r?\n[ \t]*\r?\n")
    segments: list[tuple[int, str]] = []
    cursor = 0
    for match in separator.finditer(stripped):
        segments.append((cursor, stripped[cursor:match.start()]))
        cursor = match.end()
    segments.append((cursor, stripped[cursor:]))
    blocks = [(offset, block) for offset, block in segments if block.strip()]
    if any("\n" in block for _, block in blocks):
        expanded: list[tuple[int, str]] = []
        for offset, block in blocks:
            if "\n" not in block:
                expanded.append((offset, block))
                continue
            line_matches = list(re.finditer(r"[^\r\n]+", block))
            lm_idx = 0
            while lm_idx < len(line_matches):
                cur_m = line_matches[lm_idx]
                cur_txt = cur_m.group(0)
                if not cur_txt.strip():
                    lm_idx += 1
                    continue
                # Keep Markdown pipe tables grouped as a single block so count_length strips borders/separators consistently
                if (
                    lm_idx + 1 < len(line_matches)
                    and "|" in cur_txt
                    and _is_md_table_sep(line_matches[lm_idx + 1].group(0))
                ):
                    tbl_end = lm_idx + 2
                    while (
                        tbl_end < len(line_matches)
                        and "|" in line_matches[tbl_end].group(0)
                        and not _is_md_table_sep(line_matches[tbl_end].group(0))
                    ):
                        tbl_end += 1
                    tbl_start_off = cur_m.start()
                    tbl_end_off = line_matches[tbl_end - 1].end()
                    expanded.append((offset + tbl_start_off, block[tbl_start_off:tbl_end_off]))
                    lm_idx = tbl_end
                    continue
                expanded.append((offset + cur_m.start(), cur_txt))
                lm_idx += 1
        blocks = expanded
    total = count_length(stripped, mode)
    entries: list[dict] = []
    line_no = 1
    consumed = 0
    for offset, block in blocks:
        start = base_offset + offset
        line_no += text[consumed:start].count("\n")
        consumed = start
        content = block.strip()
        sentence = re.match(r"[^。！？!?\n]*(?:[。！？!?]|$)", content)
        first_sentence = sentence.group(0).strip() if sentence else content
        if len(first_sentence) > 80:
            first_sentence = first_sentence[:80] + "…"
        block_count = count_length(content, mode)
        entries.append({
            "line": line_no,
            "first_sentence": first_sentence,
            "count": block_count,
            "ratio": round(block_count / total, 4) if total else 0.0,
        })
    return entries


def measure_draft(
    path: str,
    text: str,
    mode: str = "nonspace",
    minimum: int | None = None,
    maximum: int | None = None,
    delivery_mode: str = "draft-body",
    include_outline: bool = False,
    count_scope: str = "auto",
) -> dict:
    if count_scope not in COUNT_SCOPES:
        raise ValueError(f"unsupported count scope: {count_scope}")
    if count_scope == "full":
        draft = text
        scope = "full-text"
    elif delivery_mode == "gap-note-allowed":
        draft = "\n".join(body_lines(text.splitlines()))
        scope = "draft-before-postscript"
    elif delivery_mode == "review-only":
        draft = text
        scope = "full-review"
    else:
        draft = text
        scope = "full-draft"
    count = count_length(draft, mode)
    below = max(minimum - count, 0) if minimum is not None else 0
    above = max(count - maximum, 0) if maximum is not None else 0
    if below:
        status = "below"
    elif above:
        status = "above"
    elif minimum is not None or maximum is not None:
        status = "within"
    else:
        status = "counted"
    report = {
        "path": path,
        "mode": mode,
        "scope": scope,
        "count": count,
        "minimum": minimum,
        "maximum": maximum,
        "status": status,
        "below_by": below,
        "above_by": above,
    }
    if include_outline:
        report["outline"] = outline_entries(draft, mode)
    return report


ALLOWED_BUNDLE_KEYS = frozenset({
    "draft",
    "source",
    "count_mode",
    "count_scope",
    "min_chars",
    "max_chars",
    "trial",
    "delivery_mode",
    "allow_markdown",
    "public",
    "outline",
})


def run_bundle_audit(payload: dict, args: argparse.Namespace) -> dict:
    """一次零落盘调用同时完成字数实测、全项规则体检与素材↔成稿数字/日期/书名号对账。"""
    if not isinstance(payload, dict):
        raise ValueError("--bundle-stdin 输入必须为 JSON 对象")
    unknown_keys = sorted(set(payload) - ALLOWED_BUNDLE_KEYS)
    if unknown_keys:
        raise ValueError(
            f"--bundle-stdin 包含未知字段: {', '.join(unknown_keys)}；"
            f"允许字段: {', '.join(sorted(ALLOWED_BUNDLE_KEYS))}"
        )
    draft = payload.get("draft")
    if not isinstance(draft, str):
        raise ValueError("--bundle-stdin JSON 必须包含字符串字段 draft")
    source = payload.get("source")
    if source is not None and not isinstance(source, str):
        raise ValueError("--bundle-stdin 字段 source 若提供则必须为字符串")

    count_mode = payload.get("count_mode", args.count_mode)
    count_scope = payload.get("count_scope", args.count_scope)
    min_chars = payload.get("min_chars", args.min_chars)
    max_chars = payload.get("max_chars", args.max_chars)
    trial = bool(payload.get("trial", args.trial))
    delivery_mode = payload.get("delivery_mode") or args.delivery_mode or ("gap-note-allowed" if trial else "draft-body")
    allow_markdown = bool(payload.get("allow_markdown", args.allow_markdown))
    public_release = bool(payload.get("public", args.public))
    include_outline = bool(payload.get("outline", args.outline))

    if count_mode not in ("nonspace", "cjk"):
        raise ValueError(f"unsupported count_mode: {count_mode}")
    if count_scope not in COUNT_SCOPES:
        raise ValueError(f"unsupported count_scope: {count_scope}")
    if delivery_mode not in ("draft-body", "gap-note-allowed", "review-only"):
        raise ValueError(f"unsupported delivery_mode: {delivery_mode}")
    if trial and delivery_mode == "review-only":
        raise ValueError("trial 模式不适用于 review-only")
    if any(v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 0) for v in (min_chars, max_chars)):
        raise ValueError("min_chars / max_chars 必须为非负整数")
    if min_chars is not None and max_chars is not None and min_chars > max_chars:
        raise ValueError("min_chars 不得大于 max_chars")

    report = measure_draft(
        "<stdin:bundle>",
        draft,
        count_mode,
        min_chars,
        max_chars,
        delivery_mode,
        include_outline,
        count_scope,
    )
    if trial:
        lines = draft.strip().splitlines()
        report["trial_notice"] = {
            "required": TRIAL_NOTICE,
            "ok": len(lines) >= 3 and not lines[-2].strip() and lines[-1].strip() == TRIAL_NOTICE,
        }
        if not report["trial_notice"]["ok"]:
            report["trial_notice"]["next_step"] = (
                "先核对入口模式：真实稿应移除误传的 --trial，不得为通过检查改贴试写标签；"
                "只有确属试写时才补齐固定文后标识。"
            )
    findings = scan(
        "<stdin:bundle>",
        draft,
        include_format=True,
        include_structure=True,
        delivery_mode=delivery_mode,
        allow_markdown=allow_markdown,
        public_release=public_release,
    )
    report["review_candidates"] = [asdict(finding) for finding in findings]
    report["review_scope"] = "full-text"
    report["facts_verified"] = False
    if source:
        report["fact_reconcile"] = audit_material(source, draft)
    return report


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Measure Chinese draft length and report optional bounds.")
    parser.add_argument("files", nargs="*", help="TXT/MD/DOCX paths, or '-' for stdin (omit when using --bundle-stdin).")
    parser.add_argument("--encoding", help="Encoding for text files.")
    parser.add_argument("--count-mode", choices=("nonspace", "cjk"), default="nonspace")
    parser.add_argument(
        "--count-scope",
        choices=("auto", "full"),
        default="auto",
        help="auto follows delivery mode; full always counts the complete input.",
    )
    parser.add_argument("--min-chars", type=int, help="Lower bound per input draft.")
    parser.add_argument("--max-chars", type=int, help="Upper bound per input draft.")
    parser.add_argument(
        "--fail-on-violation",
        action="store_true",
        help="Return exit code 1 when a supplied length bound is violated.",
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--outline", action="store_true", help="观察用列出各段首句和字数占比；不判断主旨或篇幅是否达标。")
    parser.add_argument("--scan", action="store_true", help="Also scan the same text for prose, structure and format risks; emits JSON.")
    parser.add_argument(
        "--bundle-stdin",
        action="store_true",
        help="一次零落盘全项体检：从标准输入读取 JSON（含 draft、可选 source/min_chars/max_chars/public），合并输出字数、全项风险扫描与素材对账。",
    )
    parser.add_argument("--trial", action="store_true", help="Require the fixed final trial-draft notice; never infer drafting intent.")
    parser.add_argument("--delivery-mode", choices=("draft-body", "gap-note-allowed", "review-only"), default=None)
    parser.add_argument("--allow-markdown", action="store_true")
    parser.add_argument("--public", action="store_true", help="With --scan or --bundle-stdin, also check for unmasked phone numbers, ID cards, apartment addresses, and internal/secret markers.")
    parser.add_argument(
        "--include-hidden",
        action="store_true",
        help="Include DOCX hidden runs (w:vanish) in character counts; skipped by default.",
    )
    args = parser.parse_args(argv)
    try:
        return _run_cli(args, parser)
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt as exc:
        print(format_cli_error(exc), file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001
        print(printable(format_cli_error(exc)), file=sys.stderr)
        return 2


def _run_cli(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    if args.bundle_stdin:
        if args.files and args.files != ["-"]:
            parser.error("--bundle-stdin cannot be combined with positional file arguments")
        try:
            raw = decode_utf8_stdin_bytes(read_limited_bytes(None, max_bytes=MAX_JSON_INPUT_BYTES, label="<bundle-stdin>"), label="<bundle-stdin>")
            payload = json.loads(raw)
            if isinstance(payload, dict) and isinstance(payload.get("draft"), str):
                check_text_length(payload["draft"], label="<bundle-stdin:draft>")
            if isinstance(payload, dict) and isinstance(payload.get("source"), str):
                check_text_length(payload["source"], label="<bundle-stdin:source>")
            report = run_bundle_audit(payload, args)
        except BrokenPipeError:
            return 0
        except Exception as exc:  # noqa: BLE001
            print(printable(format_cli_error(exc)), file=sys.stderr)
            return 2
        print(printable(json.dumps(report, ensure_ascii=False, indent=2)))
        if report.get("trial_notice") and not report["trial_notice"]["ok"]:
            return 1
        if args.fail_on_violation and report["status"] in {"below", "above"}:
            return 1
        return 0
    if not args.files:
        parser.error("the following arguments are required: files (or pass --bundle-stdin)")
    if args.delivery_mode is None:
        args.delivery_mode = "gap-note-allowed" if args.trial else "draft-body"
    if args.trial and args.delivery_mode == "review-only":
        parser.error("--trial applies to a draft, not review-only output")
    if any(value is not None and value < 0 for value in (args.min_chars, args.max_chars)):
        parser.error("length bounds must be non-negative")
    if args.min_chars is not None and args.max_chars is not None and args.min_chars > args.max_chars:
        parser.error("--min-chars must not exceed --max-chars")
    reports = []
    had_error = False
    for file_arg in args.files:
        docx_format_findings = []
        try:
            path, text = read_text(
                file_arg, args.encoding, docx_scope="main-document",
                docx_format_findings=docx_format_findings if args.scan else None,
                docx_skip_hidden=not args.include_hidden,
            )
        except InputReadError as exc:
            print(printable(format_cli_error(exc)), file=sys.stderr)
            had_error = True
            continue
        report = measure_draft(
            path, text, args.count_mode, args.min_chars, args.max_chars,
            args.delivery_mode, args.outline, args.count_scope,
        )
        if args.trial:
            lines = text.strip().splitlines()
            report["trial_notice"] = {
                "required": TRIAL_NOTICE,
                "ok": len(lines) >= 3 and not lines[-2].strip() and lines[-1].strip() == TRIAL_NOTICE,
            }
            if not report["trial_notice"]["ok"]:
                report["trial_notice"]["next_step"] = (
                    "先核对入口模式：真实稿应移除误传的 --trial，不得为通过检查改贴试写标签；"
                    "只有确属试写时才补齐固定文后标识。"
                )
        if args.scan:
            try:
                findings = scan(
                    path, text, include_format=True, include_structure=True,
                    delivery_mode=args.delivery_mode, allow_markdown=args.allow_markdown,
                    public_release=args.public,
                )
                findings.extend(docx_format_findings)
                if args.public and file_arg != "-" and Path(file_arg).suffix.lower() == ".docx":
                    findings.extend(
                        scan_docx_public_aux_parts(
                            Path(file_arg),
                            include_headers_footers=True,
                            include_notes=True,
                            include_hidden_main=not args.include_hidden,
                        )
                    )
                findings = unique_findings(findings)
                report["review_candidates"] = [asdict(finding) for finding in findings]
                report["review_scope"] = (
                    "main-document" if Path(file_arg).suffix.lower() == ".docx" else "full-text"
                )
                report["facts_verified"] = False
            except InputReadError as exc:
                print(printable(format_cli_error(exc)), file=sys.stderr)
                had_error = True
        reports.append(report)
    if args.json or args.scan or args.trial:
        print(printable(json.dumps(reports, ensure_ascii=False, indent=2)))
    else:
        for item in reports:
            if item["below_by"]:
                detail = f"低于下限，差 {item['below_by']}"
            elif item["above_by"]:
                detail = f"超过上限，多 {item['above_by']}"
            elif item["status"] == "within":
                detail = "在范围内"
            else:
                detail = "已统计"
            print(printable(f"{item['path']}: {item['count']} ({item['mode']}; {item['scope']}); {detail}"))
            for index, entry in enumerate(item.get("outline", []), start=1):
                percent = entry["ratio"] * 100
                print(printable(
                    f"  第 {index} 段（约第 {entry['line']} 行，{entry['count']} 字，占 {percent:.1f}%）：{entry['first_sentence']}"
                ))
    if had_error:
        return 2
    if args.trial and any(not item["trial_notice"]["ok"] for item in reports):
        return 1
    if args.fail_on_violation and any(item["status"] in {"below", "above"} for item in reports):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
