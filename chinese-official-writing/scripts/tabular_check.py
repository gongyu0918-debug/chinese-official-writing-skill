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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _cli_errors import (  # noqa: E402
    check_text_length,
    decode_utf8_stdin_bytes,
    diagnose_ooxml_file,
    format_cli_error,
    read_limited_bytes,
)

_XLSX_MAX_PART_BYTES = 20 * 1024 * 1024
_XLSX_MAX_TOTAL_BYTES = 60 * 1024 * 1024
_XLSX_MAX_COMPRESSION_RATIO = 100
_XLSX_MAX_COLS = 16384
_XLSX_MAX_ROWS = 100_000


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


def _has_dtd_payload(raw: bytes) -> bool:
    lower = raw.lower()
    if b"<!doctype" in lower or b"<!entity" in lower:
        return True
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            decoded = raw.decode("utf-16", errors="ignore").lower()
            if "<!doctype" in decoded or "<!entity" in decoded:
                return True
        except UnicodeError:
            return False
    return False


def _safe_read_zip_xml(zf: zipfile.ZipFile, name: str, total_budget: list[int]) -> ET.Element:
    info = zf.getinfo(name)
    if info.file_size > _XLSX_MAX_PART_BYTES:
        raise ValueError(f"表格部件过大（超过限制）: {name}")
    if info.compress_size > 0 and (info.file_size / info.compress_size) > _XLSX_MAX_COMPRESSION_RATIO:
        raise ValueError(f"表格部件压缩比异常: {name}")
    if info.compress_size == 0 and info.file_size > _XLSX_MAX_PART_BYTES:
        raise ValueError(f"表格部件过大: {name}")
    total_budget[0] += info.file_size
    if total_budget[0] > _XLSX_MAX_TOTAL_BYTES:
        raise ValueError("表格压缩包累计解压体积超过安全上限")
    raw = zf.read(name)
    if len(raw) > _XLSX_MAX_PART_BYTES:
        raise ValueError(f"表格部件实际大小超过限制: {name}")
    if _has_dtd_payload(raw):
        raise ValueError(f"表格 XML 含不安全 DTD 声明，已拒绝解析: {name}")
    return ET.fromstring(raw)
_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_CHAT_NOISE_RE = re.compile(r"^(?:【[^】]{1,24}(?:群|记录|回复|转发|微信|钉钉)[^】]{0,16}】|收到回复.*|OK\s*)$", re.IGNORECASE)
_CAPTION_RE = re.compile(r"^(?:附?表\s*[\d一二三四五六七八九十]+|表[：:])")
_UNNUMBERED_CAPTION_RE = re.compile(
    r"^(?!附件|附表|注[：:]|备注[：:]|说明[：:]|[一二三四五六七八九十]+、|（[一二三四五六七八九十\d]+）|\(\d+\)|\d+[\.．、])"
    r"[^。！？；;：:，,\n]{3,38}(?:表|清单|台账|目录|一览|名册|明细)(?:[（(][^）)\n]{1,10}[）)])?$"
)
_UNIT_LINE_RE = re.compile(r"^[（(]?[ \t]*单位[ \t]*[：:][ \t]*([^。！？\n]{1,24}?)[ \t]*[）)]?$")
_FOOTNOTE_RE = re.compile(r"^(?:注(?:\d+)?|备注)[：:]")
_HDR_PAREN_RE = re.compile(r"\(([^()]{1,12})\)")
_HDR_UNIT_RE = re.compile(r"[（(](?:单位[：:]\s*)?([^）)]{1,14})[）)]")
_SEQ_HDR_RE = re.compile(r"^(?:序号|编号|项次|代码|年份|年度|期号|组别|批次)$")
_MEAN_OR_INTENSITY_HDR_RE = re.compile(
    r"(?:均值|均价|单价|平均|人均|户均|场均|案均|亩均|日均|月均|年均|车均|生均|师均|床均|店均|企均|"
    r"次均|例均|件均|笔均|台均|项均|"
    r"每(?:人|户|家|亩|场|案|车|生|师|床|店|企|台|套|件|次|日|天|月|年|吨|公里|平方米|㎡|位|名|项|个)|"
    r"强度|密度|指数|系数|PUE|得分|评分|单位(?:面积|能耗|成本|造价))"
)


_STOCK_POINT_HDR_RE = re.compile(
    r"(?:月末|期末|季末|年末|时点).{0,4}(?:库存|存量|余额|结余|结存|人数|台数|数量|户数)"
)
_STOCK_NOUN_HDR_RE = re.compile(r"(?:库存|存量|余额|结余|结存|在岗|实有|现存)")
_TIME_PERIOD_ROW_RE = re.compile(
    r"^(?:(?:19|20)\d{2}年?(?:第?[一二三四1-4]季度|上半年|下半年|\d{1,2}月份?)?|第?[一二三四1-4]季度|\d{1,2}月份?|上半年|下半年|上月|本月|期初|期末)$"
)


def _is_snapshot_column(header: str, detail_rows: list[list[str]], entity_col: int) -> bool:
    """Detect point-in-time snapshot/stock columns (e.g. 月末库存 across months) that must not be summed."""
    if _STOCK_POINT_HDR_RE.search(header):
        return True
    if _STOCK_NOUN_HDR_RE.search(header) and detail_rows:
        labels = [
            (r[entity_col].strip() if entity_col < len(r) else "")
            for r in detail_rows
        ]
        non_empty_lbls = [lb for lb in labels if lb]
        if non_empty_lbls:
            time_hits = sum(1 for lb in non_empty_lbls if _TIME_PERIOD_ROW_RE.match(lb))
            if time_hits >= 2 and (time_hits / len(non_empty_lbls)) >= 0.6:
                return True
    return False


def _decimal_places(raw: str) -> int:
    s = raw.strip().replace(",", "").replace("，", "")
    m = re.search(r"\d+(?:\.(\d+))?", s)
    return len(m.group(1)) if (m and m.group(1)) else 0


def _is_non_additive_metric(header: str, eff_unit: str = "") -> bool:
    """Detect mean/intensity/per-unit ratio columns whose rows cannot be summed for an aggregate total or overall rate."""
    if _MEAN_OR_INTENSITY_HDR_RE.search(header):
        return True
    u = eff_unit.strip()
    if "/" in u or "／" in u or u.startswith("每"):
        return True
    for raw_hu in _HDR_UNIT_RE.findall(header):
        hu = raw_hu.strip()
        if "/" in hu or "／" in hu or hu.startswith("每"):
            return True
    return False
_NON_PCT_RATE_HDR_RE = re.compile(r"(?:功率|频率|速率|分辨率|刷新率|采样率|波特率|心率|汇率|倍率|斜率|曲率|折射率|热导率|电导率)")
_NON_SUM_HDR_RE = re.compile(
    r"(?:序号|单价|均价|占比|比例|比重|百分比|完成率|执行率|增长率|净利率|毛利率|成功率|可靠率|满意率|合格率|达标率|覆盖率|整改率|销号率|办结率|%|同比|环比|增幅|均值|平均|人均|户均|场均|案均|亩均|日均|月均|年均|车均|次均|例均|件均|笔均|台均|项均|标准|编码|编号|年份|日期|时间|周期|年限|电话|PUE)"
)
_BOUNDED_RATE_HDR_RE = re.compile(
    r"(?:占比|比重|比例|百分比|住院率|缺编率|空置率|入住率|上线率|在岗率|出勤率|"
    r"合格率|满意率|达标率|覆盖率|办结率|销号率|整改率|通过率|签约率|开工率|竣工率|"
    r"应用率|普及率|参保率|就业率|升学率|治愈率|好转率|有效率|准确率|完整率|及时率|知晓率|参与率)"
)
_UNBOUNDED_RATE_HDR_RE = re.compile(
    r"(?:增长率|增速|同比|环比|增幅|降幅|完成率|执行率|进度|倍率|倍数|收益率|回报率|负债率|周转率|利用效率|翻番)"
)
_PCT_HDR_RE = re.compile(r"(?:占比|比例|比重|百分比)")
_RATE_HDR_RE = re.compile(r"(?:完成率|执行率|增长率|净利率|毛利率|成功率|可靠率|满意率|合格率|达标率|覆盖率|整改率|销号率|办结率|通过率|签约率|开工率|竣工率|率|%|％|同比|环比|增幅)")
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
_SUMMARY_ROW_RE = re.compile(
    r"^(?:(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）|\d+[.、])?[ \t]{0,4})?"
    r"(?:(?:全[市省区县镇]|项目|年度|总|分项|板块|区域|类别|本页|以上|各项|[^（）()：:\n]{0,8})?"
    r"(?:合[ \t]{0,2}计|总[ \t]{0,2}计|小[ \t]{0,2}计|分[ \t]{0,2}计|汇[ \t]{0,2}总))"
    r"(?:[（(][^）)]{1,16}[）)])?[：:]?$"
)
_SUBITEM_ROW_RE = re.compile(r"^(?:[（(]?\s*(?:其中|含|另含|包括)\s*[：:）)]|(?:其中|含)[　\s])")
_PLACEHOLDER_RE = re.compile(r"^(?:[—\-–/]+|无|略|空)$")
_PENDING_RE = re.compile(r"(?:【待(?:补|核|定)|待补|待定|待核|待填|待测)")
_DATE_RE = re.compile(r"^\d{4}年\d{1,2}月\d{1,2}日前?$")
_TIMEFRAME_RE = re.compile(r"(?:20\d{2}年?(?:第?[一二三四1-4]季度|上半年|下半年|前[二三]季度|\d{1,2}月)?|上年|去年|本年|今年|同期|上期|本期|上月|本月|改造前|改造后)")
_MONEY_UNIT_RE = re.compile(r"(亿元|万元|千元|元)")
_QTY_SCALE_RE = re.compile(r"([亿万千百])(?:台|套|件|辆|顶|个|项|处|座|条|家|户|人|名|亩|公顷|平方米|㎡)?")
_ACCOUNTING_NEG_RE = re.compile(r"^\([ \t]{0,8}(?:[¥￥][ \t]{0,4})?(\d[\d,，]{0,24}(?:\.\d{1,8})?)[ \t]{0,8}(?:([%％]|亿元|万元|千元|元)[ \t]{0,8})?\)$")
_NUM_RE = re.compile(
    r"^[ \t]{0,8}(?:[¥￥][ \t]{0,4})?([+\-−–]?\d[\d,，]{0,24}(?:\.\d{1,8})?)[ \t]{0,8}"
    r"(?:(亿元|万元|千元|元|万千瓦时|千瓦时|kWh|MWh|GWh|MW|kW|吨标煤|吨|"
    r"[亿万千百]?(?:台|套|件|辆|顶|个|项|处|座|条|家|户|人|人次|名|部|亩|公顷|平方米|㎡|次|分钟|小时|天|日)|%|％)[ \t]{0,8})?$"
)
_CELL_REF_RE = re.compile(r"^([A-Z]{1,3})(\d{1,7})$")
_PLAN_HDR_RE = re.compile(r"(?:年初预算|计划|目标|预算额|预算|核准)")
_ACTUAL_HDR_RE = re.compile(r"(?:实际执行|实际完成|实际|已完成|已完工|完成(?!率)|落实(?!率)|执行(?!率)|支出|拨付)")
_PREV_HDR_RE = re.compile(r"(?:上年|去年|同期|上期|上月|上季度|改造前|基期|20\d{2})")
_CURR_HDR_RE = re.compile(r"(?:本年|今年|本期|本月|本季度|改造后|现期|20\d{2})")


def _money_scale(unit: str) -> float | None:
    return {"元": 1.0, "千元": 1000.0, "万元": 10000.0, "亿元": 100000000.0}.get(unit)


def _unit_dim_and_scale(unit: str) -> tuple[str, float] | None:
    """Return canonical (dimension, scale_to_base) for cross-column unit normalization."""
    u = unit.strip().replace("％", "%")
    if not u:
        return None
    if u == "%":
        return ("percent", 1.0)
    ms = _money_scale(u)
    if ms is not None:
        return ("money", ms)
    fixed: dict[str, tuple[str, float]] = {
        "克": ("mass", 1e-3),
        "g": ("mass", 1e-3),
        "公斤": ("mass", 1.0),
        "千克": ("mass", 1.0),
        "kg": ("mass", 1.0),
        "吨": ("mass", 1e3),
        "万吨": ("mass", 1e7),
        "吨标煤": ("coal", 1.0),
        "平方米": ("area", 1.0),
        "㎡": ("area", 1.0),
        "万平方米": ("area", 1e4),
        "公顷": ("area", 1e4),
        "亩": ("area", 666.6666667),
        "米": ("length", 1.0),
        "m": ("length", 1.0),
        "千米": ("length", 1e3),
        "公里": ("length", 1e3),
        "km": ("length", 1e3),
        "千瓦时": ("energy", 1.0),
        "kWh": ("energy", 1.0),
        "万千瓦时": ("energy", 1e4),
        "MWh": ("energy", 1e3),
        "GWh": ("energy", 1e6),
        "kW": ("power", 1.0),
        "千瓦": ("power", 1.0),
        "MW": ("power", 1e3),
        "兆瓦": ("power", 1e3),
        "万千瓦": ("power", 1e4),
        "GW": ("power", 1e6),
        "W": ("power", 1e-3),
    }
    if u in fixed:
        return fixed[u]
    m_cnt = re.fullmatch(
        r"([亿万千百])?(台|套|件|辆|顶|个|项|处|座|条|家|户|人|人次|名|部|次|家次|张|份|批|篇)",
        u,
    )
    if m_cnt:
        prefix = m_cnt.group(1) or ""
        noun = m_cnt.group(2)
        scale = {"": 1.0, "百": 1e2, "千": 1e3, "万": 1e4, "亿": 1e8}[prefix]
        return (f"count:{noun}", scale)
    return (f"raw:{u}", 1.0)


def _unit_conversion_factor(src_unit: str, dst_unit: str, *, allow_one_empty: bool = False) -> float | None:
    """Return multiplier converting a value in src_unit to dst_unit, or None if incompatible."""
    s = src_unit.strip().replace("％", "%")
    d = dst_unit.strip().replace("％", "%")
    if s == d:
        return 1.0
    if not s or not d:
        if allow_one_empty and "%" not in (s, d):
            return 1.0
        return None
    ds = _unit_dim_and_scale(s)
    dd = _unit_dim_and_scale(d)
    if ds is None or dd is None or ds[0] != dd[0]:
        return None
    return ds[1] / dd[1]


def _is_percentage_col(header: str, eff_unit: str) -> bool:
    """Return True only when a column genuinely represents percentages/rates, never physical units like MW/kW or 功率."""
    u = eff_unit.strip().replace("％", "%")
    if u == "%":
        return True
    if u:
        return False
    if _NON_PCT_RATE_HDR_RE.search(header):
        return False
    return bool(_RATE_HDR_RE.search(header) or _PCT_HDR_RE.search(header))


def _header_period_window(header: str) -> str:
    """Extract sub-year statistical window so full-year vs single-quarter columns are never falsely compared."""
    h = _HDR_UNIT_RE.sub("", header)
    m_pre_q = re.search(r"前([二三23])季度", h)
    if m_pre_q:
        return f"PRE_Q{ {'二': '2', '三': '3'}.get(m_pre_q.group(1), m_pre_q.group(1)) }"
    m_q = re.search(r"第?([一二三四1-4])季度", h)
    if m_q:
        return f"Q{ {'一': '1', '二': '2', '三': '3', '四': '4'}.get(m_q.group(1), m_q.group(1)) }"
    if "上半年" in h:
        return "H1"
    if "下半年" in h:
        return "H2"
    m_mr = re.search(r"(\d{1,2})[ \t]{0,2}[-—~～至到][ \t]{0,2}(\d{1,2})月", h)
    if m_mr:
        return f"M{int(m_mr.group(1))}-{int(m_mr.group(2))}"
    m_m = re.search(r"(\d{1,2})月", h)
    if m_m:
        return f"M{int(m_m.group(1))}"
    if "上月" in h or "本月" in h:
        return "M_REL"
    if "上季度" in h or "本季度" in h:
        return "Q_REL"
    return "FULL"


def _header_metric_stem(header: str) -> str:
    """Strip time markers, parenthesized units, and punctuation to compare underlying metric names."""
    s = _HDR_UNIT_RE.sub("", header)
    s = re.sub(
        r"(?:20\d{2}年?(?:全年度?|第?[一二三四1-4]季度|上半年|下半年|前[二三23]季度|\d{1,2}[ \t]{0,2}[-—~～至到][ \t]{0,2}\d{1,2}月|\d{1,2}月)?|"
        r"全年度?|上年同期|去年同期|上年|去年|本年|今年|同期|上期|本期|上月|本月|上季度|本季度|基期|现期|改造前|改造后|前|后)",
        "",
        s,
    )
    return re.sub(r"[\s（）()：:、,，\-—]+", "", s)


def _header_relative_period(header: str) -> str:
    """Detect relative time bucket (prev vs curr) so 上年计划 vs 本年实际 is never paired."""
    h = _HDR_UNIT_RE.sub("", header)
    if re.search(r"上年同期|去年同期|上年|去年|同期|上期|基期|上月|上季度|改造前", h):
        return "PREV"
    if re.search(r"本年|今年|本期|现期|本月|本季度|改造后", h):
        return "CURR"
    return ""


def _plan_actual_compatible(plan_hdr: str, actual_hdr: str) -> bool:
    """Verify plan and actual columns share compatible time period and underlying metric (blocking cross-year/cross-period or metric mismatch)."""
    p_years = re.findall(r"20\d{2}", plan_hdr)
    a_years = re.findall(r"20\d{2}", actual_hdr)
    if p_years and a_years and p_years != a_years:
        return False
    p_rel = _header_relative_period(plan_hdr)
    a_rel = _header_relative_period(actual_hdr)
    if p_rel and a_rel and p_rel != a_rel:
        return False
    p_win = _header_period_window(plan_hdr)
    a_win = _header_period_window(actual_hdr)
    if p_win != a_win and (p_win != "FULL" or a_win != "FULL"):
        # Allow e.g. 年初预算 vs 实际支出 (both FULL), block mismatched sub-year windows like Q1 vs FULL or H1 vs Q1
        return False
    p_base = _header_metric_stem(plan_hdr)
    a_base = _header_metric_stem(actual_hdr)
    p_stem = re.sub(r"(?:年初预算|预算额|预算|计划|目标|核准|拟定|指标|额度|任务)", "", p_base)
    a_stem = re.sub(r"(?:实际执行|实际完成|实际|已完成|已完工|已执行|完成|执行|拨付)", "", a_base)
    if p_stem == a_stem:
        return True
    # Allow classic fiscal pairing: 年初预算/预算 -> 实际支出 (only when plan side does not name an incompatible metric like 收入)
    if not p_stem and a_stem in {"支出", "资金", "经费", "投资", "金额", "数", "量"}:
        return True
    if not a_stem and p_stem in {"支出", "收入", "资金", "经费", "投资", "金额", "数", "量", "项目数", "任务数", "人数", "户数", "个数", "件数"}:
        return True
    money_syns = {"资金", "经费", "金额", "费用"}
    if p_stem in money_syns and a_stem in money_syns:
        return True
    return False


def _is_xlsx_percent_fmt(num_fmt_id: int, custom_fmts: dict[int, str]) -> bool:
    """Detect OOXML built-in (9, 10) or custom percentage number format codes."""
    if num_fmt_id in (9, 10):
        return True
    code = custom_fmts.get(num_fmt_id, "")
    if not code:
        return False
    cleaned = re.sub(r'"[^"]*"', "", code)
    cleaned = re.sub(r"\\.", "", cleaned)
    return "%" in cleaned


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
        try:
            v = -float(m_acc.group(1).replace(",", "").replace("，", ""))
        except ValueError:
            return None
        if not math.isfinite(v):
            return None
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
    if not math.isfinite(v):
        return None
    u = (m.group(2) or "").replace("％", "%")
    return v, u, False


def _header_unit(header: str) -> str:
    matches = _HDR_UNIT_RE.findall(header)
    if not matches:
        return ""
    return matches[-1].strip().replace("％", "%")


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
        total_budget = [0]

        # Shared strings table
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = _safe_read_zip_xml(zf, "xl/sharedStrings.xml", total_budget)
            for si in ss_root.findall(f"{{{main_ns}}}si"):
                parts = [t.text or "" for t in si.iter(f"{{{main_ns}}}t")]
                shared_strings.append("".join(parts))

        # Styles table (for percentage number formats so 0.2 -> 20% instead of raw 0.2)
        custom_numfmts: dict[int, str] = {}
        xf_numfmt_ids: list[int] = []
        if "xl/styles.xml" in names:
            try:
                st_root = _safe_read_zip_xml(zf, "xl/styles.xml", total_budget)
                for nf in st_root.findall(f".//{{{main_ns}}}numFmts/{{{main_ns}}}numFmt"):
                    nid = nf.get("numFmtId") or ""
                    fcode = nf.get("formatCode") or ""
                    if nid.isdigit():
                        custom_numfmts[int(nid)] = fcode
                cell_xfs = st_root.find(f"{{{main_ns}}}cellXfs")
                if cell_xfs is not None:
                    for xf in cell_xfs.findall(f"{{{main_ns}}}xf"):
                        nid = xf.get("numFmtId") or "0"
                        xf_numfmt_ids.append(int(nid) if nid.isdigit() else 0)
            except ET.ParseError:
                custom_numfmts.clear()
                xf_numfmt_ids.clear()

        # Workbook sheets & relationships
        wb_root = _safe_read_zip_xml(zf, "xl/workbook.xml", total_budget)
        rel_map: dict[str, str] = {}
        if "xl/_rels/workbook.xml.rels" in names:
            rels_root = _safe_read_zip_xml(zf, "xl/_rels/workbook.xml.rels", total_budget)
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

        sh_root = _safe_read_zip_xml(zf, chosen_path, total_budget)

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
                elif cref:
                    raise ValueError(f"单元格坐标超出 OOXML 安全上限: {cref}")
                else:
                    col_i = cur_col
                if col_i < 0 or col_i >= _XLSX_MAX_COLS:
                    raise ValueError(f"单元格列索引超出 OOXML 上限（16384）: {cref or col_i}")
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
                        s_attr = c_el.get("s") or ""
                        is_pct_cell = (
                            s_attr.isdigit()
                            and int(s_attr) < len(xf_numfmt_ids)
                            and _is_xlsx_percent_fmt(xf_numfmt_ids[int(s_attr)], custom_numfmts)
                        )
                        if is_pct_cell:
                            try:
                                raw_f = float(v_el.text)
                                if math.isfinite(raw_f):
                                    pct_v = round(raw_f * 100.0, 6)
                                    val_txt = f"{_clean_num_str(f'{pct_v:g}')}%"
                                else:
                                    val_txt = _clean_num_str(v_el.text)
                            except ValueError:
                                val_txt = _clean_num_str(v_el.text)
                        else:
                            val_txt = _clean_num_str(v_el.text)
                cells_d[col_i] = val_txt.replace("\r\n", "\n").replace("\r", "\n")
                if col_i > max_col_idx:
                    max_col_idx = col_i
            if any(v.strip() for v in cells_d.values()):
                if len(row_map) >= _XLSX_MAX_ROWS:
                    raise ValueError(f"工作表非空行数超过安全上限（{_XLSX_MAX_ROWS}）")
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
    lines = [ln.rstrip("\r\n") for ln in raw_text.replace("\r\n", "\n").replace("\r", "\n").splitlines()]
    caption: str | None = None
    unit: str | None = None
    footnotes: list[str] = []
    table_lines: list[str] = []
    mode: str | None = None  # "pipe" or "tsv"

    csv_candidates: list[str] = []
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
            if (
                (_CAPTION_RE.match(s) or (len(s) <= 44 and _UNNUMBERED_CAPTION_RE.match(s)))
                and "|" not in s
                and "\t" not in ln
                and "," not in s
            ):
                caption = s
                continue
        if "|" in s:
            if _is_md_table_sep(s):
                mode = "pipe"
                continue
            if mode in {None, "pipe"}:
                mode = "pipe"
                table_lines.append(s)
                continue
        if "\t" in ln and mode in {None, "tsv"}:
            mode = "tsv"
            table_lines.append(ln)
            continue
        if table_lines and _FOOTNOTE_RE.match(s):
            footnotes.append(s)
            continue
        if mode is None and not table_lines:
            if _FOOTNOTE_RE.match(s) and csv_candidates:
                footnotes.append(s)
            elif "," in s:
                csv_candidates.append(ln)

    if not table_lines and len(csv_candidates) >= 2:
        parsed_csv = [
            [_BR_RE.sub("\n", c.strip()) for c in row]
            for row in csv.reader(io.StringIO("\n".join(csv_candidates)))
            if any(c.strip() for c in row)
        ]
        if len(parsed_csv) >= 2 and max(len(r) for r in parsed_csv) >= 2:
            g_cap, g_unit, headers, body, g_fn = _extract_grid_meta_and_header(parsed_csv)
            return {
                "source_type": "csv-text",
                "sheet": None,
                "available_sheets": [],
                "merged_cells": [],
                "caption": caption or g_cap,
                "unit": unit or g_unit,
                "headers": headers,
                "rows": body,
                "footnotes": footnotes + g_fn,
            }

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
        is_sum_r = _match_label_col(row, _SUMMARY_ROW_RE, first_col_is_seq=first_col_is_seq) >= 0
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
                hdr_c = headers[c_i]
                hdr_u_c = _header_unit(hdr_c)
                if (
                    _BOUNDED_RATE_HDR_RE.search(hdr_c)
                    and not _UNBOUNDED_RATE_HDR_RE.search(hdr_c)
                    and (u_str == "%" or hdr_u_c == "%" or hdr_c.endswith("率"))
                ):
                    tol_hi = 100.5 if (is_sum_r and _PCT_HDR_RE.search(hdr_c)) else 100.0 + 1e-6
                    if v_num > tol_hi or v_num < -1e-6:
                        issues.append({
                            "severity": "high",
                            "code": "bounded-rate-out-of-range",
                            "row": r_i,
                            "column": c_i + 1,
                            "header": hdr_c,
                            "value": v_num,
                            "message": f"第{r_i}行/{hdr_c} 数值为 {val}，超出 0%–100% 合理区间，疑似小数点或单位错位。",
                        })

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
        _match_label_col(r, _SUMMARY_ROW_RE, first_col_is_seq=first_col_is_seq) >= 0
        for r in data_rows
    )

    def _check_sum_segment(part_rows: list[list[str]], sum_row: list[str], lbl_col: int, desc: str) -> None:
        if len(part_rows) < 1:
            return
        entity_col_v = 1 if (first_col_is_seq and ncols >= 2) else 0
        for c_i in range(lbl_col + 1, ncols):
            hdr = headers[c_i]
            tot_raw = sum_row[c_i] if c_i < len(sum_row) else ""
            parsed_tot = _parse_number(tot_raw) if c_i < len(sum_row) else None
            if parsed_tot is None:
                continue
            claimed, tot_u, _ = parsed_tot
            is_share = bool(_PCT_HDR_RE.search(hdr))
            is_rate_only = (not is_share) and (tot_u == "%" or bool(_RATE_HDR_RE.search(hdr)))
            if is_rate_only:
                continue
            hdr_u_eff = tot_u or _header_unit(hdr) or str(table.get("unit") or "").strip()
            if not is_share and (
                _NON_SUM_HDR_RE.search(hdr)
                or _is_non_additive_metric(hdr, hdr_u_eff)
                or _is_snapshot_column(hdr, part_rows, entity_col_v)
            ):
                continue
            if is_share and (desc != "合计行" or abs(claimed - 100.0) > 1.0):
                continue
            vals: list[float] = []
            val_dps: list[int] = []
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
                val_dps.append(_decimal_places(cs))
                if pv[1]:
                    units_seen.add(pv[1])
            if not all_ok or len(vals) < 1 or len(units_seen) > 1:
                continue
            calc_sum = sum(vals)
            tot_dp = _decimal_places(tot_raw)
            vals_max_dp = max(val_dps) if val_dps else 0
            if is_share:
                tol = max(0.5, 0.05 * len(vals))
            elif vals_max_dp == 0:
                tol = 1e-6
            else:
                tol = min(0.2, 0.55 * (10.0 ** -vals_max_dp) * len(vals))
                if tot_dp > vals_max_dp:
                    tol = min(tol, 0.55 * (10.0 ** -tot_dp) * len(vals))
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

    if has_total_row and len(data_rows) >= 1 and not has_inter_summary:
        _check_sum_segment(data_rows, last_row, total_label_col, "合计行")
    elif has_inter_summary:
        all_sub = all(
            _match_label_col(r, _SUBTOTAL_ONLY_RE, first_col_is_seq=first_col_is_seq) >= 0
            for r in data_rows
            if _match_label_col(r, _SUMMARY_ROW_RE, first_col_is_seq=first_col_is_seq) >= 0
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
            if _match_label_col(r, _SUMMARY_ROW_RE, first_col_is_seq=first_col_is_seq) >= 0:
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
            q_dp = _decimal_places(r[qc])
            p_dp = _decimal_places(r[pc])
            a_dp = _decimal_places(r[ac])
            if q_dp == 0 and p_dp == 0 and pu == au and q_scale >= 1.0:
                tol = 1e-6
            else:
                tol = max(0.01, 0.55 * (10.0 ** -a_dp))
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
        if _match_label_col(r, _SUMMARY_ROW_RE, first_col_is_seq=first_col_is_seq) < 0
        and _match_label_col(r, _SUBITEM_ROW_RE, first_col_is_seq=first_col_is_seq) < 0
    ]

    col_stats: list[dict[str, Any]] = []
    # Keyed by column index -> {detail_row_index: (display_entity, value, cell_unit)} so duplicate entity names never overwrite
    parsed_col_rows: dict[int, dict[int, tuple[str, float, str]]] = {}
    col_eff_unit: dict[int, str] = {}

    raw_entities = [
        (r[entity_col].strip() if entity_col < len(r) else f"第{idx + 1}行")
        for idx, r in enumerate(detail_rows)
    ]
    ent_counts: dict[str, int] = {}
    for e in raw_entities:
        ent_counts[e] = ent_counts.get(e, 0) + 1
    # Disambiguate duplicate entity names using adjacent text sub-label column (e.g. 单位+项目 -> 甲（场馆）)
    sub_label_col: int | None = None
    if any(cnt > 1 for cnt in ent_counts.values()):
        for cand_c in range(ncols):
            if cand_c == entity_col or _SEQ_HDR_RE.match(headers[cand_c].strip()):
                continue
            sample_vals = [r[cand_c].strip() for r in detail_rows if cand_c < len(r) and r[cand_c].strip()]
            if sample_vals and all(_parse_number(sv) is None for sv in sample_vals):
                sub_label_col = cand_c
                break
    row_labels: list[str] = []
    for idx, r in enumerate(detail_rows):
        base_ent = raw_entities[idx]
        if ent_counts.get(base_ent, 0) > 1:
            sub = r[sub_label_col].strip() if (sub_label_col is not None and sub_label_col < len(r)) else ""
            row_labels.append(f"{base_ent}（{sub}）" if sub else f"{base_ent}（第{idx + 1}行）")
        else:
            row_labels.append(base_ent)

    unit_col_idx: int | None = None
    for cand_u in range(ncols):
        if re.fullmatch(r"(?:计量)?单位", headers[cand_u].strip()):
            unit_col_idx = cand_u
            break
    has_mixed_row_units = False
    if unit_col_idx is not None:
        row_u_vals = {
            r[unit_col_idx].strip()
            for r in detail_rows
            if unit_col_idx < len(r) and r[unit_col_idx].strip() and not _PLACEHOLDER_RE.fullmatch(r[unit_col_idx].strip())
        }
        has_mixed_row_units = len(row_u_vals) > 1

    for c_i in range(ncols):
        hdr = headers[c_i]
        if c_i == entity_col or _SEQ_HDR_RE.match(hdr.strip()):
            continue
        vals: list[tuple[int, str, float, str]] = []
        skipped_pending = 0
        for r_i, r in enumerate(detail_rows):
            ent = row_labels[r_i]
            cs = r[c_i].strip() if c_i < len(r) else ""
            if not cs or _PLACEHOLDER_RE.fullmatch(cs):
                continue
            if _PENDING_RE.search(cs):
                skipped_pending += 1
                continue
            pv = _parse_number(cs)
            if pv is not None:
                vals.append((r_i, ent, pv[0], pv[1]))
        if len(vals) < 2:
            continue
        hdr_unit = _header_unit(hdr) or str(table.get("unit") or "").strip()
        cell_eff_units = {(u or hdr_unit) for _, _, _, u in vals if (u or hdr_unit)}
        unit_disp = hdr_unit or (next(iter(cell_eff_units), "") if len(cell_eff_units) == 1 else "")
        norm_vals: list[tuple[int, str, float, str]] = []
        if len(cell_eff_units) <= 1:
            unit_disp = next(iter(cell_eff_units), "") or hdr_unit
            norm_vals = [(r_i, ent, v, u or unit_disp) for r_i, ent, v, u in vals]
        else:
            target_u = hdr_unit or next((u for _, _, _, u in vals if u), "")
            if not target_u:
                continue
            convertible = True
            for r_i, ent, v, u in vals:
                src_u = u or hdr_unit
                conv_cell = _unit_conversion_factor(src_u, target_u, allow_one_empty=False)
                if conv_cell is None:
                    convertible = False
                    break
                norm_vals.append((r_i, ent, v * conv_cell, target_u))
            if not convertible:
                continue
            unit_disp = target_u
        is_rate = _is_percentage_col(hdr, unit_disp)
        is_mean_col = _is_non_additive_metric(hdr, unit_disp)
        nums = [v for _, _, v, _ in norm_vals]
        total_v = sum(nums)
        mean_v = total_v / len(nums)
        _, max_ent, max_v, _ = max(norm_vals, key=lambda x: x[2])
        _, min_ent, min_v, _ = min(norm_vals, key=lambda x: x[2])
        parsed_col_rows[c_i] = {r_i: (ent, v, u) for r_i, ent, v, u in norm_vals}
        col_eff_unit[c_i] = unit_disp
        is_mixed_qty = bool(has_mixed_row_units and _QTY_HDR_RE.search(hdr) and not _header_unit(hdr))
        is_snapshot = _is_snapshot_column(hdr, detail_rows, entity_col)
        is_non_add = is_rate or is_mean_col or bool(_PRICE_HDR_RE.search(hdr)) or is_mixed_qty or is_snapshot
        stat: dict[str, Any] = {
            "column": c_i + 1,
            "header": hdr,
            "unit": unit_disp,
            "count": len(nums),
            "max": {"entity": max_ent, "value": round(max_v, 4)},
            "min": {"entity": min_ent, "value": round(min_v, 4)},
        }
        if not is_rate:
            stat["mean"] = round(mean_v, 4)
        if is_non_add:
            stat["non_additive"] = True
        if skipped_pending > 0:
            stat["skipped_pending_rows"] = skipped_pending
        if not is_non_add:
            stat["sum"] = round(total_v, 4)
            if total_v > 0 and all(v >= 0 for v in nums):
                stat["shares"] = [
                    {
                        "entity": ent,
                        "value": round(v, 4),
                        "share_pct": round(v / total_v * 100.0, 2),
                        "formula": f"{v:g}/{total_v:g}*100%={v / total_v * 100.0:.2f}%",
                    }
                    for _, ent, v, _ in norm_vals
                ]
        col_stats.append(stat)

    # Derived comparisons: Plan vs Actual (execution rate) & Period-over-Period (YoY/MoM or percentage points)
    derived: list[dict[str, Any]] = []
    plan_cols = [c for c in parsed_col_rows if _PLAN_HDR_RE.search(headers[c]) and not _ACTUAL_HDR_RE.search(headers[c]) and not _is_percentage_col(headers[c], col_eff_unit.get(c, ""))]
    actual_cols = [c for c in parsed_col_rows if _ACTUAL_HDR_RE.search(headers[c]) and not _is_percentage_col(headers[c], col_eff_unit.get(c, ""))]
    if len(plan_cols) == 1 and len(actual_cols) == 1:
        pc, ac = plan_cols[0], actual_cols[0]
        p_unit, a_unit = col_eff_unit.get(pc, ""), col_eff_unit.get(ac, "")
        conv = _unit_conversion_factor(a_unit, p_unit, allow_one_empty=True) if _plan_actual_compatible(headers[pc], headers[ac]) else None
        if conv is not None:
            p_rows = parsed_col_rows[pc]
            a_rows = parsed_col_rows[ac]
            paired_rows = [r_i for r_i in range(len(detail_rows)) if r_i in p_rows and r_i in a_rows and p_rows[r_i][1] > 0]
            if paired_rows:
                tot_p = sum(p_rows[r_i][1] for r_i in paired_rows)
                tot_a = sum(a_rows[r_i][1] * conv for r_i in paired_rows)
                items = []
                for r_i in paired_rows:
                    ent = p_rows[r_i][0]
                    pv_val = p_rows[r_i][1]
                    av_raw = a_rows[r_i][1]
                    av_val = av_raw * conv
                    rate = round(av_val / pv_val * 100.0, 2)
                    if abs(conv - 1.0) > 1e-12:
                        f_str = f"{av_val:g}{p_unit}({av_raw:g}{a_unit})/{pv_val:g}{p_unit}*100%={av_val / pv_val * 100.0:.2f}%"
                    else:
                        f_str = f"{av_val:g}/{pv_val:g}*100%={av_val / pv_val * 100.0:.2f}%"
                    items.append({"entity": ent, "rate_pct": rate, "formula": f_str})
                full_coverage = len(paired_rows) == len(detail_rows)
                is_non_additive_comp = _is_non_additive_metric(headers[pc], p_unit) or _is_non_additive_metric(headers[ac], a_unit)
                allow_overall_comp = full_coverage and tot_p > 0 and not is_non_additive_comp
                comp_entry: dict[str, Any] = {
                    "kind": "completion_rate",
                    "base_header": headers[pc],
                    "target_header": headers[ac],
                    "unit_normalized": p_unit or a_unit,
                    "covered_rows": len(paired_rows),
                    "total_rows": len(detail_rows),
                    "partial_coverage": not full_coverage,
                    "overall_rate_pct": round(tot_a / tot_p * 100.0, 2) if allow_overall_comp else None,
                    "overall_formula": f"{tot_a:g}/{tot_p:g}*100%={tot_a / tot_p * 100.0:.2f}%" if allow_overall_comp else "",
                    "items": items,
                }
                if is_non_additive_comp:
                    comp_entry["non_additive_note"] = "均值/强度类指标各行不可直接加总，不输出总体完成率，仅保留分项执行比。"
                elif not full_coverage and tot_p > 0:
                    comp_entry["covered_only_rate_pct"] = round(tot_a / tot_p * 100.0, 2)
                    comp_entry["covered_only_formula"] = f"{tot_a:g}/{tot_p:g}*100%={tot_a / tot_p * 100.0:.2f}%"
                    comp_entry["coverage_note"] = f"仅 {len(paired_rows)}/{len(detail_rows)} 行计划与实际数据齐全，整体完成率留空以防将局部已填报比例误作全盘完成率。"
                derived.append(comp_entry)

    # Detect explicit before/after or year-pair columns with matching metric stem & compatible units
    pair_candidates: list[tuple[int, int]] = []
    for i, c1 in enumerate(sorted(parsed_col_rows)):
        for c2 in sorted(parsed_col_rows)[i + 1 :]:
            h1, h2 = headers[c1], headers[c2]
            is_time_pair = False
            if ("前" in h1 and "后" in h2) or ("上年" in h1 and "本年" in h2) or ("去年" in h1 and "今年" in h2) or ("同期" in h1 and "本期" in h2):
                is_time_pair = True
            else:
                y1 = re.search(r"(20\d{2})", h1)
                y2 = re.search(r"(20\d{2})", h2)
                if y1 and y2 and int(y2.group(1)) == int(y1.group(1)) + 1:
                    is_time_pair = True
            if not is_time_pair:
                continue
            if _header_period_window(h1) != _header_period_window(h2):
                continue
            if _header_metric_stem(h1) != _header_metric_stem(h2):
                continue
            u1_eff, u2_eff = col_eff_unit.get(c1, ""), col_eff_unit.get(c2, "")
            is_pct_1 = _is_percentage_col(h1, u1_eff)
            is_pct_2 = _is_percentage_col(h2, u2_eff)
            if is_pct_1 != is_pct_2:
                continue
            is_pct_pair = is_pct_1 and is_pct_2
            if not is_pct_pair and _unit_conversion_factor(u2_eff, u1_eff, allow_one_empty=False) is None:
                continue
            pair_candidates.append((c1, c2))
    for c1, c2 in pair_candidates[:2]:
        rows1 = parsed_col_rows[c1]
        rows2 = parsed_col_rows[c2]
        u1_eff, u2_eff = col_eff_unit.get(c1, ""), col_eff_unit.get(c2, "")
        is_pct_pair = _is_percentage_col(headers[c1], u1_eff) and _is_percentage_col(headers[c2], u2_eff)
        is_non_additive_pair = _is_non_additive_metric(headers[c1], u1_eff) or _is_non_additive_metric(headers[c2], u2_eff)
        paired_rows = [r_i for r_i in range(len(detail_rows)) if r_i in rows1 and r_i in rows2]
        if not paired_rows:
            continue
        if is_pct_pair:
            items = []
            for r_i in paired_rows:
                ent = rows1[r_i][0]
                v1, v2 = rows1[r_i][1], rows2[r_i][1]
                items.append({
                    "entity": ent,
                    "delta_pp": round(v2 - v1, 2),
                    "formula": f"{v2:g}%-{v1:g}%={v2 - v1:+.2f}个百分点",
                })
            derived.append({
                "kind": "percentage_point_delta",
                "base_header": headers[c1],
                "target_header": headers[c2],
                "items": items,
            })
        else:
            conv = _unit_conversion_factor(u2_eff, u1_eff, allow_one_empty=False)
            if conv is None:
                continue
            # Overall growth sums ALL paired rows (including rows with zero base, which only skip per-row growth!)
            tot1 = sum(rows1[r_i][1] for r_i in paired_rows)
            tot2 = sum(rows2[r_i][1] * conv for r_i in paired_rows)
            full_coverage = len(paired_rows) == len(detail_rows)
            items = []
            for r_i in paired_rows:
                ent = rows1[r_i][0]
                v1 = rows1[r_i][1]
                v2 = rows2[r_i][1] * conv
                if v1 > 1e-12:
                    items.append({
                        "entity": ent,
                        "growth_pct": round((v2 - v1) / v1 * 100.0, 2),
                        "formula": f"({v2:g}-{v1:g})/{v1:g}*100%={(v2 - v1) / v1 * 100.0:+.2f}%",
                    })
                elif v1 < -1e-12:
                    items.append({
                        "entity": ent,
                        "growth_pct": None,
                        "formula": f"基期为负（{v1:g}→{v2:g}），单行不计同比增幅",
                    })
                else:
                    items.append({
                        "entity": ent,
                        "growth_pct": None,
                        "formula": f"基期为0（{v1:g}→{v2:g}），单行无同比增幅",
                    })
            if items:
                can_sum_overall = full_coverage and (not is_non_additive_pair) and tot1 > 1e-12
                growth_entry: dict[str, Any] = {
                    "kind": "period_growth_pct",
                    "base_header": headers[c1],
                    "target_header": headers[c2],
                    "covered_rows": len(paired_rows),
                    "total_rows": len(detail_rows),
                    "partial_coverage": not full_coverage,
                    "overall_growth_pct": round((tot2 - tot1) / tot1 * 100.0, 2) if can_sum_overall else None,
                    "overall_formula": f"({tot2:g}-{tot1:g})/{tot1:g}*100%={(tot2 - tot1) / tot1 * 100.0:+.2f}%" if can_sum_overall else "",
                    "items": items,
                }
                if is_non_additive_pair:
                    growth_entry["non_additive_note"] = "该列为均值/单价类非可加指标，缺乏权重数据，保留单行增幅，整体增幅留空。"
                elif not full_coverage and tot1 > 1e-12:
                    growth_entry["covered_only_growth_pct"] = round((tot2 - tot1) / tot1 * 100.0, 2)
                    growth_entry["coverage_note"] = f"仅 {len(paired_rows)}/{len(detail_rows)} 行跨期数据齐全，整体增幅留空。"
                derived.append(growth_entry)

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
        if _match_label_col(r, _SUMMARY_ROW_RE, first_col_is_seq=first_col_is_seq) < 0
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

    # Check numeric columns only (ignore parenthetical remarks on text columns like "备注（不含税）")
    tbl_unit = str(table.get("unit") or "").strip()
    num_col_units: list[str] = []
    num_col_count = 0
    for c_i, h in enumerate(headers):
        if _SEQ_HDR_RE.match(h.strip()) or (c_i == 0 and first_col_is_seq):
            continue
        vals = [
            r[c_i].strip()
            for r in data_rows
            if c_i < len(r) and r[c_i].strip() and not _PLACEHOLDER_RE.fullmatch(r[c_i].strip()) and not _PENDING_RE.search(r[c_i].strip())
        ]
        parsed_vals = [_parse_number(v) for v in vals]
        num_hits = [pv for pv in parsed_vals if pv is not None]
        if not vals or len(num_hits) * 5 < len(vals) * 3:
            continue
        num_col_count += 1
        hu = _header_unit(h)
        if not hu:
            cell_us = {pv[1] for pv in num_hits if pv[1]}
            if len(cell_us) == 1:
                hu = next(iter(cell_us))
            elif tbl_unit and not _is_percentage_col(h, ""):
                hu = tbl_unit
        if hu:
            num_col_units.append(hu)

    if len(num_col_units) >= 2 and len(num_col_units) == num_col_count and len(set(num_col_units)) == 1:
        u0 = num_col_units[0]
        if tbl_unit and u0 == tbl_unit:
            unit_strategy = f"全表多列计量单位一致（{u0}），已于表右上角单列“单位：{u0}”，列头与单元格无需重复标注。"
        else:
            unit_strategy = f"全表多列计量单位一致（{u0}），可置于表右上角单列“单位：{u0}”。"
    elif len(num_col_units) == 1 and num_col_count <= 1:
        u0 = num_col_units[0]
        unit_strategy = f"仅 1 个数值列带单位（{u0}），建议保留在对应列头括注（如“金额（{u0}）”），无需另在表顶单列“单位：{u0}”。"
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
            and _match_label_col(r, _SUMMARY_ROW_RE, first_col_is_seq=first_col_is_seq) < 0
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
        return s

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
    parser.add_argument("input", nargs="?", default=None, help="输入文件路径（.xlsx/.csv/.tsv/.md/.txt），或传 '-' 从 stdin 读取。")
    parser.add_argument("--stdin", action="store_true", help="显式从 UTF-8 stdin 读取表格文本（零落盘）。")
    parser.add_argument("--sheet", help=".xlsx 目标工作表名称或 0 基序号（默认首个工作表）。")
    parser.add_argument("--to-markdown", action="store_true", help="仅输出清洗后的标准 Markdown 管道表。")
    parser.add_argument("--fail-on-error", action="store_true", help="发现高危算账或量纲冲突时返回非零退出码 1。")
    args = parser.parse_args(argv)

    try:
        if not args.stdin and args.input is None and sys.stdin.isatty():
            raise ValueError("必须提供输入文件路径，或通过管道 / --stdin / '-' 传入表格文本")
        if args.stdin or args.input is None or args.input == "-":
            raw = decode_utf8_stdin_bytes(read_limited_bytes(None, label="<stdin>"), label="<stdin>")
            raw = check_text_length(raw, label="<stdin>")
            table = load_text_table(raw)
        else:
            p = Path(args.input)
            if not p.exists():
                raise FileNotFoundError(f"输入文件不存在: {p}")
            if p.is_dir():
                raise IsADirectoryError(f"输入路径是目录而非文件: {p}")
            suf = p.suffix.lower()
            if suf == ".xlsx":
                try:
                    table = load_xlsx(p, sheet=args.sheet)
                except (zipfile.BadZipFile, ValueError) as exc:
                    diag = diagnose_ooxml_file(p, expected="xlsx")
                    if diag:
                        raise ValueError(diag) from exc
                    raise
            elif suf in {".csv", ".tsv"}:
                read_limited_bytes(p, label=str(p))
                table = load_csv(p)
            else:
                if suf in {".xls", ".doc", ".docx", ".wps", ".pdf", ".ppt", ".pptx", ".rtf"}:
                    diag = diagnose_ooxml_file(p, expected="xlsx")
                    if diag:
                        raise ValueError(diag)
                raw_b = read_limited_bytes(p, label=str(p))
                raw_txt = None
                for enc in ("utf-8-sig", "utf-8", "gb18030"):
                    try:
                        raw_txt = raw_b.decode(enc)
                        break
                    except UnicodeDecodeError:
                        continue
                if raw_txt is None:
                    diag = diagnose_ooxml_file(p, expected="xlsx")
                    if diag:
                        raise ValueError(diag)
                    raise ValueError(f"无法按 UTF-8/GB18030 解码文本表格: {p}")
                table = load_text_table(check_text_length(raw_txt, label=str(p)))

        if args.to_markdown:
            if not table.get("headers"):
                raise ValueError("未识别到有效表格（支持 Markdown 管道表、Tab 分隔表或 CSV）")
            audit = audit_table(table)
            for issue in audit.get("issues") or []:
                if issue.get("severity") == "high":
                    msg = issue.get("detail") or issue.get("label") or str(issue)
                    print(f"WARNING [high]: {msg}", file=sys.stderr)
            if args.fail_on_error and not audit["ok"]:
                return 1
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
    except KeyboardInterrupt as exc:
        print(format_cli_error(exc), file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001
        print(format_cli_error(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
