#!/usr/bin/env python3
"""Locate selected literal text in effective material and draft; no fact verdicts."""

from __future__ import annotations

import argparse
from bisect import bisect_right
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import sys

# Resolve the packaged sibling module even when the host enables safe-path mode.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _cli_errors import (  # noqa: E402
    MAX_JSON_INPUT_BYTES,
    check_text_length,
    decode_utf8_stdin_bytes,
    format_cli_error,
    read_limited_bytes,
)
from prose_lint import InputReadError, read_docx


def read_plain(path: str) -> str:
    """Read TXT/MD (UTF-8 or GB18030 fallback), preserving whitespace and line endings."""
    if Path(path).suffix.lower() not in {".txt", ".md"}:
        raise ValueError(f"仅支持 TXT/MD: {path}")
    raw = read_limited_bytes(path, label=path)
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return check_text_length(raw.decode(enc), label=path)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"无法按 UTF-8 或 GB18030 解码文本文件: {path}")


def read_material_input(path: str) -> str:
    """Read UTF-8 TXT/MD or DOCX for literal location checks."""
    target = Path(path)
    if target.suffix.lower() == ".docx":
        try:
            return read_docx(target, scope="main-document", skip_hidden=True)
        except InputReadError as exc:
            raise ValueError(str(exc)) from exc
    return read_plain(path)


def occurrences(text: str, literal: str) -> list[int]:
    if not isinstance(literal, str) or not literal:
        raise ValueError("literal 必须为非空字符串")
    positions = []
    start = text.find(literal)
    while start != -1:
        positions.append(start)
        start = text.find(literal, start + 1)
    return positions


def locate(text: str, literal: str) -> list[dict]:
    lines = [0, *(m.end() for m in re.finditer(r"\r\n|\r|\n", text))]
    result = []
    for start in occurrences(text, literal):
        line = bisect_right(lines, start)
        end = start + len(literal)
        left = max(0, start - 24)
        result.append({
            "start": start, "end": end, "line": line,
            "column": start - lines[line - 1] + 1,
            "context_start": left, "context": text[left:end + 24],
        })
    return result


def compare_material(
    source: str,
    draft: str,
    literals: list[str],
    *,
    scope: str = "full-input-exact-literals",
    notice: str = "仅定位所选原文；未出现不等于遗漏或错误，出现也不证明事实正确。请核对上下文。",
) -> dict:
    if not literals:
        raise ValueError("必须明确选择至少一个 literal")
    # Validate before deduplicating so invalid inputs produce a useful error.
    for literal in literals:
        if not isinstance(literal, str) or not literal:
            raise ValueError("literal 必须为非空字符串")
    return {
        "scope": scope,
        "notice": notice,
        "items": [{
            "literal": literal,
            "source": locate(source, literal),
            "draft": locate(draft, literal),
        } for literal in dict.fromkeys(literals)],
    }


DATE_PATTERN = re.compile(
    r"(?<!\d)(?:(?:19|20)\d{2}\s*[年.\-/]\s*\d{1,2}\s*[月.\-/]\s*\d{1,2}\s*(?:日|(?!\d))"
    r"|(?:19|20)\d{2}\s*年\s*\d{1,2}\s*月"
    r"|(?<!年)\d{1,2}\s*月\s*\d{1,2}\s*日)"
)
QUANTITY_PATTERN = re.compile(
    r"(?<![\d,])(?:(?<![\dA-Za-z])[−－-])?(?:\d{1,3}(?:,\d{3}){1,6}|\d{1,18})(?:\.\d{1,6})?[ \t]{0,2}"
    r"(?:亿元|万元|元|万千瓦时|千瓦时|万平方米|平方米|万立方米|立方米/秒|立方米"
    r"|万人次|万人|万家次|万家|万户|万件|万处|万项|万条|万套|万台|万份|万名|万场|万次|万个|万亩|万公里|万吨|万公斤|万[ \t]?[Tt]okens?"
    r"|亿人次|亿人|亿件|亿户|亿吨|亿千瓦时|亿立方米|亿[ \t]?[Tt]okens?"
    r"|个百分点|百分点|%|％|个工作日|工作日|人次|人|家次|家|户|处|项|条|件|套|台|份|名|场|轮|次|个|天|日|小时|分钟|个月|年|月"
    r"|PFLOPS|EFLOPS|TFLOPS|GFLOPS|TOPS|[Tt]okens?|kWh|MWh|GWh|kVA|kW|MW|TB|GB|PB|卡|张|P(?![A-Za-z])|亩|公里|吨|公斤"
    r"|万(?![\u4e00-\u9fffA-Za-z])|亿(?![\u4e00-\u9fffA-Za-z]))"
)
RANGE_QUANTITY_PATTERN = re.compile(
    r"(?<![\d,])((?:(?<![\dA-Za-z])[−－-])?(?:\d{1,3}(?:,\d{3}){1,6}|\d{1,18})(?:\.\d{1,6})?)"
    r"[ \t]{0,2}(?:[-—~～至到])[ \t]{0,2}"
    r"((?:(?<=[—~～至到])[−－-])?(?:\d{1,3}(?:,\d{3}){1,6}|\d{1,18})(?:\.\d{1,6})?)[ \t]{0,2}"
    r"(亿元|万元|元|万千瓦时|千瓦时|万平方米|平方米|万立方米|立方米/秒|立方米"
    r"|万人次|万人|万家次|万家|万户|万件|万处|万项|万条|万套|万台|万份|万名|万场|万次|万个|万亩|万公里|万吨|万公斤|万[ \t]?[Tt]okens?"
    r"|亿人次|亿人|亿件|亿户|亿吨|亿千瓦时|亿立方米|亿[ \t]?[Tt]okens?"
    r"|个百分点|百分点|%|％|个工作日|工作日|人次|人|家次|家|户|处|项|条|件|套|台|份|名|场|轮|次|个|天|日|小时|分钟|个月|年|月"
    r"|PFLOPS|EFLOPS|TFLOPS|GFLOPS|TOPS|[Tt]okens?|kWh|MWh|GWh|kVA|kW|MW|TB|GB|PB|卡|张|P(?![A-Za-z])|亩|公里|吨|公斤"
    r"|万(?![\u4e00-\u9fffA-Za-z])|亿(?![\u4e00-\u9fffA-Za-z]))"
)
CN_QTY_PATTERN = re.compile(
    r"(?<![一二三四五六七八九十百千万两零〇\d])([一二三四五六七八九十百千两零〇]{1,8})"
    r"(亿元|万元|元|万人次|万人|万件|万户|万家|万亩|万吨|个工作日|工作日|人次|人|家次|家|户|处|项|条|件|套|台|份|名|场|轮|次|个|天|日|个月|年|座|辆|卡|张)"
)
# Benign idiomatic Chinese count phrases that should not be flagged as fabricated quantities when appearing only in draft
CN_QTY_IDIOM_SKIP_AFTER = re.compile(
    r"^(?:领域|方面|问题|过程|台阶|层次|阶段|水平|整体|体系|机制|格局|系统|目标|方向|维度|环节|链条|抓手|重要|基本|突出|良好|长期|来|以来|之间|之内|之中|左右|上下|以上|以下|步|手|张皮|维护|确立|务必|代表|意识|自信|带头|坚持|一体|规定|不误|方百计)"
)
TITLE_PATTERN = re.compile(r"《([^《》\n]{2,48})》")
DOCNO_PATTERN = re.compile(r"[\u4e00-\u9fff]{1,14}[〔\[【(（](?:19|20)\d{2}[〕\]】)）]第?\d+号")
DOCNO_LEAD_WORD_RE = re.compile(
    r"^(?:按照|依照|根据|依据|参照|对照|执行|落实|贯彻|转发|印发|下发|详见|参见|附件|关于|以及|结合|收到|并按|并依|现将|文号为|编号为)+"
)
DOCNO_LEAD_GLUE_RE = re.compile(r"^[和与及的按据见接]+")


def _cn_int(raw: str) -> int | None:
    """Parse Chinese numerals up to 9999 (including 百/千/十/零/〇/两)."""
    if not raw or raw in {"零", "〇"}:
        return None
    digits = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    units = {"十": 10, "百": 100, "千": 1000}
    if raw in digits:
        return digits[raw]
    total = 0
    num = 0
    has_unit = False
    for idx, ch in enumerate(raw):
        if ch in digits:
            num = digits[ch]
        elif ch in units:
            unit_val = units[ch]
            if num == 0 and ch == "十" and idx == 0:
                num = 1
            elif num == 0:
                return None
            total += num * unit_val
            num = 0
            has_unit = True
        else:
            return None
    if not has_unit:
        return None
    # Handle colloquial shorthand like "三百五" -> 350 or "一千二" -> 1200 when no 零 precedes final digit
    if num > 0 and len(raw) >= 2 and raw[-2] in ("百", "千"):
        total += num * (units[raw[-2]] // 10)
    else:
        total += num
    return total if total > 0 else None


_cn_small_int = _cn_int


def _normalize_date(raw: str) -> str:
    nums = re.findall(r"\d+", raw)
    if len(nums) == 3:
        return f"{int(nums[0])}年{int(nums[1])}月{int(nums[2])}日"
    if len(nums) == 2:
        if "年" in raw:
            return f"{int(nums[0])}年{int(nums[1])}月"
        return f"{int(nums[0])}月{int(nums[1])}日"
    return raw.strip()


def _extract_dates(text: str) -> list[str]:
    seen: list[str] = []
    for m in DATE_PATTERN.finditer(text):
        norm = _normalize_date(m.group(0))
        if norm not in seen:
            seen.append(norm)
    return seen


def _date_covered(target: str, pool: set[str]) -> bool:
    if target in pool:
        return True
    # "2026年11月" is covered if "2026年11月15日" is in pool
    if re.fullmatch(r"\d{4}年\d{1,2}月", target):
        return any(item.startswith(target) for item in pool)
    # "11月15日" is covered if "2026年11月15日" is in pool
    if not re.match(r"^\d{4}年", target):
        return any(item.endswith(target) for item in pool)
    return False


def _normalize_quantity(raw: str) -> str:
    s = re.sub(r"[\s,]+", "", raw).replace("％", "%").replace("−", "-").replace("－", "-")
    s = re.sub(r"[Tt]okens?$", "Token", s)
    m = re.match(r"^(-?)(\d+(?:\.\d+)?)(\D.*)$", s)
    if m:
        sign, num, unit = m.group(1), m.group(2), m.group(3)
        if "." in num:
            num = num.rstrip("0").rstrip(".")
        else:
            num = str(int(num))
        if num == "0":
            sign = ""
        s = f"{sign}{num}{unit}"
    return s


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


MD_HDR_UNIT_RE = re.compile(
    r"(?:[（(][ \t]{0,2}(?:单位[ \t]{0,2}[：:][ \t]{0,2})?|单位[ \t]{0,2}[：:][ \t]{0,2}|/)"
    r"(亿元|万元|元|万千瓦时|千瓦时|万平方米|平方米|万立方米|立方米"
    r"|万人次|万人|万家|万户|万件|万处|万项|万条|万套|万台|万亩|万公里|万吨"
    r"|个百分点|百分点|%|％|个工作日|工作日|人次|人|名|家|户|处|项|条|件|套|台|份|场|轮|次|个|天|小时|分钟|个月|年|座|辆|卡|张|亩|公里|米|吨|公斤"
    r"|PFLOPS|EFLOPS|TFLOPS|GFLOPS|TOPS|kWh|MWh|GWh|kVA|kW|MW|TB|GB|PB)[ \t]{0,2}(?:/[^）)\s]{1,20})?[）)]?"
)
CELL_LEADING_NUM_RE = re.compile(
    r"^[ \t]{0,4}(?:(?:约|近|逾|超|超过|不足|达|共|计|合计)[ \t]{0,2})?([+−－-])?(\d{1,3}(?:,\d{3}){1,6}|\d{1,18})(?:\.(\d{1,6}))?(?=[ \t]{0,2}(?:$|[（(]|/|以上|以下|左右))"
)
CELL_PAREN_NUM_RE = re.compile(
    r"[（(][^）)\n]{0,40}?(?:含|其中|另含|包括|约|达)[^）)0-9\n−－-]{0,12}?([−－-])?(\d{1,3}(?:,\d{3}){1,6}|\d{1,18})(?:\.(\d{1,6}))?(?![ \t]{0,2}(?:亿元|万元|元|%|％|公里|米|人|个|项|户|家|套|台|吨))"
)


def _split_pipe_cells(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    placeholder = "\x00PIPE\x00"
    s = s.replace("\\|", placeholder)
    return [cell.replace(placeholder, "|").strip() for cell in s.split("|")]


def _collect_cell_quantities(cells: list[str], col_units: list[str], found: list[str]) -> None:
    for col_i, unit in enumerate(col_units):
        if not unit or col_i >= len(cells):
            continue
        cell_clean = re.sub(r"\*\*([^*\n]+?)\*\*", r"\1", cells[col_i]).strip()
        if not cell_clean:
            continue
        m_n = CELL_LEADING_NUM_RE.match(cell_clean)
        if m_n:
            sign = "-" if m_n.group(1) in {"-", "−", "－"} else ""
            raw_num = sign + m_n.group(2) + (f".{m_n.group(3)}" if m_n.group(3) else "")
            norm = _normalize_quantity(f"{raw_num}{unit}")
            if norm not in found:
                found.append(norm)
        for m_p in CELL_PAREN_NUM_RE.finditer(cell_clean):
            sign_p = "-" if m_p.group(1) in {"-", "−", "－"} else ""
            raw_p = sign_p + m_p.group(2) + (f".{m_p.group(3)}" if m_p.group(3) else "")
            norm_p = _normalize_quantity(f"{raw_p}{unit}")
            if norm_p not in found:
                found.append(norm_p)


TABLE_LEVEL_UNIT_LINE_RE = re.compile(r"^[（(]?[ \t]*单位[ \t]*[：:][ \t]*([^。！？\n]{1,24}?)[ \t]*[）)]?$")
TABLE_SKIP_UNIT_HDR_RE = re.compile(r"^(?:序号|编号|项次|代码|年份|年度|期号|组别|批次)$|(?:占比|比例|比重|百分比|完成率|执行率|增长率|率|%|％)")


def _find_preceding_table_unit(lines: list[str], start_idx: int) -> str:
    """Detect a standalone '单位：万元' / '（单位：万元）' line right above a table (allowing 1 blank line)."""
    blanks = 0
    j = start_idx - 1
    while j >= 0 and blanks <= 1:
        s = lines[j].strip()
        if not s:
            blanks += 1
            j -= 1
            continue
        m_u = TABLE_LEVEL_UNIT_LINE_RE.match(s)
        if m_u:
            m_norm = MD_HDR_UNIT_RE.search(f"单位：{m_u.group(1).strip()}")
            if m_norm:
                return m_norm.group(1)
        break
    return ""


def _resolve_table_col_units(headers: list[str], table_unit: str) -> list[str]:
    col_units: list[str] = []
    for h in headers:
        m = MD_HDR_UNIT_RE.search(h)
        if m:
            col_units.append(m.group(1))
        elif table_unit and not TABLE_SKIP_UNIT_HDR_RE.search(h.strip()):
            col_units.append(table_unit)
        else:
            col_units.append("")
    return col_units


def _extract_table_header_quantities(text: str) -> list[str]:
    """Extract quantities from Markdown pipe tables and DOCX tab-separated tables by inheriting units from column headers or a preceding '单位：...' line."""
    lines = text.splitlines()
    found: list[str] = []
    idx = 0
    total = len(lines)
    while idx < total:
        # 1. Markdown pipe table
        if idx + 1 < total and "|" in lines[idx] and _is_md_table_sep(lines[idx + 1]):
            headers = _split_pipe_cells(lines[idx])
            table_unit = _find_preceding_table_unit(lines, idx)
            col_units = _resolve_table_col_units(headers, table_unit)
            cur = idx + 2
            while cur < total and "|" in lines[cur] and not _is_md_table_sep(lines[cur]):
                _collect_cell_quantities(_split_pipe_cells(lines[cur]), col_units, found)
                cur += 1
            idx = cur
            continue
        # 2. Tab-separated table extracted from DOCX (<w:tbl>)
        if "\t" in lines[idx]:
            hdr_cells = [c.strip() for c in lines[idx].split("\t")]
            table_unit = _find_preceding_table_unit(lines, idx)
            col_units = _resolve_table_col_units(hdr_cells, table_unit)
            if any(col_units):
                cur = idx + 1
                while cur < total and "\t" in lines[cur]:
                    row_cells = [c.strip() for c in lines[cur].split("\t")]
                    # Stop if a brand-new header row with units appears
                    if any(MD_HDR_UNIT_RE.search(c) for c in row_cells) and not any(
                        CELL_LEADING_NUM_RE.match(c) for c in row_cells
                    ):
                        break
                    _collect_cell_quantities(row_cells, col_units, found)
                    cur += 1
                idx = cur
                continue
        idx += 1
    return found


def _extract_quantities(text: str) -> list[str]:
    # Replace dates with ASCII sentinel so date-ranges like "2026年12月14日-18日" never turn "-18日" into a negative quantity
    scrubbed = DATE_PATTERN.sub("DATE", text)
    seen: list[str] = []
    prev_end: int | None = None
    for m in QUANTITY_PATTERN.finditer(scrubbed):
        raw = m.group(0)
        if raw[:1] in {"-", "−", "－"}:
            line_start = scrubbed.rfind("\n", 0, m.start()) + 1
            prefix_same_line = scrubbed[line_start : m.start()]
            # Hyphen directly after a prior quantity (with optional ASCII spaces, e.g. "10万元-20万元" / "10万元 -20万元")
            # or after a same-line digit/date separated only by spaces (e.g. "10 -20万元", "DATE -18日") is a range connector
            if (prev_end is not None and re.fullmatch(r"[ ]{0,2}", scrubbed[prev_end : m.start()])) or re.search(
                r"(?:\d|DATE)[ ]+$", prefix_same_line
            ):
                raw = raw[1:]
        prev_end = m.end()
        norm = _normalize_quantity(raw)
        if norm not in seen:
            seen.append(norm)
    for m_r in RANGE_QUANTITY_PATTERN.finditer(scrubbed):
        lo, hi, unit = m_r.group(1), m_r.group(2), m_r.group(3)
        for bound in (lo, hi):
            norm_r = _normalize_quantity(f"{bound}{unit}")
            if norm_r not in seen:
                seen.append(norm_r)
    for norm in _extract_table_header_quantities(text):
        if norm not in seen:
            seen.append(norm)
    return seen


def _extract_cn_quantities(text: str) -> list[tuple[str, str, int, str, bool]]:
    """Extract Chinese-numeral quantities as (surface, normalized_arabic, int_val, unit, is_idiomatic)."""
    scrubbed = DATE_PATTERN.sub("DATE", text)
    items: list[tuple[str, str, int, str, bool]] = []
    seen_norm: set[str] = set()
    for m in CN_QTY_PATTERN.finditer(scrubbed):
        num_raw, unit = m.group(1), m.group(2)
        val = _cn_int(num_raw)
        if val is None:
            continue
        norm = f"{val}{unit}"
        if norm in seen_norm:
            continue
        seen_norm.add(norm)
        after = scrubbed[m.end() : m.end() + 6]
        is_scale_unit = unit.startswith(("亿", "万")) or unit == "元"
        # Skip single-unit generic idioms (e.g. "一个问题/一年来/一次次") and fixed numbered idioms
        idiomatic = bool(
            (val == 1 and not is_scale_unit)
            or (val <= 8 and not is_scale_unit and CN_QTY_IDIOM_SKIP_AFTER.match(after))
            or (m.group(0) in {"八项", "四个", "两个", "三个", "五个"} and CN_QTY_IDIOM_SKIP_AFTER.match(after))
        )
        items.append((m.group(0), norm, val, unit, idiomatic))
    return items


def _extract_cn_quantity_equivalents(text: str) -> set[str]:
    """Extract Chinese-numeral quantities normalized to Arabic form for equivalence matching."""
    return {norm for _, norm, _, _, _ in _extract_cn_quantities(text)}


def _qty_canonical_value(q: str) -> tuple[Decimal, str] | None:
    """Convert scalable Chinese currency/count units to an exact Decimal canonical base value."""
    m = re.match(r"^(-?\d+(?:\.\d+)?)(.+)$", q)
    if not m:
        return None
    try:
        val = Decimal(m.group(1))
    except InvalidOperation:
        return None
    unit = m.group(2)
    if unit in ("亿元", "亿"):
        return val * Decimal("100000000"), "元"
    if unit in ("万元", "万"):
        return val * Decimal("10000"), "元"
    if unit == "元":
        return val, "元"
    if unit.startswith("亿") and len(unit) > 1:
        return val * Decimal("100000000"), unit[1:]
    if unit.startswith("万") and len(unit) > 1:
        return val * Decimal("10000"), unit[1:]
    return val, unit


def _qty_covered(target: str, pool: set[str], cn_equiv_pool: set[str]) -> bool:
    if target in pool or target in cn_equiv_pool:
        return True
    t_can = _qty_canonical_value(target)
    if t_can is None:
        return False
    t_val, t_base = t_can
    for cand in pool | cn_equiv_pool:
        c_can = _qty_canonical_value(cand)
        if c_can is None:
            continue
        c_val, c_base = c_can
        if c_base == t_base and c_val == t_val:
            return True
    return False


def _extract_titles(text: str) -> list[str]:
    seen: list[str] = []
    for m in TITLE_PATTERN.finditer(text):
        t = f"《{m.group(1).strip()}》"
        if t not in seen:
            seen.append(t)
    return seen


DOCNO_INLINE_LEAD_RE = re.compile(
    r"^.{1,12}?(?:按照|依照|根据|依据|参照|对照|执行|落实|贯彻|转发|印发|下发|详见|参见|附件|关于|以及|结合|收到|文号为|编号为|批复为|按)(?=.{2,}$)"
)


def _extract_docnos(text: str) -> list[str]:
    seen: list[str] = []
    for m in DOCNO_PATTERN.finditer(text):
        val = m.group(0).strip()
        b_m = re.search(r"[〔\[【(（]", val)
        if b_m:
            prefix, tail = val[: b_m.start()], val[b_m.start() :]
            prefix = DOCNO_LEAD_WORD_RE.sub("", prefix)
            prefix = DOCNO_INLINE_LEAD_RE.sub("", prefix)
            # Only strip single-char glue conjunctions ("和/与/及/的/按/据/见/接") when glued to preceding text or leaving >=2 chars
            if m.start() > 0 and text[m.start() - 1] not in " \t\r\n，。；：、（）()《》“”\"'":
                stripped = DOCNO_LEAD_GLUE_RE.sub("", prefix)
                if len(stripped) >= 2:
                    prefix = stripped
            else:
                stripped = re.sub(r"^[的按据见接]+", "", prefix)
                if len(stripped) >= 2:
                    prefix = stripped
            val = prefix + tail
        if val and val not in seen:
            seen.append(val)
    return seen


def _normalize_docno_key(docno: str) -> str:
    """将文号年份括号归一化为六角括号并去除“第”和序号前导零，避免规范化修正反报差异。"""
    s = re.sub(r"[〔\[【(（]((?:19|20)\d{2})[〕\]】)）]", r"〔\1〕", docno)
    s = re.sub(r"〔((?:19|20)\d{2})〕第?0*(\d+)号$", r"〔\1〕\2号", s)
    return s


def _split_docno_parts(norm_key: str) -> tuple[str, str, str] | None:
    m = re.fullmatch(r"([\u4e00-\u9fff]+)〔((?:19|20)\d{2})〕(\d+)号", norm_key)
    if not m:
        return None
    return m.group(1), m.group(2), m.group(3)


def _docno_covered(target_key: str, pool_keys: set[str]) -> bool:
    if target_key in pool_keys:
        return True
    tp = _split_docno_parts(target_key)
    if tp is None:
        return False
    t_pre, t_yr, t_num = tp
    for cand in pool_keys:
        cp = _split_docno_parts(cand)
        if cp is None:
            continue
        c_pre, c_yr, c_num = cp
        if c_yr != t_yr or c_num != t_num:
            continue
        shorter, longer = (t_pre, c_pre) if len(t_pre) <= len(c_pre) else (c_pre, t_pre)
        if len(shorter) >= 2 and longer.endswith(shorter):
            return True
    return False


def _strip_trailing_external_note(draft: str) -> str:
    """剥离文末显式内部核对提示区与助手引用块，防止文外提醒中引用原错数或补充日期掩盖/污染正文对账。"""
    lines = draft.splitlines()
    for idx, raw in enumerate(lines):
        s = raw.strip()
        if idx >= 1 and (
            re.match(r"^【以下为(?:内部)?核对提示[^】]{0,28}】$", s)
            or re.match(r"^(?:文后提示|核对提示|待核提示)[：:]", s)
            or re.match(r"^>\s*(?:[-*]\s*)?(?:\*\*)?(?:待填定位|修改建议|成稿提示|文后提示|核对提示)(?:\*\*)?[：:]", s)
        ):
            tail = [ln.strip() for ln in lines[idx + 1 :] if ln.strip()]
            has_later_body = any(
                re.match(r"^(?:[一二三四五六七八九十]+、|\d{4}年\d{1,2}月\d{1,2}日$|特此(?:报告|通知|函复|复函))", ln)
                for ln in tail
            )
            if len(tail) <= 20 and not has_later_body:
                cut = idx
                while cut > 0 and (not lines[cut - 1].strip() or re.fullmatch(r"-{3,}", lines[cut - 1].strip())):
                    cut -= 1
                return "\n".join(lines[:cut])
    return draft


_ENTITY_QTY_STOP_RE = re.compile(
    r"^(?:其中|合计|总计|小计|共计|累计|另计|另有|包含|包括|涉及|约|近|达|共|计|为|拟|原|新|新增|调增|核减|减少|增加|增长|提升|下降|剩余|其余|其余为|以上|以下|预算|总额|总预算|投资|金额|经费|费用|资金|数量|人数|比例|占比|较上年|同比|环比|截至|目前|今年|去年|本年|上年|本月|上月|年度|季度|第一|第二|第三|第四|方面|部分|项目|任务|工单|问题|隐患|单位|部门|地区|区域)$"
)
_ENTITY_SUFFIX_RE = re.compile(
    r"(?:区|市|县|镇|乡|街道|村|社区|省|部|局|委|办|厅|院|所|科|处|室|科|中心|公司|集团|厂|矿|站|库|片区|园区|分部|分行|支行|医院|学校|学院|单位|部门|小组|团队|队|班|组|甲|乙|丙|丁)$"
)
_ENTITY_PROSE_PAIR_RE = re.compile(
    r"(?:^|[，,、；;。！？：\s])"
    r"([\u4e00-\u9fff]{2,10}?)"
    r"(?:(?:预算|经费|资金|金额|投资|支出|拨付|拨款|补助|补贴|收入|产值|缺口|额度|人数|数量|台数|件数|户数|完成|办结|整改|共|计|为|达|约|占)?[：:为]?[ \t]{0,2})"
    r"((?:\d{1,3}(?:,\d{3}){1,6}|\d{1,12})(?:\.\d{1,4})?[ \t]{0,1}"
    r"(?:亿元|万元|元|万人次|万人|万户|万件|万台|万套|个百分点|%|％|人次|人|户|家|件|套|台|处|项|座|辆|亩|公里|吨))"
)


def _split_qty_unit(norm_qty: str) -> tuple[str, str]:
    m = re.match(r"^(-?\d+(?:\.\d+)?)(\D.*)$", norm_qty)
    return (m.group(1), m.group(2)) if m else (norm_qty, "")


def _extract_entity_quantity_pairs(text: str) -> dict[str, dict[str, set[str]]]:
    """Extract conservative (entity -> unit -> set[norm_qty]) bindings from prose and tables to catch cross-entity swaps."""
    pairs: dict[str, dict[str, set[str]]] = {}

    def _add(ent: str, norm_q: str) -> None:
        e = ent.strip()
        e = re.sub(r"^(?:其中|含|另含|包括|以及|和|与|及|对|向|为|给|在|由)", "", e).strip()
        if len(e) < 2 or len(e) > 10 or _ENTITY_QTY_STOP_RE.match(e):
            return
        if not _ENTITY_SUFFIX_RE.search(e):
            return
        _, u = _split_qty_unit(norm_q)
        if not u:
            return
        pairs.setdefault(e, {}).setdefault(u, set()).add(norm_q)

    # 1. Prose adjacent pairs (e.g. 东区38万元、西区62万元)
    for m in _ENTITY_PROSE_PAIR_RE.finditer(text):
        _add(m.group(1), _normalize_quantity(m.group(2)))

    # 2. Markdown & TSV table row bindings (first non-seq entity column -> quantity cells)
    lines = text.splitlines()
    idx = 0
    while idx < len(lines):
        if idx + 1 < len(lines) and "|" in lines[idx] and _is_md_table_sep(lines[idx + 1]):
            headers = _split_pipe_cells(lines[idx])
            table_unit = _find_preceding_table_unit(lines, idx)
            col_units = _resolve_table_col_units(headers, table_unit)
            ent_col = 1 if (len(headers) >= 2 and re.match(r"^(?:序号|编号|项次)$", headers[0].strip())) else 0
            cur = idx + 2
            while cur < len(lines) and "|" in lines[cur] and not _is_md_table_sep(lines[cur]):
                cells = _split_pipe_cells(lines[cur])
                if ent_col < len(cells):
                    ent_c = re.sub(r"\*\*([^*\n]+?)\*\*", r"\1", cells[ent_col]).strip()
                    if ent_c and not re.match(r"^(?:合计|总计|小计|汇总)", ent_c):
                        for ci, u in enumerate(col_units):
                            if ci == ent_col or ci >= len(cells):
                                continue
                            c_clean = re.sub(r"\*\*([^*\n]+?)\*\*", r"\1", cells[ci]).strip()
                            m_q = QUANTITY_PATTERN.search(c_clean)
                            if m_q:
                                _add(ent_c, _normalize_quantity(m_q.group(0)))
                            elif u:
                                m_n = CELL_LEADING_NUM_RE.match(c_clean)
                                if m_n:
                                    sign = "-" if m_n.group(1) in {"-", "−", "－"} else ""
                                    raw_num = sign + m_n.group(2) + (f".{m_n.group(3)}" if m_n.group(3) else "")
                                    _add(ent_c, _normalize_quantity(f"{raw_num}{u}"))
                cur += 1
            idx = cur
            continue
        idx += 1
    return pairs


def _detect_entity_quantity_mismatches(source: str, draft: str) -> list[str]:
    src_p = _extract_entity_quantity_pairs(source)
    drf_p = _extract_entity_quantity_pairs(draft)
    mismatches: list[str] = []
    for ent, drf_u_map in drf_p.items():
        if ent not in src_p:
            continue
        src_u_map = src_p[ent]
        for u, drf_vals in drf_u_map.items():
            src_vals = src_u_map.get(u)
            if not src_vals or drf_vals == src_vals:
                continue
            extra = drf_vals - src_vals
            if not extra:
                continue
            # Flag either cross-entity swap (value belongs to another entity in source) OR unique 1-to-1 value drift
            other_src_vals = {
                v
                for o_ent, o_map in src_p.items()
                if o_ent != ent
                for v in o_map.get(u, set())
            }
            swapped = extra & other_src_vals
            if swapped or (len(src_vals) == 1 and len(drf_vals) == 1):
                src_s = "/".join(sorted(src_vals))
                drf_s = "/".join(sorted(drf_vals))
                tag = "疑似跨主体互换/错配" if swapped else "数值不一致"
                mismatches.append(f"{ent}（{tag}）：素材 {src_s} -> 成稿 {drf_s}")
    return mismatches


def audit_material(source: str, draft: str) -> dict:
    """自动抽取素材与成稿中的日期、带单位数量与书名号专名进行双向对账。"""

    draft = _strip_trailing_external_note(draft)
    src_dates = _extract_dates(source)
    drf_dates = _extract_dates(draft)
    src_date_set, drf_date_set = set(src_dates), set(drf_dates)

    src_qtys = _extract_quantities(source)
    drf_qtys = _extract_quantities(draft)
    src_qty_set, drf_qty_set = set(src_qtys), set(drf_qtys)
    src_cn_items = _extract_cn_quantities(source)
    drf_cn_items = _extract_cn_quantities(draft)
    src_cn_qtys = {norm for _, norm, _, _, _ in src_cn_items}
    drf_cn_qtys = {norm for _, norm, _, _, _ in drf_cn_items}

    draft_only_qtys = [q for q in drf_qtys if not _qty_covered(q, src_qty_set, src_cn_qtys)]
    for raw, norm, _, _, idiomatic in drf_cn_items:
        if idiomatic:
            continue
        if not _qty_covered(norm, src_qty_set, src_cn_qtys) and norm not in drf_qty_set:
            draft_only_qtys.append(f"{raw}({norm})")

    source_only_qtys = [q for q in src_qtys if not _qty_covered(q, drf_qty_set, drf_cn_qtys)]
    for raw, norm, _, _, idiomatic in src_cn_items:
        if idiomatic:
            continue
        if not _qty_covered(norm, drf_qty_set, drf_cn_qtys) and norm not in src_qty_set:
            source_only_qtys.append(f"{raw}({norm})")

    src_titles = _extract_titles(source)
    drf_titles = _extract_titles(draft)
    src_title_set, drf_title_set = set(src_titles), set(drf_titles)

    src_docnos = _extract_docnos(source)
    drf_docnos = _extract_docnos(draft)
    src_docno_keys = {_normalize_docno_key(x) for x in src_docnos}
    drf_docno_keys = {_normalize_docno_key(x) for x in drf_docnos}

    # 检测素材为“X个百分点”而成稿误降格为“X%”的典型口径滑坡（排除 92.5% 等小数尾数误匹配）
    pp_nums = {m.group(1) for m in re.finditer(r"(?<![\d.])(\d+(?:\.\d+)?)\s*个百分点", source)}
    pp_downgraded = [
        f"{n}个百分点→{n}%"
        for n in sorted(pp_nums)
        if re.search(rf"(?<![\d.]){re.escape(n)}\s*[%％]", draft)
        and not re.search(rf"(?<![\d.]){re.escape(n)}\s*个百分点", draft)
    ]

    entity_qty_mismatches = _detect_entity_quantity_mismatches(source, draft)

    return {
        "scope": "auto-fact-reconcile",
        "notice": "自动对账仅作机械线索（合理合计/换算值或成文当天日期可能出现在 draft_only，有意删略项可能出现在 source_only），请结合业务语境逐项确认。",
        "draft_only_dates": [d for d in drf_dates if not _date_covered(d, src_date_set)],
        "source_only_dates": [d for d in src_dates if not _date_covered(d, drf_date_set)],
        "draft_only_quantities": draft_only_qtys,
        "source_only_quantities": source_only_qtys,
        "entity_quantity_mismatches": entity_qty_mismatches,
        "draft_only_titles": [t for t in drf_titles if t not in src_title_set],
        "source_only_titles": [t for t in src_titles if t not in drf_title_set],
        "draft_only_docnos": [x for x in drf_docnos if not _docno_covered(_normalize_docno_key(x), src_docno_keys)],
        "source_only_docnos": [x for x in src_docnos if not _docno_covered(_normalize_docno_key(x), drf_docno_keys)],
        "pct_point_downgrades": pp_downgraded,
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", help="本轮有效材料的 UTF-8 TXT/MD/DOCX 路径。")
    parser.add_argument("--draft", help="待核稿件的 UTF-8 TXT/MD/DOCX 路径。")
    parser.add_argument("--literal", action="append", help="明确选中的原文片段，可重复传入。")
    parser.add_argument(
        "--audit",
        action="store_true",
        help="自动抽取素材与成稿中的日期、带单位数量和《书名号》进行双向对账（可独立使用，无需传 --literal）。",
    )
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="零落盘模式：从标准输入读取 UTF-8 JSON（包含 source、draft，以及非 --audit 模式下的 literals 字段）。",
    )
    args = parser.parse_args(argv)
    try:
        if args.stdin:
            if args.source or args.draft or args.literal:
                raise ValueError("--stdin 模式不可与 --source/--draft/--literal 混用")
            raw_stdin = decode_utf8_stdin_bytes(read_limited_bytes(None, max_bytes=MAX_JSON_INPUT_BYTES, label="<stdin>"), label="<stdin>")
            payload = json.loads(raw_stdin)
            if not isinstance(payload, dict):
                raise ValueError("--stdin 输入必须为 JSON 对象")
            source_text = payload.get("source")
            draft_text = payload.get("draft")
            literals = payload.get("literals")
            if not isinstance(source_text, str) or not isinstance(draft_text, str):
                raise ValueError("--stdin JSON 必须包含字符串 source 和 draft")
            check_text_length(source_text, label="<stdin:source>")
            check_text_length(draft_text, label="<stdin:draft>")
            if args.audit:
                report = audit_material(source_text, draft_text)
                if isinstance(literals, list) and literals:
                    report["literal_matches"] = compare_material(source_text, draft_text, literals)
            else:
                if not isinstance(literals, list):
                    raise ValueError("--stdin JSON 必须包含字符串 source、draft 及列表 literals")
                report = compare_material(source_text, draft_text, literals)
            source_label, draft_label = "<stdin:source>", "<stdin:draft>"
        else:
            if not args.source or not args.draft:
                raise ValueError("非 --stdin 模式必须提供 --source 和 --draft")
            if not args.audit and not args.literal:
                raise ValueError("非 --audit 模式必须提供至少一个 --literal")
            src_content = read_material_input(args.source)
            drf_content = read_material_input(args.draft)
            if args.audit:
                report = audit_material(src_content, drf_content)
                if args.literal:
                    report["literal_matches"] = compare_material(src_content, drf_content, args.literal)
            else:
                uses_docx = any(Path(p).suffix.lower() == ".docx" for p in (args.source, args.draft))
                report = compare_material(
                    src_content,
                    drf_content,
                    args.literal,
                    scope="docx-main-document-extracted-literals" if uses_docx else "full-input-exact-literals",
                    notice=(
                        "含 DOCX 输入：位置为 DOCX 主文档提取文本坐标（不含页眉页脚/批注/直接隐藏运行），不等于 Word 原生偏移；仅作定位参考，请核对上下文。"
                        if uses_docx
                        else "仅定位所选原文；未出现不等于遗漏或错误，出现也不证明事实正确。请核对上下文。"
                    ),
                )
            source_label, draft_label = args.source, args.draft
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt as exc:
        print(format_cli_error(exc), file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001
        print(format_cli_error(exc), file=sys.stderr)
        return 2
    try:
        print(json.dumps({"source": source_label, "draft": draft_label, **report}, ensure_ascii=False, indent=2))
    except BrokenPipeError:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
