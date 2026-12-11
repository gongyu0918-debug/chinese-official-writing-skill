#!/usr/bin/env python3
"""Zero-dependency tabular health-check, deterministic metric calculator, and Markdown table cleaner.

Uses Python 3 standard library only (zipfile + xml.etree.ElementTree + csv).
Supports native `.xlsx`, `.csv`/`.tsv` (UTF-8 / GB18030), and Markdown or tab-pasted tables (file or `--stdin`).
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
from pathlib import Path
import re
import sys
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

_MD_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{1,}:?\s*\|)+\s*:?-{1,}:?\s*\|?\s*$")
_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_CHAT_NOISE_RE = re.compile(r"^(?:【[^】]{1,24}(?:群|记录|回复|转发|微信|钉钉)[^】]{0,16}】|收到回复.*|OK\s*)$", re.IGNORECASE)
_CAPTION_RE = re.compile(r"^(?:附?表\s*[\d一二三四五六七八九十]+|表[：:])")
_UNIT_LINE_RE = re.compile(r"^单位[：:]\s*(\S.{0,24})$")
_FOOTNOTE_RE = re.compile(r"^(?:注(?:\d+)?|备注)[：:]")
_HDR_PAREN_RE = re.compile(r"\(([^()]{1,12})\)")
_HDR_UNIT_RE = re.compile(r"[（(](?:单位[：:]\s*)?([^）)]{1,14})[）)]")
_SEQ_HDR_RE = re.compile(r"^(?:序号|编号|项次|代码|年份|年度|期号|组别|批次)$")
_NON_SUM_HDR_RE = re.compile(
    r"(?:序号|单价|均价|占比|比例|比重|百分比|完成率|执行率|增长率|净利率|毛利率|成功率|可靠率|满意率|率|%|同比|环比|增幅|均值|平均|标准|编码|编号|年份|日期|时间|周期|年限|电话|PUE)"
)
_PCT_HDR_RE = re.compile(r"(?:占比|比例|比重|百分比)")
_RATE_HDR_RE = re.compile(r"(?:完成率|执行率|增长率|净利率|毛利率|成功率|可靠率|满意率|率|%|％|同比|环比|增幅)")
_QTY_HDR_RE = re.compile(r"(?:数量|件数|台数|套数|人数|户数|个数|辆数|台套数)")
_PRICE_HDR_RE = re.compile(r"(?:单价|均价)")
_AMT_HDR_RE = re.compile(r"(?:小计|金额|总价|合价|预算|经费|费用|投资|支出|收入|原值|产值)")
_TAX_OR_MULTI_HDR_RE = re.compile(
    r"(?:税率|税额|税款|增值税|折扣|优惠率|折率|系数|运费|安装费|服务费|"
    r"租期|期限|月数|天数|工期|周期|年限|时长|课时|场次|频次|计费周期|服务期)"
)
_TOTAL_ROW_RE = re.compile(
    r"^(?:(?:全[市省区县镇]|项目|年度|总)?(?:合\s*计|总\s*计|汇\s*总))(?:[（(][^）)]{1,12}[）)])?[：:]?$"
)
_SUBTOTAL_ONLY_RE = re.compile(
    r"^(?:(?:分项|板块|区域|类别|年度)?(?:小\s*计|分\s*计))(?:[（(][^）)]{1,12}[）)])?[：:]?$"
)
_ANY_SUMMARY_RE = re.compile(r"(?:小\s*计|分\s*计|合\s*计|总\s*计|汇\s*总)")
_SUBITEM_ROW_RE = re.compile(r"^(?:[（(]?\s*(?:其中|含|另含|包括)\s*[：:）)]|(?:其中|含)[　\s])")
_PLACEHOLDER_RE = re.compile(r"^(?:[—\-–/]+|无|略|空)$")
_PENDING_RE = re.compile(r"(?:【待(?:补|核|定)|待补|待定|待核|待填|待测)")
_DATE_RE = re.compile(r"^\d{4}年\d{1,2}月\d{1,2}日前?$")
_TIMEFRAME_RE = re.compile(r"(?:20\d{2}年?(?:第?[一二三四1-4]季度|上半年|下半年|前[二三]季度|\d{1,2}月)?|上年|去年|本年|今年|同期|上期|本期|上月|本月|改造前|改造后)")
_MONEY_UNIT_RE = re.compile(r"(亿元|万元|千元|元)")
_QTY_SCALE_RE = re.compile(r"([亿万千百])(?:台|套|件|辆|顶|个|项|处|座|条|家|户|人|名|亩|公顷|平方米|㎡)?")
_ACCOUNTING_NEG_RE = re.compile(r"^\(\s*[¥￥]?\s*(\d[\d,，]*(?:\.\d+)?)\s*([%％]|亿元|万元|千元|元)?\s*\)$")
_NUM_RE = re.compile(
    r"^[\s¥￥]*([+\-−–]?\d[\d,，]*(?:\.\d+)?)\s*"
    r"(亿元|万元|千元|元|万千瓦时|千瓦时|kWh|MWh|GWh|MW|kW|吨标煤|吨|"
    r"[亿万千百]?(?:台|套|件|辆|顶|个|项|处|座|条|家|户|人|人次|名|部|亩|公顷|平方米|㎡|次|分钟|小时|天|日)|%|％)?\s*$"
)
_CELL_REF_RE = re.compile(r"^([A-Z]+)(\d+)$")
_PLAN_HDR_RE = re.compile(r"(?:年初预算|计划|目标|预算额|预算|核准)")
_ACTUAL_HDR_RE = re.compile(r"(?:实际执行|实际完成|实际|已完成|已完工|执行|支出|拨付)")
_PREV_HDR_RE = re.compile(r"(?:上年|去年|同期|上期|上月|上季度|改造前|基期|20\d{2})")
_CURR_HDR_RE = re.compile(r"(?:本年|今年|本期|本月|本季度|改造后|现期|20\d{2})")


def _money_scale(unit: str) -> float | None:
    return {"元": 1.0, "千元": 1000.0, "万元": 10000.0, "亿元": 100000000.0}.get(unit)


def _qty_scale(cell_unit: str, header: str) -> float:
    scale_map = {"百": 1e2, "千": 1e3, "万": 1e4, "亿": 1e8}
    if cell_unit:
        m = _QTY_SCALE_RE.match(cell_unit)
        if m:
            return scale_map[m.group(1)]
    m_h = _HDR_UNIT_RE.search(header)
    if m_h:
        m_u = _QTY_SCALE_RE.search(m_h.group(1))
        if m_u:
            return scale_map[m_u.group(1)]
    return 1.0


def _norm_cjk_parens(text: str) -> str:
    if "(" not in text or not re.search(r"[\u4e00-\u9fff]", text):
        return text

    def _repl(m: re.Match[str]) -> str:
        inner = m.group(1)
        return f"（{inner}）" if re.search(r"[\u4e00-\u9fff%％]", inner) else m.group(0)

    return _HDR_PAREN_RE.sub(_repl, text)


def _col_letters_to_index(letters: str) -> int:
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
    return idx - 1


def _clean_num_str(val: str) -> str:
    s = val.strip()
    if re.fullmatch(r"-?\d+\.0+", s):
        return s.split(".", 1)[0]
    return s


def _parse_number(raw: str) -> tuple[float, str, bool] | None:
    """Parse number with optional unit or accounting negative `(120.5)`. Returns (value, unit, is_accounting_neg)."""
    s = raw.strip().replace("**", "")
    if not s:
        return None
    m_acc = _ACCOUNTING_NEG_RE.match(s)
    if m_acc:
        v = -float(m_acc.group(1).replace(",", "").replace("，", ""))
        u = (m_acc.group(2) or "").replace("％", "%")
        return v, u, True
    m = _NUM_RE.match(s)
    if not m:
        return None
    num_s = m.group(1).replace(",", "").replace("，", "").replace("−", "-").replace("–", "-")
    try:
        v = float(num_s)
    except ValueError:
        return None
    u = (m.group(2) or "").replace("％", "%")
    return v, u, False


def _header_unit(header: str) -> str:
    m = _HDR_UNIT_RE.search(header)
    if not m:
        return ""
    return m.group(1).strip().replace("％", "%")


def _split_pipe_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith(r"\|"):
        s = s[:-1]
    cells: list[str] = []
    cur: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        if s[i] == "\\" and i + 1 < n and s[i + 1] == "|":
            cur.append("|")
            i += 2
        elif s[i] == "|":
            cells.append(_BR_RE.sub("\n", "".join(cur).strip()))
            cur = []
            i += 1
        else:
            cur.append(s[i])
            i += 1
    cells.append(_BR_RE.sub("\n", "".join(cur).strip()))
    return cells


def _extract_grid_meta_and_header(raw_rows: list[list[str]]) -> tuple[str | None, str | None, list[str], list[list[str]], list[str]]:
    """Peel leading single-cell title/unit banner rows and trailing footnote rows from a 2D cell grid."""
    caption: str | None = None
    unit: str | None = None
    footnotes: list[str] = []
    rows = [list(r) for r in raw_rows if any(c.strip() for c in r)]
    if not rows:
        return None, None, [], [], []

    # Peel leading single-cell caption / unit rows when followed within 3 rows by a wider multi-column header row
    while len(rows) >= 2:
        non_empty = [c.strip() for c in rows[0] if c.strip()]
        has_wider_below = any(sum(1 for c in r if c.strip()) >= 2 for r in rows[1:4])
        if len(non_empty) == 1 and has_wider_below:
            txt = non_empty[0]
            m_u = _UNIT_LINE_RE.match(txt)
            if m_u:
                unit = m_u.group(1).strip()
                rows.pop(0)
                continue
            if caption is None and (len(txt) <= 48):
                caption = txt
                rows.pop(0)
                continue
        break

    # Peel trailing footnote rows
    while len(rows) >= 2:
        non_empty = [c.strip() for c in rows[-1] if c.strip()]
        if len(non_empty) == 1 and _FOOTNOTE_RE.match(non_empty[0]):
            footnotes.insert(0, non_empty[0])
            rows.pop()
            continue
        break

    max_cols = max((len(r) for r in rows), default=0)
    # Trim trailing completely empty columns
    while max_cols > 0 and all((c_i >= len(r) or not r[c_i].strip()) for r in rows for c_i in (max_cols - 1,)):
        max_cols -= 1
    norm_rows = [
        [(r[i].strip() if i < len(r) else "") for i in range(max_cols)]
        for r in rows
    ]
    headers = [_norm_cjk_parens(h) for h in norm_rows[0]] if norm_rows else []
    body = norm_rows[1:] if len(norm_rows) > 1 else []
    return caption, unit, headers, body, footnotes


def load_xlsx(path: Path, sheet: str | None = None) -> dict[str, Any]:
    """Read native `.xlsx` using Python standard library only (`zipfile` + `ElementTree`)."""
    main_ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg_rel_ns = "http://schemas.openxmlformats.org/package/2006/relationships"

    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        if "xl/workbook.xml" not in names:
            raise ValueError(f"无效的 .xlsx 文件（缺少 xl/workbook.xml）: {path}")

        # Shared strings table
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall(f"{{{main_ns}}}si"):
                parts = [t.text or "" for t in si.iter(f"{{{main_ns}}}t")]
                shared_strings.append("".join(parts))

        # Workbook sheets & relationships
        wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
        rel_map: dict[str, str] = {}
        if "xl/_rels/workbook.xml.rels" in names:
            rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            for rel in rels_root.findall(f"{{{pkg_rel_ns}}}Relationship"):
                rid = rel.get("Id") or ""
                tgt = (rel.get("Target") or "").lstrip("/")
                if not tgt.startswith("xl/"):
                    tgt = f"xl/{tgt}"
                rel_map[rid] = tgt

        sheet_entries: list[tuple[str, str]] = []
        for sh in wb_root.findall(f".//{{{main_ns}}}sheet"):
            sh_name = sh.get("name") or f"Sheet{len(sheet_entries) + 1}"
            rid = sh.get(f"{{{rel_ns}}}id") or ""
            tgt = rel_map.get(rid) or f"xl/worksheets/sheet{len(sheet_entries) + 1}.xml"
            sheet_entries.append((sh_name, tgt))

        if not sheet_entries:
            raise ValueError(f".xlsx 文件未包含任何工作表: {path}")

        chosen_name, chosen_path = sheet_entries[0]
        if sheet is not None:
            if sheet.isdigit() and 0 <= int(sheet) < len(sheet_entries):
                chosen_name, chosen_path = sheet_entries[int(sheet)]
            else:
                matched = [e for e in sheet_entries if e[0] == sheet]
                if not matched:
                    avail = [n for n, _ in sheet_entries]
                    raise ValueError(f"未找到工作表 {sheet!r}，可用工作表: {avail}")
                chosen_name, chosen_path = matched[0]

        if chosen_path not in names:
            raise ValueError(f"工作表 XML 缺失: {chosen_path}")

        sh_root = ET.fromstring(zf.read(chosen_path))

        # Extract merged cell ranges
        merged_ranges: list[str] = []
        for mc in sh_root.findall(f".//{{{main_ns}}}mergeCells/{{{main_ns}}}mergeCell"):
            ref = mc.get("ref")
            if ref:
                merged_ranges.append(ref)

        # Extract grid rows
        row_map: dict[int, dict[int, str]] = {}
        max_col_idx = -1
        for row_el in sh_root.findall(f".//{{{main_ns}}}sheetData/{{{main_ns}}}row"):
            r_attr = row_el.get("r")
            r_num = int(r_attr) if (r_attr and r_attr.isdigit()) else (max(row_map, default=0) + 1)
            cur_col = 0
            cells_d: dict[int, str] = {}
            for c_el in row_el.findall(f"{{{main_ns}}}c"):
                cref = c_el.get("r") or ""
                m_ref = _CELL_REF_RE.match(cref)
                if m_ref:
                    col_i = _col_letters_to_index(m_ref.group(1))
                else:
                    col_i = cur_col
                cur_col = col_i + 1
                ctype = c_el.get("t") or ""
                val_txt = ""
                if ctype == "s":
                    v_el = c_el.find(f"{{{main_ns}}}v")
                    if v_el is not None and (v_el.text or "").isdigit():
                        ss_idx = int(v_el.text)
                        if 0 <= ss_idx < len(shared_strings):
                            val_txt = shared_strings[ss_idx]
                elif ctype == "inlineStr":
                    val_txt = "".join(t.text or "" for t in c_el.iter(f"{{{main_ns}}}t"))
                elif ctype == "b":
                    v_el = c_el.find(f"{{{main_ns}}}v")
                    val_txt = "TRUE" if (v_el is not None and v_el.text == "1") else "FALSE"
                else:
                    v_el = c_el.find(f"{{{main_ns}}}v")
                    if v_el is not None and v_el.text is not None:
                        val_txt = _clean_num_str(v_el.text)
                cells_d[col_i] = val_txt.replace("\r\n", "\n").replace("\r", "\n")
                if col_i > max_col_idx:
                    max_col_idx = col_i
            if any(v.strip() for v in cells_d.values()):
                row_map[r_num] = cells_d

        raw_rows: list[list[str]] = []
        for r_num in sorted(row_map):
            row_d = row_map[r_num]
            raw_rows.append([row_d.get(c_i, "") for c_i in range(max_col_idx + 1)])

    caption, unit, headers, body, footnotes = _extract_grid_meta_and_header(raw_rows)
    return {
        "source_type": "xlsx",
        "sheet": chosen_name,
        "available_sheets": [n for n, _ in sheet_entries],
        "merged_cells": merged_ranges,
        "caption": caption,
        "unit": unit,
        "headers": headers,
        "rows": body,
        "footnotes": footnotes,
    }


def load_csv(path: Path) -> dict[str, Any]:
    raw_bytes = path.read_bytes()
    text = None
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw_bytes.decode("utf-8", errors="replace")
    delim = "\t" if path.suffix.lower() == ".tsv" else ("," if text.count(",") >= text.count("\t") else "\t")
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    raw_rows = [[_BR_RE.sub("\n", c.strip()) for c in row] for row in reader]
    caption, unit, headers, body, footnotes = _extract_grid_meta_and_header(raw_rows)
    return {
        "source_type": "tsv" if delim == "\t" else "csv",
        "sheet": None,
        "available_sheets": [],
        "merged_cells": [],
        "caption": caption,
        "unit": unit,
        "headers": headers,
        "rows": body,
        "footnotes": footnotes,
    }


def load_text_table(raw_text: str) -> dict[str, Any]:
    """Parse Markdown pipe tables or messy pasted pipe/TSV tables (auto-strips chat noise & <br>)."""
    lines = [ln.rstrip() for ln in raw_text.replace("\r\n", "\n").replace("\r", "\n").splitlines()]
    caption: str | None = None
    unit: str | None = None
    footnotes: list[str] = []
    table_lines: list[str] = []
    mode: str | None = None  # "pipe" or "tsv"

    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if _CHAT_NOISE_RE.match(s):
            continue
        if not table_lines:
            m_u = _UNIT_LINE_RE.match(s)
            if m_u:
                unit = m_u.group(1).strip()
                continue
            if _CAPTION_RE.match(s) and "|" not in s and "\t" not in s:
                caption = s
                continue
        if "|" in s:
            if _MD_SEP_RE.match(s):
                mode = "pipe"
                continue
            if mode in {None, "pipe"}:
                mode = "pipe"
                table_lines.append(s)
                continue
        if "\t" in s and mode in {None, "tsv"}:
            mode = "tsv"
            table_lines.append(s)
            continue
        if table_lines and _FOOTNOTE_RE.match(s):
            footnotes.append(s)

    if not table_lines:
        return {
            "source_type": "text",
            "sheet": None,
            "available_sheets": [],
            "merged_cells": [],
            "caption": caption,
            "unit": unit,
            "headers": [],
            "rows": [],
            "footnotes": footnotes,
        }

    if mode == "tsv":
        raw_rows = [[_BR_RE.sub("\n", c.strip()) for c in ln.split("\t")] for ln in table_lines]
    else:
        raw_rows = [_split_pipe_row(ln) for ln in table_lines]

    g_cap, g_unit, headers, body, g_fn = _extract_grid_meta_and_header(raw_rows)
    return {
        "source_type": "markdown" if mode == "pipe" else "tsv-text",
        "sheet": None,
        "available_sheets": [],
        "merged_cells": [],
        "caption": caption or g_cap,
        "unit": unit or g_unit,
        "headers": headers,
        "rows": body,
        "footnotes": footnotes + g_fn,
    }


def _match_label_col(row: list[str], pat: re.Pattern[str], *, first_col_is_seq: bool, use_search: bool = False) -> int:
    if not row:
        return -1
    fn = pat.search if use_search else pat.match
    c0 = row[0].strip().replace("**", "")
    if fn(c0):
        return 0
    if len(row) >= 2 and (not c0 or _PLACEHOLDER_RE.fullmatch(c0) or c0.isdigit() or first_col_is_seq):
        c1 = row[1].strip().replace("**", "")
        if fn(c1):
            return 1
    return -1


def audit_table(table: dict[str, Any]) -> dict[str, Any]:
    """Run deterministic health check: empty/placeholder cells, merged cells, unit/timeframe conflicts, arithmetic."""
    headers: list[str] = table.get("headers") or []
    rows: list[list[str]] = table.get("rows") or []
    tbl_unit = str(table.get("unit") or "").strip()
    tbl_money_u = (_MONEY_UNIT_RE.search(tbl_unit).group(1) if _MONEY_UNIT_RE.search(tbl_unit) else "")
    ncols = len(headers)
    if ncols == 0 or not rows:
        return {
            "ok": False,
            "issues": [{"severity": "high", "code": "empty-table", "message": "未识别到有效表头或数据行"}],
            "cell_inventory": {"blank": 0, "dash": 0, "zero": 0, "pending": 0, "accounting_negatives": 0},
            "merged_cells": table.get("merged_cells") or [],
            "timeframes_detected": [],
        }

    issues: list[dict[str, Any]] = []
    first_col_is_seq = bool(_SEQ_HDR_RE.match(headers[0].strip()))

    # 1. Cell inventory + accounting negatives + unit consistency
    inv = {"blank": 0, "dash": 0, "zero": 0, "pending": 0, "accounting_negatives": 0}
    blank_coords: list[str] = []
    col_units: list[set[str]] = [set() for _ in range(ncols)]
    col_num_counts = [0] * ncols
    col_non_empty = [0] * ncols
    timeframes: set[str] = set()
    for h in headers:
        timeframes.update(_TIMEFRAME_RE.findall(h))

    last_row = rows[-1]
    total_label_col = _match_label_col(last_row, _TOTAL_ROW_RE, first_col_is_seq=first_col_is_seq)
    has_total_row = total_label_col >= 0
    data_rows = rows[:-1] if has_total_row else rows

    for r_i, row in enumerate(rows, start=1):
        is_sum_r = _match_label_col(row, _ANY_SUMMARY_RE, first_col_is_seq=first_col_is_seq, use_search=True) >= 0
        for c_i in range(ncols):
            val = row[c_i].strip() if c_i < len(row) else ""
            if not val:
                inv["blank"] += 1
                if not is_sum_r:
                    blank_coords.append(f"第{r_i}行/{headers[c_i]}")
                continue
            col_non_empty[c_i] += 1
            if _PENDING_RE.search(val):
                inv["pending"] += 1
                continue
            if _PLACEHOLDER_RE.fullmatch(val):
                inv["dash"] += 1
                continue
            parsed = _parse_number(val)
            if parsed is not None:
                v_num, u_str, is_acc = parsed
                col_num_counts[c_i] += 1
                if abs(v_num) < 1e-12:
                    inv["zero"] += 1
                if is_acc:
                    inv["accounting_negatives"] += 1
                if u_str:
                    col_units[c_i].add(u_str)

    if blank_coords:
        sample = "、".join(blank_coords[:5]) + ("等" if len(blank_coords) > 5 else "")
        issues.append({
            "severity": "medium",
            "code": "blank-cells",
            "message": f"检测到 {len(blank_coords)} 处空白单元格（{sample}），请确认应填实测数 `0`、不适用 `—` 还是 `【待补】`。",
        })

    if inv["accounting_negatives"] > 0:
        issues.append({
            "severity": "low",
            "code": "accounting-negative",
            "message": f"检测到 {inv['accounting_negatives']} 处会计括号负数（如 `(120)`），公文表格建议统一改写为标准负号 `-120`。",
        })

    merged = table.get("merged_cells") or []
    if merged:
        issues.append({
            "severity": "low",
            "code": "merged-cells-present",
            "message": f"源工作表包含 {len(merged)} 处合并单元格（{', '.join(merged[:6])}），转为平面 Markdown 表格前请核对分组标签与数值归属。",
        })

    # Mixed explicit units inside the same column
    for c_i in range(ncols):
        if len(col_units[c_i]) > 1:
            issues.append({
                "severity": "high",
                "code": "mixed-column-units",
                "message": f"第{c_i + 1}列（{headers[c_i]}）混用多种计量单位（{'、'.join(sorted(col_units[c_i]))}），请先统一量纲后再汇总。",
            })
        hdr_u = _header_unit(headers[c_i])
        if hdr_u and col_units[c_i]:
            hm = _MONEY_UNIT_RE.search(hdr_u)
            if hm:
                for cu in col_units[c_i]:
                    if _MONEY_UNIT_RE.fullmatch(cu) and cu != hm.group(1):
                        issues.append({
                            "severity": "high",
                            "code": "header-cell-unit-conflict",
                            "message": f"第{c_i + 1}列（{headers[c_i]}）表头单位为“{hm.group(1)}”，但单元格出现“{cu}”，存在量纲冲突。",
                        })

    # 2. Arithmetic verification (flat total OR grouped 小计 + 合计, plus 数量 × 单价 = 金额)
    has_inter_summary = any(
        _match_label_col(r, _ANY_SUMMARY_RE, first_col_is_seq=first_col_is_seq, use_search=True) >= 0
        for r in data_rows
    )

    def _check_sum_segment(part_rows: list[list[str]], sum_row: list[str], lbl_col: int, desc: str) -> None:
        if len(part_rows) < 2:
            return
        for c_i in range(lbl_col + 1, ncols):
            hdr = headers[c_i]
            parsed_tot = _parse_number(sum_row[c_i]) if c_i < len(sum_row) else None
            if parsed_tot is None:
                continue
            claimed, tot_u, _ = parsed_tot
            is_pct = bool(_PCT_HDR_RE.search(hdr)) or tot_u == "%"
            if not is_pct and _NON_SUM_HDR_RE.search(hdr):
                continue
            if is_pct and (desc != "合计行" or abs(claimed - 100.0) > 1.0):
                continue
            vals: list[float] = []
            units_seen: set[str] = {tot_u} if tot_u else set()
            all_ok = True
            for r in part_rows:
                if _match_label_col(r, _SUBITEM_ROW_RE, first_col_is_seq=first_col_is_seq) >= 0:
                    continue
                cs = r[c_i].strip() if c_i < len(r) else ""
                if not cs or _PLACEHOLDER_RE.fullmatch(cs):
                    continue
                pv = _parse_number(cs)
                if pv is None:
                    all_ok = False
                    break
                vals.append(pv[0])
                if pv[1]:
                    units_seen.add(pv[1])
            if not all_ok or len(vals) < 2 or len(units_seen) > 1:
                continue
            calc_sum = sum(vals)
            tol = max(0.5, 0.05 * len(vals)) if is_pct else max(0.02, 0.002 * abs(claimed))
            if abs(calc_sum - claimed) > tol:
                u_disp = tot_u or _header_unit(hdr)
                issues.append({
                    "severity": "high",
                    "code": "table-sum-mismatch",
                    "column": c_i + 1,
                    "header": hdr,
                    "expected": round(calc_sum, 4),
                    "claimed": claimed,
                    "diff": round(abs(calc_sum - claimed), 4),
                    "message": f"第{c_i + 1}列（{hdr}）各行之和为 {calc_sum:g}{u_disp}，与{desc} {claimed:g}{u_disp} 不符（差额 {abs(calc_sum - claimed):g}{u_disp}）。",
                })

    if has_total_row and len(data_rows) >= 2 and not has_inter_summary:
        _check_sum_segment(data_rows, last_row, total_label_col, "合计行")
    elif has_inter_summary:
        all_sub = all(
            _match_label_col(r, _SUBTOTAL_ONLY_RE, first_col_is_seq=first_col_is_seq) >= 0
            for r in data_rows
            if _match_label_col(r, _ANY_SUMMARY_RE, first_col_is_seq=first_col_is_seq, use_search=True) >= 0
        )
        if all_sub:
            cur_grp: list[list[str]] = []
            sub_rows: list[list[str]] = []
            for r in data_rows:
                sc = _match_label_col(r, _SUBTOTAL_ONLY_RE, first_col_is_seq=first_col_is_seq)
                if sc >= 0:
                    _check_sum_segment(cur_grp, r, sc, "小计行")
                    sub_rows.append(r)
                    cur_grp = []
                else:
                    cur_grp.append(r)
            if has_total_row and len(sub_rows) >= 2:
                _check_sum_segment(sub_rows + cur_grp, last_row, total_label_col, "合计行")

    # Row-level 数量 × 单价 = 金额
    qty_cols = [i for i, h in enumerate(headers) if _QTY_HDR_RE.search(h) and not _PRICE_HDR_RE.search(h) and not _AMT_HDR_RE.search(h)]
    price_cols = [i for i, h in enumerate(headers) if _PRICE_HDR_RE.search(h)]
    amt_cols = [i for i, h in enumerate(headers) if _AMT_HDR_RE.search(h) and not _PRICE_HDR_RE.search(h)]
    has_complex_factor = any(_TAX_OR_MULTI_HDR_RE.search(h) for h in headers)
    if len(qty_cols) == 1 and len(price_cols) == 1 and len(amt_cols) == 1 and not has_complex_factor:
        qc, pc, ac = qty_cols[0], price_cols[0], amt_cols[0]
        p_hdr, a_hdr = headers[pc], headers[ac]
        p_u_hdr = (_MONEY_UNIT_RE.search(p_hdr).group(1) if _MONEY_UNIT_RE.search(p_hdr) else tbl_money_u)
        a_u_hdr = (_MONEY_UNIT_RE.search(a_hdr).group(1) if _MONEY_UNIT_RE.search(a_hdr) else tbl_money_u)
        for r_i, r in enumerate(data_rows, start=1):
            if _match_label_col(r, _ANY_SUMMARY_RE, first_col_is_seq=first_col_is_seq, use_search=True) >= 0:
                continue
            if max(qc, pc, ac) >= len(r):
                continue
            pq, pp, pa = _parse_number(r[qc]), _parse_number(r[pc]), _parse_number(r[ac])
            if not (pq and pp and pa):
                continue
            q_scale = _qty_scale(pq[1], headers[qc])
            pu = pp[1] or p_u_hdr
            au = pa[1] or a_u_hdr
            if pu == au:
                expected = pq[0] * q_scale * pp[0]
            else:
                ps, as_ = _money_scale(pu), _money_scale(au)
                if ps is None or as_ is None:
                    continue
                expected = pq[0] * q_scale * pp[0] * (ps / as_)
            tol = max(0.02, 0.005 * max(abs(expected), abs(pa[0])))
            if abs(expected - pa[0]) > tol:
                issues.append({
                    "severity": "high",
                    "code": "row-product-mismatch",
                    "row": r_i,
                    "expected": round(expected, 4),
                    "claimed": pa[0],
                    "message": f"第{r_i}行数量×单价（{pq[0]:g}{pq[1]}×{pp[0]:g}{pu}）应为 {expected:g}{au}，与{a_hdr}列 {pa[0]:g}{au} 不符。",
                })

    high_cnt = sum(1 for it in issues if it["severity"] == "high")
    return {
        "ok": high_cnt == 0,
        "high_issues": high_cnt,
        "issues": issues,
        "cell_inventory": inv,
        "merged_cells": merged,
        "timeframes_detected": sorted(timeframes),
    }


def summarize_table(table: dict[str, Any]) -> dict[str, Any]:
    """Compute deterministic totals, shares, min/max, completion rates, and YoY/MoM deltas with explicit formulas."""
    headers: list[str] = table.get("headers") or []
    rows: list[list[str]] = table.get("rows") or []
    ncols = len(headers)
    if ncols == 0 or not rows:
        return {"entity_count": 0, "columns": [], "derived_comparisons": []}

    first_col_is_seq = bool(_SEQ_HDR_RE.match(headers[0].strip()))
    entity_col = 1 if (first_col_is_seq and ncols >= 2) else 0
    detail_rows = [
        r for r in rows
        if _match_label_col(r, _ANY_SUMMARY_RE, first_col_is_seq=first_col_is_seq, use_search=True) < 0
        and _match_label_col(r, _SUBITEM_ROW_RE, first_col_is_seq=first_col_is_seq) < 0
    ]

    col_stats: list[dict[str, Any]] = []
    parsed_col_vals: dict[int, list[tuple[str, float, str]]] = {}

    for c_i in range(ncols):
        hdr = headers[c_i]
        if c_i == entity_col or _SEQ_HDR_RE.match(hdr.strip()):
            continue
        vals: list[tuple[str, float, str]] = []
        for r in detail_rows:
            ent = r[entity_col].strip() if entity_col < len(r) else f"第{len(vals) + 1}行"
            cs = r[c_i].strip() if c_i < len(r) else ""
            if not cs or _PLACEHOLDER_RE.fullmatch(cs) or _PENDING_RE.search(cs):
                continue
            pv = _parse_number(cs)
            if pv is not None:
                vals.append((ent, pv[0], pv[1]))
        if len(vals) < 2:
            continue
        units = {u for _, _, u in vals if u}
        if len(units) > 1:
            continue
        unit_disp = next(iter(units), "") or _header_unit(hdr) or str(table.get("unit") or "").strip()
        is_rate = bool(_RATE_HDR_RE.search(hdr)) or unit_disp == "%"
        nums = [v for _, v, _ in vals]
        total_v = sum(nums)
        mean_v = total_v / len(nums)
        max_ent, max_v, _ = max(vals, key=lambda x: x[1])
        min_ent, min_v, _ = min(vals, key=lambda x: x[1])
        parsed_col_vals[c_i] = vals
        stat: dict[str, Any] = {
            "column": c_i + 1,
            "header": hdr,
            "unit": unit_disp,
            "count": len(nums),
            "mean": round(mean_v, 4),
            "max": {"entity": max_ent, "value": max_v},
            "min": {"entity": min_ent, "value": min_v},
        }
        if not is_rate and not _PRICE_HDR_RE.search(hdr):
            stat["sum"] = round(total_v, 4)
            if total_v > 0 and all(v >= 0 for v in nums):
                stat["shares"] = [
                    {
                        "entity": ent,
                        "value": v,
                        "share_pct": round(v / total_v * 100.0, 2),
                        "formula": f"{v:g}/{total_v:g}*100%={v / total_v * 100.0:.2f}%",
                    }
                    for ent, v, _ in vals
                ]
        col_stats.append(stat)

    # Derived comparisons: Plan vs Actual (execution rate) & Period-over-Period (YoY/MoM or percentage points)
    derived: list[dict[str, Any]] = []
    plan_cols = [c for c in parsed_col_vals if _PLAN_HDR_RE.search(headers[c]) and not _ACTUAL_HDR_RE.search(headers[c]) and not _RATE_HDR_RE.search(headers[c])]
    actual_cols = [c for c in parsed_col_vals if _ACTUAL_HDR_RE.search(headers[c]) and not _RATE_HDR_RE.search(headers[c])]
    if len(plan_cols) == 1 and len(actual_cols) == 1:
        pc, ac = plan_cols[0], actual_cols[0]
        p_map = {ent: v for ent, v, _ in parsed_col_vals[pc]}
        a_map = {ent: v for ent, v, _ in parsed_col_vals[ac]}
        common = [ent for ent, _, _ in parsed_col_vals[pc] if ent in a_map and p_map[ent] > 0]
        if common:
            tot_p = sum(p_map[e] for e in common)
            tot_a = sum(a_map[e] for e in common)
            items = [
                {
                    "entity": e,
                    "rate_pct": round(a_map[e] / p_map[e] * 100.0, 2),
                    "formula": f"{a_map[e]:g}/{p_map[e]:g}*100%={a_map[e] / p_map[e] * 100.0:.2f}%",
                }
                for e in common
            ]
            derived.append({
                "kind": "completion_rate",
                "base_header": headers[pc],
                "target_header": headers[ac],
                "overall_rate_pct": round(tot_a / tot_p * 100.0, 2) if tot_p > 0 else None,
                "overall_formula": f"{tot_a:g}/{tot_p:g}*100%={tot_a / tot_p * 100.0:.2f}%" if tot_p > 0 else "",
                "items": items,
            })

    # Detect explicit before/after or year-pair columns (e.g. 2025年 vs 2026年, 改造前 vs 改造后)
    pair_candidates: list[tuple[int, int]] = []
    for i, c1 in enumerate(sorted(parsed_col_vals)):
        for c2 in sorted(parsed_col_vals)[i + 1 :]:
            h1, h2 = headers[c1], headers[c2]
            if ("前" in h1 and "后" in h2) or ("上年" in h1 and "本年" in h2) or ("去年" in h1 and "今年" in h2) or ("同期" in h1 and "本期" in h2):
                pair_candidates.append((c1, c2))
            else:
                y1 = re.search(r"(20\d{2})", h1)
                y2 = re.search(r"(20\d{2})", h2)
                if y1 and y2 and int(y2.group(1)) == int(y1.group(1)) + 1:
                    s1 = re.sub(r"20\d{2}", "", h1)
                    s2 = re.sub(r"20\d{2}", "", h2)
                    if s1 == s2:
                        pair_candidates.append((c1, c2))
    for c1, c2 in pair_candidates[:2]:
        m1 = {ent: (v, u) for ent, v, u in parsed_col_vals[c1]}
        m2 = {ent: (v, u) for ent, v, u in parsed_col_vals[c2]}
        is_pct_pair = bool(_RATE_HDR_RE.search(headers[c1]) or _RATE_HDR_RE.search(headers[c2]))
        common = [ent for ent, _, _ in parsed_col_vals[c1] if ent in m2]
        if not common:
            continue
        if is_pct_pair:
            items = [
                {
                    "entity": e,
                    "delta_pp": round(m2[e][0] - m1[e][0], 2),
                    "formula": f"{m2[e][0]:g}%-{m1[e][0]:g}%={m2[e][0] - m1[e][0]:+.2f}个百分点",
                }
                for e in common
            ]
            derived.append({
                "kind": "percentage_point_delta",
                "base_header": headers[c1],
                "target_header": headers[c2],
                "items": items,
            })
        else:
            valid = [e for e in common if abs(m1[e][0]) > 1e-12]
            if valid:
                tot1 = sum(m1[e][0] for e in valid)
                tot2 = sum(m2[e][0] for e in valid)
                items = [
                    {
                        "entity": e,
                        "growth_pct": round((m2[e][0] - m1[e][0]) / m1[e][0] * 100.0, 2),
                        "formula": f"({m2[e][0]:g}-{m1[e][0]:g})/{m1[e][0]:g}*100%={(m2[e][0] - m1[e][0]) / m1[e][0] * 100.0:+.2f}%",
                    }
                    for e in valid
                ]
                derived.append({
                    "kind": "period_growth_pct",
                    "base_header": headers[c1],
                    "target_header": headers[c2],
                    "overall_growth_pct": round((tot2 - tot1) / tot1 * 100.0, 2) if abs(tot1) > 1e-12 else None,
                    "overall_formula": f"({tot2:g}-{tot1:g})/{tot1:g}*100%={(tot2 - tot1) / tot1 * 100.0:+.2f}%" if abs(tot1) > 1e-12 else "",
                    "items": items,
                })

    return {
        "entity_count": len(detail_rows),
        "columns": col_stats,
        "derived_comparisons": derived,
    }


def advise_placement(table: dict[str, Any]) -> dict[str, Any]:
    """Recommend prose vs inline table vs portrait/landscape attachment and unit header strategy."""
    headers: list[str] = table.get("headers") or []
    rows: list[list[str]] = table.get("rows") or []
    ncols = len(headers)
    first_col_is_seq = bool(headers and _SEQ_HDR_RE.match(headers[0].strip()))
    data_rows = [
        r for r in rows
        if _match_label_col(r, _ANY_SUMMARY_RE, first_col_is_seq=first_col_is_seq, use_search=True) < 0
    ]
    n_entities = len(data_rows)
    n_metrics = max(0, ncols - (2 if first_col_is_seq else 1))

    if n_entities < 3 and n_metrics < 3:
        rec = "prose_only"
        reason = f"仅 {n_entities} 个主体 × {n_metrics} 项指标，宜直接写入正文段落，无需强行制表。"
    elif ncols >= 6:
        rec = "attachment_landscape"
        reason = f"共 {ncols} 列（≥6列宽表），建议移作另面附件并按 GB/T 9704 §8 横排。"
    elif n_entities > 15:
        rec = "attachment_portrait"
        reason = f"共 {n_entities} 行明细（>15行跨页长表），建议移作另面竖排附件，正文提炼核心结论。"
    else:
        rec = "inline_body"
        reason = f"共 {ncols} 列 × {n_entities} 行，符合正文嵌表范围（≤5列且≤15行）。"

    # Check whether all numeric headers share one identical unit
    hdr_units = [_header_unit(h) for h in headers if _header_unit(h)]
    if len(hdr_units) >= 2 and len(set(hdr_units)) == 1:
        unit_strategy = f"全表计量单位一致（{hdr_units[0]}），可置于表右上角单列“单位：{hdr_units[0]}”。"
    else:
        unit_strategy = "各列计量单位不同或无统一单位，建议在对应列头括注单位（如“金额（万元）”）。"

    return {
        "columns": ncols,
        "data_rows": n_entities,
        "recommendation": rec,
        "reason": reason,
        "unit_strategy": unit_strategy,
    }


def to_markdown(table: dict[str, Any]) -> str:
    """Export cleaned standard Markdown pipe table ready for drafts or `build_docx.py`."""
    headers: list[str] = table.get("headers") or []
    rows: list[list[str]] = table.get("rows") or []
    if not headers:
        return ""
    ncols = len(headers)
    first_col_is_seq = bool(_SEQ_HDR_RE.match(headers[0].strip()))

    seps: list[str] = []
    for c_i in range(ncols):
        hdr = headers[c_i].strip()
        vals = [
            r[c_i].strip()
            for r in rows
            if c_i < len(r)
            and r[c_i].strip()
            and not _PLACEHOLDER_RE.fullmatch(r[c_i].strip())
            and _match_label_col(r, _ANY_SUMMARY_RE, first_col_is_seq=first_col_is_seq, use_search=True) < 0
        ]
        if _SEQ_HDR_RE.match(hdr) or (c_i == 0 and first_col_is_seq):
            seps.append(":---:")
        elif vals and sum(1 for v in vals if _parse_number(v) is not None) * 5 >= len(vals) * 3:
            seps.append("---:")
        elif vals and all(_DATE_RE.match(v) or len(v) <= 5 for v in vals):
            seps.append(":---:")
        else:
            seps.append(":---")

    def _fmt_cell(val: str) -> str:
        s = val.strip()
        m_acc = _ACCOUNTING_NEG_RE.match(s)
        if m_acc:
            s = f"-{m_acc.group(1)}{m_acc.group(2) or ''}"
        s = s.replace("|", r"\|").replace("\n", "<br>")
        return s if s else "—"

    out_lines: list[str] = []
    if table.get("caption"):
        out_lines.append(str(table["caption"]).strip())
    if table.get("unit"):
        u = str(table["unit"]).strip()
        out_lines.append(u if u.startswith("单位") else f"单位：{u}")
    out_lines.append("| " + " | ".join(_fmt_cell(h) for h in headers) + " |")
    out_lines.append("| " + " | ".join(seps) + " |")
    for r in rows:
        cells = [_fmt_cell(r[i] if i < len(r) else "") for i in range(ncols)]
        out_lines.append("| " + " | ".join(cells) + " |")
    for fn in table.get("footnotes") or []:
        out_lines.append(str(fn).strip())
    return "\n".join(out_lines)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", default="-", help="输入文件路径（.xlsx/.csv/.tsv/.md/.txt），或传 '-' 从 stdin 读取。")
    parser.add_argument("--stdin", action="store_true", help="显式从 UTF-8 stdin 读取表格文本（零落盘）。")
    parser.add_argument("--sheet", help=".xlsx 目标工作表名称或 0 基序号（默认首个工作表）。")
    parser.add_argument("--to-markdown", action="store_true", help="仅输出清洗后的标准 Markdown 管道表。")
    parser.add_argument("--fail-on-error", action="store_true", help="发现高危算账或量纲冲突时返回非零退出码 1。")
    args = parser.parse_args(argv)

    try:
        if args.stdin or args.input == "-":
            raw = sys.stdin.read().lstrip("\ufeff")
            table = load_text_table(raw)
        else:
            p = Path(args.input)
            if not p.is_file():
                raise FileNotFoundError(f"输入文件不存在: {p}")
            suf = p.suffix.lower()
            if suf == ".xlsx":
                table = load_xlsx(p, sheet=args.sheet)
            elif suf in {".csv", ".tsv"}:
                table = load_csv(p)
            else:
                table = load_text_table(p.read_bytes().decode("utf-8-sig", errors="replace"))

        if args.to_markdown:
            print(to_markdown(table))
            return 0

        audit = audit_table(table)
        summary = summarize_table(table)
        placement = advise_placement(table)
        payload = {
            "ok": audit["ok"],
            "source_type": table["source_type"],
            "sheet": table["sheet"],
            "available_sheets": table["available_sheets"],
            "caption": table["caption"],
            "unit": table["unit"],
            "headers": table["headers"],
            "row_count": len(table["rows"]),
            "placement_advice": placement,
            "audit": audit,
            "summary": summary,
            "markdown_table": to_markdown(table),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        if args.fail_on_error and not audit["ok"]:
            return 1
        return 0
    except BrokenPipeError:
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
