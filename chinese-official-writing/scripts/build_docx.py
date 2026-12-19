#!/usr/bin/env python3
"""Zero-dependency deterministic GB/T 9704-2012 Chinese official document DOCX builder.

Uses Python 3 standard library only (zipfile + OpenXML). Supports:
- ordinary          : Standard office/internal official document (A4, GB/T 9704 fonts/spacing, no redhead)
- formal-preprinted : Formal GB/T 9704 layout reserving space for preprinted red letterhead paper, mirrored margins, odd/even page numbers
- formal-digital    : Full electronic redhead GB/T 9704 layout (only when explicitly requested)
- minutes           : Official meeting minutes layout with header banner and divider line
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as xml_escape
import zipfile

# Resolve sibling prose_lint for post-build verification
sys.path.insert(0, str(Path(__file__).resolve().parent))
import math
from prose_lint import external_note_heading, read_docx, scan  # noqa: E402

PROFILES = ("ordinary", "formal-preprinted", "formal-digital", "minutes")
SEAL_MODES = ("stamped", "unstamped")
PAGE_NUMBER_MODES = ("auto", "standard", "center", "none")
TABLE_STYLES = ("grid", "three-line")

# Exact GB/T 9704-2012 dimensions in twips (1 mm = 1440 / 25.4 twips)
def mm_to_twips(mm: float) -> int:
    return round(mm * 1440.0 / 25.4)


A4_W = mm_to_twips(210.0)   # 11906
A4_H = mm_to_twips(297.0)   # 16838
M_TOP = mm_to_twips(37.0)   # 2098
M_BOT = mm_to_twips(35.0)   # 1984
M_LEFT = mm_to_twips(28.0)  # 1587 (inside/binding edge)
M_RIGHT = mm_to_twips(26.0) # 1474 (outside edge)
CONTENT_W = A4_W - M_LEFT - M_RIGHT  # 8845 dxa (156mm exact GB/T 9704 text box width)
M_FOOTER = mm_to_twips(23.0) # 1304 (~7mm below text bottom edge)
M_HEADER = mm_to_twips(15.0)

FONT_TITLE = "方正小标宋简体"
FONT_BODY = "仿宋_GB2312"
FONT_H1 = "黑体"
FONT_H2 = "楷体_GB2312"
FONT_PAGE = "宋体"
FONT_ASCII = "Times New Roman"
RED_HEX = "CC0000"

DATE_LINE_RE = re.compile(r"^\d{4}年\d{1,2}月\d{1,2}日(?:[\s　]*\d{1,2}时(?:\d{1,2}分)?)?$")
PLACEHOLDER_DATE_LINE_RE = re.compile(r"^【待(?:补|核|定)[：:][^】]{0,16}(?:日期|时间|年月日)[^】]{0,8}】$")
ZERO_PAD_DATE_RE = re.compile(r"20\d{2}年0[1-9]月|月0[1-9]日")
H1_RE = re.compile(r"^[一二三四五六七八九十]+、\S")
CHAPTER_RE = re.compile(r"^第[一二三四五六七八九十百]+[章节](?:\s|　|$)")
H2_RE = re.compile(r"^（[一二三四五六七八九十]+）\S")
H3_RE = re.compile(r"^\d+\.(?!\d)\s*\S")
H4_RE = re.compile(r"^（\d+）\S")
ARTICLE_RE = re.compile(r"^(第[一二三四五六七八九十百零〇]+条)([\s　]+)(.+)$")
ATTENDANCE_RE = re.compile(r"^(出席|主持|请假|列席|记录|参会单位)[：:]\s*(.+)$")
ATTACHMENT_START_RE = re.compile(r"^附件[：:]\s*(.*)$")
ATTACHMENT_CONT_RE = re.compile(r"^\d+\.(?!\d)\s*\S")
RECIPIENT_RE = re.compile(r"^[^。！？；\n]{1,42}[：:]$")
_DOCNO_CORE = r"[\u4e00-\u9fffA-Za-z0-9（）()]{1,18}[〔\[\(【（](?:19|20)\d{2}[〕\]\)】）]第?\d{1,5}号"
DOCNO_LINE_RE = re.compile(rf"^{_DOCNO_CORE}$")
DOCNO_SIGNER_LINE_RE = re.compile(rf"^({_DOCNO_CORE})[\s　]+签发人[：:]\s*([^\n。！？；;]{{1,24}})$")
SIGNER_LINE_RE = re.compile(r"^签发人[：:]\s*([^\n。！？；;]{1,24})$")
LETTERHEAD_LINE_RE = re.compile(r"^(?!关于)[\u4e00-\u9fff（）()]{2,30}文件$")
HEADER_META_LINE_RE = re.compile(r"^(?:办复类别|办理类别|分类意见|公开属性|信息公开属性|密级|紧急程度)[：:]\s*[^\n。！？；;]{1,32}$")
_TITLE_GENRE_TAIL_RE = re.compile(
    r"(?:通知|请示|报告|意见|批复|通报|决定|决议|办法|方案|通告|公告|公示|纪要|函|说明|预案|细则|规程|规定|台账|清单|讲话|致辞|提醒|初报|续报|终报)(?:（[^）]{1,8}）)?$"
)
SUBTITLE_LINE_RE = re.compile(
    r"^(?:[（(](?:征求意见稿|讨论稿|送审稿|审议稿|修改稿|修订草案|草案|试行|暂行|初稿|二稿|三稿|节选|摘要|"
    r"\d{4}年\d{1,2}月\d{1,2}日(?:[^）)\n]{0,16})?)[）)]|——.{2,36})$"
)
NON_UNIT_PREFIX_RE = re.compile(r"^(?:附件|特此|妥否|当否|以上|此复|此致|请予|请[将各于把按]|现[将就]|一、|（一）|第[一二三四五六七八九十百零〇]+[条章]|文后提示|（?联系人|（?此件)")
JOINT_ORG_SUFFIX_RE = re.compile(
    r"(?:委员会|办公厅|办公室|人民政府|政府|管委会|管委|管理局|指挥部|指挥所|领导小组|联席会议|专班|工作组|"
    r"党组|党委|党支部|支部|纪委|监委|人大|政协|法院|检察院|"
    r"海关|科协|残联|红十字会|气象台|联社|基金会|合作社|总社|总工会|"
    r"公司|集团|厂|矿|银行|分行|支行|大学|学院|学校|中学|小学|医院|研究院|研究所|中心|协会|学会|研究会|联合会|工会|妇联|团委|"
    r"[委局厅部司处科股室院所站队馆校镇乡署]|街道)$"
)
_XML_ILLEGAL_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")


def _sanitize_xml_text(text: str) -> str:
    return _XML_ILLEGAL_CTRL_RE.sub("", text)
CONTACT_LINE_RE = re.compile(r"^[（(]?\s*联系人[：:].+[）)]?$")
POSTSCRIPT_LINE_RE = re.compile(
    r"^[（(]?\s*(?:联系人[：:].+|联系电话[：:].+|"
    r"(?:办复类别|办理类别|分类意见|公开属性|信息公开属性)[：:].+|"
    r"(?:主动公开|依申请公开|不予公开|公开发布)|"
    r"此件(?:公开|主动公开|依申请公开|不予公开|删减|部分公开|发至|仅发至|可公开)[^）)\n]{0,40})\s*[）)]?$"
)
INLINE_CC_LINE_RE = re.compile(r"^抄送[：:]\s*(.+)$")
TRIAL_NOTICE_EXACT = "文后提示：本稿为拟生成稿件。"
# Only strip explicit AI/draft meta postscripts, never citizen/business "提示：代办须出示..." body notices!
TRAILING_NOTE_LINE_RE = re.compile(
    r"^(?:(?:文后提示|补充提醒|待核提示|核对提示)[：:].+"
    r"|提示[：:][^\n]*(?:拟生成|文中[^\n]{0,12}(?:请按实际|待补|待核|请核实|请核对)|【待补|请按实际补齐|供参考试写))"
)
COMPOSITE_NOTICE_TITLE_RE = re.compile(r"(?:印发|转发|批转).{1,80}(?:的通知|的函)$")
APPENDED_LABEL_RE = re.compile(r"^附件(?:\s*\d+)?$")
JOINT_ATT_DOC_SUFFIX_RE = re.compile(r"(?:清单|台账|明细|汇总表|方案|办法|规定|细则|目录|模板|指南|指引|说明|报告|通知)$")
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
MD_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
TABLE_CAPTION_RE = re.compile(r"^(?:附?表\s*[\d一二三四五六七八九十]+|表[：:])")
TABLE_UNNUMBERED_CAPTION_RE = re.compile(
    r"^(?!附件|附表|注[：:]|备注[：:]|说明[：:]|[一二三四五六七八九十]+、|（[一二三四五六七八九十\d]+）|\(\d+\)|\d+[\.．、])"
    r"[^。！？；;：:，,\n]{3,38}(?:表|清单|台账|目录|一览|名册|明细)(?:[（(][^）)\n]{1,10}[）)])?$"
)
TABLE_UNIT_LINE_RE = re.compile(r"^[（(]?单位[：:]\s*[^。！？\n]{1,24}[）)]?$")
H1_NON_HEADING_PREFIX_RE = re.compile(r"^一、二(?:季度|月份|年级|批次|阶段|期|等奖|类)")


def _is_table_caption_text(txt_s: str) -> bool:
    return len(txt_s) <= 44 and bool(
        TABLE_CAPTION_RE.match(txt_s) or TABLE_UNNUMBERED_CAPTION_RE.match(txt_s)
    )
TABLE_FOOTNOTE_RE = re.compile(r"^(?:注(?:\d+)?|备注)[：:]")
_TBL_SEQ_HDR_RE = re.compile(r"^(?:序号|编号|项次|代码|年份|年度|期号|组别|批次)$")
_TBL_SUMMARY_RE = re.compile(
    r"^(?:(?:全[省市区县镇]|项目|年度|总)?(?:合\s*计|总\s*计|小\s*计|分\s*计|汇\s*总)|平均|均值)"
    r"(?:[（(][^）)]{1,12}[）)])?[：:]?$"
)
_TBL_PLACEHOLDER_RE = re.compile(r"^(?:[—\-–/]+|无|略|空)$")
_TBL_NUMERIC_RE = re.compile(
    r"^(?:(?:约|不低于|不超过|不少于|不高于|高于|低于|大于|小于)?[≤≥<>±~≈+\-−–]?"
    r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?[%％]?"
    r"(?:\s*[—\-–~～]\s*[+\-−–]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)?"
    r"(?:\s*(?:%|％|万元|亿元|千元|元|个百分点|百分点|万人次|万人|万户|万家|万件|万平方米|平方米|㎡|"
    r"万千瓦时|千瓦时|kWh|MWh|GWh|MW|kW|TB|GB|PB|℃|MPa|台|套|个|处|项|条|件|家|户|人|人次|天|日|小时|分钟|部|座|辆|张|亩|公里|吨|公斤))?"
    r"|[—\-–/]+)$"
)
_TBL_DATE_RE = re.compile(r"^\d{4}年\d{1,2}月\d{1,2}日前?$")
_TBL_DOCNO_RE = re.compile(r"^[\u4e00-\u9fff]{1,10}〔\d{4}〕\d+号$")
_TBL_HDR_PAREN_RE = re.compile(r"\(([^()]{1,12})\)")
_TBL_HDR_UNIT_SPLIT_RE = re.compile(r"^(.{1,12}?)(（[^（）]{1,8}）)$")


def _rpr(
    east_asia: str,
    sz_half_pt: int,
    *,
    bold: bool = False,
    unbold: bool = False,
    color: str | None = None,
    ascii_font: str = FONT_ASCII,
) -> str:
    if bold:
        b_xml = "<w:b/><w:bCs/>"
    elif unbold:
        b_xml = '<w:b w:val="0"/><w:bCs w:val="0"/>'
    else:
        b_xml = ""
    c_xml = f'<w:color w:val="{color}"/>' if color else ""
    return (
        "<w:rPr>"
        f'<w:rFonts w:ascii="{xml_escape(ascii_font)}" w:hAnsi="{xml_escape(ascii_font)}" '
        f'w:eastAsia="{xml_escape(east_asia)}" w:cs="{xml_escape(ascii_font)}"/>'
        f"{b_xml}{c_xml}"
        f'<w:sz w:val="{sz_half_pt}"/><w:szCs w:val="{sz_half_pt}"/>'
        "</w:rPr>"
    )


def _run(
    text: str,
    east_asia: str,
    sz_half_pt: int,
    *,
    bold: bool = False,
    unbold: bool = False,
    color: str | None = None,
) -> str:
    return f'<w:r>{_rpr(east_asia, sz_half_pt, bold=bold, unbold=unbold, color=color)}<w:t xml:space="preserve">{xml_escape(_sanitize_xml_text(text))}</w:t></w:r>'


def _p(
    runs_xml: str,
    *,
    jc: str = "both",
    line_twips: int = 560,
    line_rule: str = "exact",
    before: int = 0,
    after: int = 0,
    first_line_chars: int = 0,
    left_chars: int = 0,
    right_chars: int = 0,
    right_twips: int = 0,
    hanging_chars: int = 0,
    char_twips: float = 3.2,
    emit_char_units: bool = True,
    style_id: str | None = None,
    outline_lvl: int | None = None,
    keep_next: bool = False,
    page_break_before: bool = False,
    bottom_border: tuple[str, int, str] | None = None,
    top_border: tuple[str, int, str] | None = None,
) -> str:
    ppr_parts: list[str] = []
    if style_id:
        ppr_parts.append(f'<w:pStyle w:val="{xml_escape(style_id)}"/>')
    if keep_next:
        ppr_parts.append("<w:keepNext/>")
    if page_break_before:
        ppr_parts.append("<w:pageBreakBefore/>")
    if top_border or bottom_border:
        b_items = []
        if top_border:
            b_items.append(f'<w:top w:val="{top_border[0]}" w:sz="{top_border[1]}" w:space="4" w:color="{top_border[2]}"/>')
        if bottom_border:
            b_items.append(f'<w:bottom w:val="{bottom_border[0]}" w:sz="{bottom_border[1]}" w:space="4" w:color="{bottom_border[2]}"/>')
        ppr_parts.append(f"<w:pBdr>{''.join(b_items)}</w:pBdr>")
    ppr_parts.append(f'<w:spacing w:before="{before}" w:after="{after}" w:line="{line_twips}" w:lineRule="{line_rule}"/>')
    ind_attrs = []
    use_char_units = emit_char_units and abs(char_twips - 3.2) < 1e-6
    if left_chars:
        tw = round(left_chars * char_twips)
        ind_attrs.append(f'w:leftChars="{left_chars}" w:left="{tw}"' if use_char_units else f'w:left="{tw}"')
    if right_chars:
        tw = round(right_chars * char_twips)
        ind_attrs.append(f'w:rightChars="{right_chars}" w:right="{tw}"' if use_char_units else f'w:right="{tw}"')
    elif right_twips:
        ind_attrs.append(f'w:right="{right_twips}"')
    if first_line_chars:
        tw = round(first_line_chars * char_twips)
        ind_attrs.append(f'w:firstLineChars="{first_line_chars}" w:firstLine="{tw}"' if use_char_units else f'w:firstLine="{tw}"')
    if hanging_chars:
        tw = round(hanging_chars * char_twips)
        ind_attrs.append(f'w:hangingChars="{hanging_chars}" w:hanging="{tw}"' if use_char_units else f'w:hanging="{tw}"')
    elif left_chars and not first_line_chars:
        ind_attrs.append('w:firstLineChars="0" w:firstLine="0"' if use_char_units else 'w:firstLine="0"')
    if ind_attrs:
        ppr_parts.append(f"<w:ind {' '.join(ind_attrs)}/>")
    ppr_parts.append(f'<w:jc w:val="{jc}"/>')
    if outline_lvl is not None:
        ppr_parts.append(f'<w:outlineLvl w:val="{outline_lvl}"/>')
    return f"<w:p><w:pPr>{''.join(ppr_parts)}</w:pPr>{runs_xml}</w:p>"


def _blank_p(line_twips: int = 560, *, keep_next: bool = False) -> str:
    return _p("", jc="left", line_twips=line_twips, keep_next=keep_next)


def _strip_md_noise(line: str) -> str:
    s = line.strip().lstrip("\u3000")
    # Strip accidental Markdown heading markers or outer bold markers
    s = re.sub(r"^#{1,6}\s+", "", s)
    if s.startswith("**") and s.endswith("**") and len(s) > 4 and "**" not in s[2:-2]:
        s = s[2:-2].strip()
    return s.lstrip("\u3000")


def _wrap_trapezoid_title(title: str, max_chars_per_line: float = 19.0) -> list[str]:
    """按 GB/T 9704 §7.3.1 将超长标题智能排布为梯形/菱形多行，不劈词、不留孤字、不超行宽。"""
    t = title.strip()
    w = _display_width_chars(t)
    if w <= max_chars_per_line or "\n" in t:
        return [seg.strip() for seg in t.splitlines() if seg.strip()] or [t]

    # Preferred break triggers (break right AFTER these boundary phrases, or right BEFORE suffixes)
    after_tokens = (
        "关于", "开展", "印发", "批准", "加强", "推进", "做好", "进一步", "全面", "加快", "全市", "全省",
        "市级", "省级", "以及", "有关", "专项", "工作", "建设", "管理", "运营", "转型", "备份", "改造",
        "提升", "扩容", "升级", "加固", "共享", "开放", "平台", "项目", "预算", "调整",
    )
    before_tokens = (
        "的通知", "的请示", "的报告", "的意见", "的批复", "的通报", "的决定", "的办法", "的方案", "的函",
        "的通告", "的公告", "的纪要", "实施", "专项", "安全", "管理", "采购", "经费", "建设", "推进",
        "示范", "容灾", "工作", "预算", "数据", "公共", "数字化",
    )
    # High-frequency compound phrases and 2-char nouns that should never be split internally across lines
    unbreakable_terms = (
        "数字化", "转型", "容灾", "备份", "容灾备份", "灾备", "中心", "灾备中心", "异地灾备", "信息化",
        "老旧小区", "基础设施", "政务服务", "政务云", "政务外网", "示范车间", "专项经费", "专项资金",
        "管理办法", "实施方案", "安全生产", "高质量发展", "财政资金", "应急管理", "数据安全", "工作进展",
        "加装电梯", "生态环境", "营商环境", "乡村振兴", "城市更新", "医疗卫生", "社会保障", "人工智能",
        "大数据", "云计算", "新能源", "制造业", "供应链", "产业链", "服务业", "集中供暖", "消防隐患",
        "技能大师", "数据中心", "隐患排查", "终端安全", "公共资源", "资源交易", "交易平台", "数据共享", "监测站",
        "共享开放", "共享", "开放", "公共", "资源", "交易", "平台", "扩容", "加固", "升级", "预算",
        "调整", "采购", "项目", "建设", "工程", "系统", "服务", "工作", "方案", "办法", "通知", "请示",
        "报告", "意见", "批复", "通报", "决定", "纪要", "细则", "规程", "规定", "进一步", "加快", "推进",
        "全市", "全省", "市级", "省级", "县级", "政务", "数据", "算力", "网络", "信息", "安全", "治理",
        "整改", "检查", "督查", "考核", "试点", "示范", "体系", "机制", "能力", "水平", "标准", "规范",
        "保障", "防控", "处置", "补贴", "补助", "经费", "资金", "投资", "改造", "更新", "优化", "提升",
        "深化", "强化", "完善", "统筹", "协同", "创新", "发展", "改革", "企业", "产业", "市场", "基层",
        "社区", "农村", "农业", "教育", "医疗", "养老", "就业", "住房", "交通", "水利", "能源", "环保",
        "消防", "应急", "财政", "审计", "统计", "科技", "人才", "一期", "二期", "三期",
        "智能", "审核", "医保", "基金", "运行", "情况", "监管", "整治", "执法", "流动", "摊点", "占道",
        "经营", "规范管理", "专项整治", "低空", "经济", "专班", "供热", "管网", "春运", "道路", "冬季",
        "联合", "协调", "评估", "审批", "帮办", "代办", "涉企", "便民", "疏导", "长效", "常态化",
        "涉水", "排污", "治污", "涉水排污", "重点", "第一季度", "第二季度", "第三季度", "第四季度",
        "执法检查", "专项检查", "抗震", "教学楼", "市本级", "督办", "挂牌督办", "复验", "验收",
        "问责", "防汛", "排涝", "除险", "减负", "助餐", "惠民", "危废", "台账", "稳岗", "扩岗",
        "贴息", "技改", "观摩", "轮训", "提案", "建议", "答复",
    )
    protected_suffix = re.search(r"的(?:通知|请示|报告|意见|批复|通报|决定|办法|方案|通告|公告|纪要|函|说明|预案|细则|规程|规定)$", t)
    protect_start = protected_suffix.start() if protected_suffix else len(t)

    def _try_split(target_lines: int) -> tuple[list[str], float]:
        lines_out: list[str] = []
        rem = t
        total_penalty = 0.0
        for seg_idx in range(target_lines - 1):
            rem_w = _display_width_chars(rem)
            left_lines = target_lines - seg_idx
            if rem_w <= max_chars_per_line:
                break
            no_split_positions: set[int] = set()
            for term in unbreakable_terms:
                start = 0
                while True:
                    hit = rem.find(term, start)
                    if hit == -1:
                        break
                    for inner in range(hit + 1, hit + len(term)):
                        no_split_positions.add(inner)
                    start = hit + 1
            ratio = 0.56 if left_lines == 2 else (0.37 if left_lines == 3 else 1.0 / left_lines + 0.03)
            target_w = min(max_chars_per_line, rem_w * ratio)
            best_pos = None
            best_score = -1e9
            cur_w = 0.0
            for pos in range(1, len(rem)):
                cur_w += 0.5 if ord(rem[pos - 1]) < 128 else 1.0
                tail_w = rem_w - cur_w
                if cur_w > max_chars_per_line or cur_w < 6.0 or tail_w < 5.0:
                    continue
                if left_lines == 2 and tail_w > max_chars_per_line:
                    continue
                if left_lines > 2 and tail_w > max_chars_per_line * (left_lines - 1):
                    continue
                prev_ch, next_ch = rem[pos - 1], rem[pos]
                if prev_ch.isalnum() and prev_ch.isascii() and (next_ch.isalnum() and next_ch.isascii() or next_ch in "年月日%"):
                    continue
                if seg_idx == target_lines - 2 and pos > (protect_start - (len(t) - len(rem))) and pos < len(rem):
                    continue
                score = -abs(cur_w - target_w) * 2.0
                if pos in no_split_positions:
                    score -= 18.0
                if left_lines == 2 and cur_w >= tail_w:
                    score += 1.5
                left_part, right_part = rem[:pos], rem[pos:]
                if any(left_part.endswith(tok) for tok in after_tokens):
                    score += 3.5
                if any(right_part.startswith(tok) for tok in before_tokens):
                    score += 3.0
                if prev_ch in "、，》）”":
                    score += 4.0
                if next_ch in "《（“":
                    score += 3.5
                if next_ch == "的":
                    score -= 2.5
                if (
                    next_ch in "站局委厅部司处科股室院所队馆校镇乡区市省县村路街桥网库场厂矿点线面"
                    and "\u4e00" <= prev_ch <= "\u9fff"
                    and prev_ch not in "的与和及省市区县镇乡"
                ):
                    score -= 10.0
                if score > best_score:
                    best_score = score
                    best_pos = pos
            if best_pos is None:
                return [], -1e9
            if best_pos in no_split_positions:
                total_penalty -= 18.0
            lines_out.append(rem[:best_pos])
            rem = rem[best_pos:]
        lines_out.append(rem)
        if any(_display_width_chars(seg) > max_chars_per_line for seg in lines_out):
            return [], -1e9
        return lines_out, total_penalty

    min_lines = max(2, math.ceil(w / max_chars_per_line))
    if w > max_chars_per_line * 1.85 and min_lines == 2:
        # 36-38 chars: try 2 lines only if it avoids word-splitting; otherwise prefer balanced 3-line trapezoid
        cand2, pen2 = _try_split(2)
        if cand2 and pen2 >= 0.0:
            return cand2
        cand3, _ = _try_split(3)
        if cand3:
            return cand3
    for n_try in range(min_lines, min_lines + 3):
        cand, _ = _try_split(n_try)
        if cand:
            return cand
    # Hard safety fallback: guarantee no line exceeds max_chars_per_line
    out: list[str] = []
    cur = ""
    for ch in t:
        if cur and _display_width_chars(cur + ch) > max_chars_per_line:
            out.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out


def _split_md_table_row(line: str) -> list[str]:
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
            cells.append(MD_BR_RE.sub("\n", "".join(cur).strip()))
            cur = []
            i += 1
        else:
            cur.append(s[i])
            i += 1
    cells.append(MD_BR_RE.sub("\n", "".join(cur).strip()))
    return cells


def _parse_md_table_aligns(sep_line: str) -> list[str | None]:
    aligns: list[str | None] = []
    for cell in _split_md_table_row(sep_line):
        c = cell.strip()
        if c.startswith(":") and c.endswith(":"):
            aligns.append("center")
        elif c.endswith(":"):
            aligns.append("right")
        elif c.startswith(":"):
            aligns.append("left")
        else:
            aligns.append(None)
    return aligns


def parse_document(
    raw_text: str,
    explicit_title: str | None = None,
    *,
    profile: str = "ordinary",
    org: str | None = None,
    strip_trailing_notes: bool = True,
) -> dict:
    """Parse plain-text Chinese official document into structured elements while preserving blank-line boundaries."""
    normalized_text = (
        raw_text.replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\x0b", "\n")
        .replace("\x0c", "\n")
    )
    normalized_text = _sanitize_xml_text(normalized_text)
    raw_lines = [line.rstrip() for line in normalized_text.splitlines()]
    non_empty: list[str] = []
    had_blank_before: list[bool] = []
    saw_blank = False
    for line in raw_lines:
        if not line.strip():
            saw_blank = True
            continue
        cleaned = line.strip() if ("|" in line and line.strip().startswith("|")) else _strip_md_noise(line)
        if not cleaned:
            saw_blank = True
            continue
        non_empty.append(cleaned)
        had_blank_before.append(saw_blank)
        saw_blank = False
    if not non_empty:
        raise ValueError("输入文本为空，无法生成 DOCX")

    warnings: list[str] = []
    idx = 0
    inline_org: str | None = None
    inline_doc_no: str | None = None
    inline_signer: str | None = None
    header_meta: list[str] = []

    def _looks_like_header_or_title(line_s: str) -> bool:
        if (
            DOCNO_LINE_RE.match(line_s)
            or DOCNO_SIGNER_LINE_RE.match(line_s)
            or SIGNER_LINE_RE.match(line_s)
            or HEADER_META_LINE_RE.match(line_s)
            or LETTERHEAD_LINE_RE.match(line_s)
        ):
            return True
        if explicit_title and line_s == explicit_title.strip():
            return True
        return (
            len(line_s) <= 68
            and not line_s.endswith(("。", "！", "？", "；", "：", ":"))
            and not RECIPIENT_RE.match(line_s)
            and (line_s.startswith("关于") or bool(_TITLE_GENRE_TAIL_RE.search(line_s)))
        )

    # Peel optional leading header metadata lines (e.g. 办理类别：B类 / 公开属性：主动公开) before letterhead/title
    while idx + 1 < len(non_empty) and HEADER_META_LINE_RE.match(non_empty[idx]) and _looks_like_header_or_title(non_empty[idx + 1]):
        header_meta.append(non_empty[idx])
        idx += 1

    # Peel optional plain-text letterhead ("×××文件") and leading doc_no / signer header lines before main title
    if profile != "minutes" and idx + 1 < len(non_empty):
        first_ln = non_empty[idx].strip()
        org_norm = (org or "").strip()
        is_lh = bool(LETTERHEAD_LINE_RE.match(first_ln)) or (
            bool(org_norm) and first_ln in {org_norm, f"{org_norm}文件"}
        )
        if is_lh and _looks_like_header_or_title(non_empty[idx + 1]):
            inline_org = first_ln
            idx += 1

    while idx + 1 < len(non_empty):
        cur_ln = non_empty[idx]
        m_ds = DOCNO_SIGNER_LINE_RE.match(cur_ln)
        if m_ds and inline_doc_no is None:
            inline_doc_no = m_ds.group(1)
            inline_signer = m_ds.group(2).strip()
            idx += 1
            continue
        if DOCNO_LINE_RE.match(cur_ln) and inline_doc_no is None:
            inline_doc_no = cur_ln
            idx += 1
            continue
        m_sg = SIGNER_LINE_RE.match(cur_ln)
        if m_sg and inline_signer is None and (inline_org or inline_doc_no or _looks_like_header_or_title(non_empty[idx + 1])):
            inline_signer = m_sg.group(1).strip()
            idx += 1
            continue
        break

    if explicit_title:
        title = explicit_title.strip()
        if idx < len(non_empty) and non_empty[idx] == title:
            idx += 1
    else:
        first_cand = non_empty[idx]
        cand_idx = idx + 1
        # Minutes with explicit --org banner and no subtitle: never promote a long narrative lead paragraph into a 22pt centered title
        is_minutes_narrative_lead = (
            profile == "minutes"
            and bool(org and org.strip())
            and first_cand.strip() != org.strip()
            and (
                len(first_cand) > 34
                or first_cand.endswith(("。", "：", ":", "；"))
                or bool(re.match(r"^\d{4}年\d{1,2}月", first_cand))
            )
        )
        if is_minutes_narrative_lead:
            title = ""
            idx = cand_idx - 1
        else:
            title = first_cand
            idx = cand_idx
            # Heal accidental manual 2-line split of a single official document title
            if (
                idx < len(non_empty)
                and not _TITLE_GENRE_TAIL_RE.search(title)
                and not title.endswith(("。", "！", "？", "：", ":", "；"))
                and len(non_empty[idx]) <= 22
                and not re.search(r"[。！？!?；;：:,，|]", non_empty[idx])
                and not DOCNO_LINE_RE.match(non_empty[idx])
                and not RECIPIENT_RE.match(non_empty[idx])
                and not H1_RE.match(non_empty[idx])
                and not CHAPTER_RE.match(non_empty[idx])
                and not ARTICLE_RE.match(non_empty[idx])
                and _TITLE_GENRE_TAIL_RE.search(non_empty[idx])
            ):
                title = title + non_empty[idx]
                idx += 1

    # Peel optional trailing AI meta/trial note lines ONLY in drafting mode (never strip user text in --format-only)
    end = len(non_empty)
    trial_notice: str | None = None
    stripped_notes: list[str] = []
    if strip_trailing_notes:
        while end > idx and (
            non_empty[end - 1].strip() == TRIAL_NOTICE_EXACT
            or external_note_heading(non_empty[end - 1].strip()) is not None
        ):
            note_line = non_empty[end - 1].strip()
            if note_line == TRIAL_NOTICE_EXACT:
                trial_notice = TRIAL_NOTICE_EXACT
            stripped_notes.append(note_line)
            end -= 1
    stripped_notes.reverse()
    if stripped_notes:
        warnings.append("已自动剥离文末助手/拟生成提示行（不排入正式公文打印页）")

    # Peel optional trailing contact / public-release / reply-category postscript and inline 抄送 line(s) so they never mask sign-off unit & date
    postscript: list[str] = []
    inline_cc: str | None = None
    while end > idx:
        tail_ln = non_empty[end - 1]
        m_cc = INLINE_CC_LINE_RE.match(tail_ln)
        if m_cc and inline_cc is None:
            inline_cc = m_cc.group(1).strip()
            end -= 1
            continue
        if CONTACT_LINE_RE.match(tail_ln) or POSTSCRIPT_LINE_RE.match(tail_ln):
            postscript.append(tail_ln)
            end -= 1
            continue
        break
    postscript.reverse()

    # Peel optional inline发文字号 / 签发人 line immediately after title (before main recipient)
    if inline_doc_no is None and idx < end:
        m_ds2 = DOCNO_SIGNER_LINE_RE.match(non_empty[idx])
        if m_ds2:
            inline_doc_no = m_ds2.group(1)
            if inline_signer is None:
                inline_signer = m_ds2.group(2).strip()
            idx += 1
        elif DOCNO_LINE_RE.match(non_empty[idx]):
            inline_doc_no = non_empty[idx]
            idx += 1

    # Peel optional standalone subtitle line immediately after title (e.g. （征求意见稿） / （2026年12月15日） / ——在……上的讲话)
    subtitle: str | None = None
    if idx < end and SUBTITLE_LINE_RE.match(non_empty[idx]):
        subtitle = non_empty[idx]
        idx += 1

    def _parse_body_and_attachments(lines_slice: list[str]) -> tuple[list[tuple[str, object]], list[str]]:
        items_out: list[tuple[str, object]] = []
        atts_out: list[str] = []
        in_att = False
        cur = 0
        limit = len(lines_slice)
        while cur < limit:
            ln = lines_slice[cur]
            if (
                not in_att
                and cur + 1 < limit
                and "|" in ln
                and _is_md_table_sep(lines_slice[cur + 1])
            ):
                headers = _split_md_table_row(ln)
                aligns = _parse_md_table_aligns(lines_slice[cur + 1])
                cur += 2
                raw_rows: list[list[str]] = []
                ragged_overflow = False
                while cur < limit and "|" in lines_slice[cur] and not _is_md_table_sep(lines_slice[cur]):
                    row_cells = _split_md_table_row(lines_slice[cur])
                    if len(row_cells) > len(headers) and any(c.strip() for c in row_cells[len(headers) :]):
                        ragged_overflow = True
                    raw_rows.append(row_cells)
                    cur += 1
                max_cols = max([len(headers)] + [len(r) for r in raw_rows]) if raw_rows else len(headers)
                if max_cols > len(headers):
                    headers = headers + [""] * (max_cols - len(headers))
                    aligns = aligns + ["auto"] * (max_cols - len(aligns))
                rows = [r + [""] * (max_cols - len(r)) for r in raw_rows]
                if ragged_overflow:
                    warnings.append("表格存在列数超过表头的行，已自动补齐列数避免截断非空内容，请核对原文表格列数")
                items_out.append(("table", {"headers": headers, "aligns": aligns, "rows": rows}))
                continue

            if in_att:
                is_new_sec = (
                    CHAPTER_RE.match(ln)
                    or H1_RE.match(ln)
                    or H2_RE.match(ln)
                    or ARTICLE_RE.match(ln)
                    or ATTENDANCE_RE.match(ln)
                )
                if ATTACHMENT_CONT_RE.match(ln) or (not is_new_sec and len(ln) <= 48 and not ln.endswith("。")):
                    atts_out.append(ln)
                    cur += 1
                    continue
                in_att = False
            m_a = ATTACHMENT_START_RE.match(ln)
            if m_a:
                in_att = True
                atts_out.append(ln)
                cur += 1
                continue

            if CHAPTER_RE.match(ln):
                items_out.append(("chapter", ln))
            elif H1_RE.match(ln) and not H1_NON_HEADING_PREFIX_RE.match(ln):
                if len(ln) <= 42 and not ln.endswith(("。", "：", ":")):
                    items_out.append(("h1", ln))
                else:
                    h1_split = _split_inline_lead(ln)
                    if h1_split and h1_split[0].endswith("。") and len(h1_split[0]) <= 50:
                        items_out.append(("h1_inline", ln))
                    else:
                        items_out.append(("body", ln))
            elif H2_RE.match(ln):
                items_out.append(("h2", ln))
            elif H3_RE.match(ln):
                items_out.append(("h3", ln))
            elif H4_RE.match(ln):
                items_out.append(("h4", ln))
            elif ARTICLE_RE.match(ln):
                items_out.append(("article", ln))
            elif ATTENDANCE_RE.match(ln):
                items_out.append(("attendance", ln))
            else:
                items_out.append(("body", ln))
            cur += 1
        return items_out, atts_out

    # Detect composite official document (印发/转发/批转通知) OR any official doc with explicit 附件/附件1 separate-page attachment(s) after sign-off
    appended_docs: list[dict] = []
    is_composite_notice = bool(COMPOSITE_NOTICE_TITLE_RE.search(title))
    has_main_att_ref = any(ATTACHMENT_START_RE.match(non_empty[j]) for j in range(idx, end))
    if is_composite_notice or has_main_att_ref:
        for pos in range(idx + 1, end - 1):
            if not DATE_LINE_RE.match(non_empty[pos]):
                continue
            prev_u = non_empty[pos - 1]
            if not (
                2 <= len(prev_u) <= 32
                and not re.search(r"[。！？!?；;：:,，|]", prev_u)
                and not NON_UNIT_PREFIX_RE.match(prev_u)
                and not ATTACHMENT_CONT_RE.match(prev_u)
                and not prev_u.startswith("《")
                and (JOINT_ORG_SUFFIX_RE.search(prev_u) or had_blank_before[pos - 1])
            ):
                continue
            after_pos = pos + 1
            notice_ps: list[str] = []
            while after_pos < end and (CONTACT_LINE_RE.match(non_empty[after_pos]) or POSTSCRIPT_LINE_RE.match(non_empty[after_pos])):
                notice_ps.append(non_empty[after_pos])
                after_pos += 1
            rem = non_empty[after_pos:end]
            if len(rem) < 3:
                continue
            # Non-composite official docs (e.g. 请示/报告/常规通知) require an explicit 附件/附件1 marker after sign-off
            if not is_composite_notice and not APPENDED_LABEL_RE.match(rem[0]):
                continue
            # Split rem into one or more appended docs (supporting single 附件 or multiple 附件1 / 附件2 ...)
            chunks: list[list[str]] = []
            cur_chunk: list[str] = []
            for r_idx, r_ln in enumerate(rem):
                if r_idx > 0 and APPENDED_LABEL_RE.match(r_ln) and len(cur_chunk) >= 2:
                    chunks.append(cur_chunk)
                    cur_chunk = [r_ln]
                else:
                    cur_chunk.append(r_ln)
            if cur_chunk:
                chunks.append(cur_chunk)

            parsed_apps: list[dict] = []
            valid_all = True
            for chunk in chunks:
                app_label: str | None = None
                app_idx = 0
                if APPENDED_LABEL_RE.match(chunk[0]):
                    app_label = chunk[0]
                    app_idx = 1
                if app_idx >= len(chunk) - 1:
                    valid_all = False
                    break
                app_title = chunk[app_idx]
                if not (
                    4 <= len(app_title) <= 56
                    and not app_title.endswith(("。", "！", "？", "；", "：", ":"))
                    and not CHAPTER_RE.match(app_title)
                    and not ARTICLE_RE.match(app_title)
                    and not H1_RE.match(app_title)
                    and "|" not in app_title
                ):
                    valid_all = False
                    break
                app_body_slice = chunk[app_idx + 1 :]
                if not app_body_slice:
                    valid_all = False
                    break
                app_body_items, app_atts = _parse_body_and_attachments(app_body_slice)
                parsed_apps.append({
                    "label": app_label,
                    "title": app_title,
                    "body_items": app_body_items,
                    "attachments": app_atts,
                })
            if not valid_all or not parsed_apps:
                continue
            appended_docs.extend(parsed_apps)
            # Re-bind main notice slice to [idx : pos + 1] and carry notice-level postscript
            if notice_ps:
                postscript = notice_ps + postscript
            end = pos + 1
            break

    # Detect optional trailing sign-off date + one or more joint signing units
    sign_date: str | None = None
    sign_units: list[str] = []

    if end > idx and (DATE_LINE_RE.match(non_empty[end - 1]) or PLACEHOLDER_DATE_LINE_RE.match(non_empty[end - 1])):
        sign_date = non_empty[end - 1]
        if ZERO_PAD_DATE_RE.search(sign_date):
            warnings.append(f"成文日期含补零（{sign_date}），国标规范一般不补零")
        elif PLACEHOLDER_DATE_LINE_RE.match(sign_date):
            warnings.append(f"成文日期为待补占位（{sign_date}），已按国标落款位置右对齐排布，正式印发前请补齐实际日期")
        end -= 1
        while end > idx and len(sign_units) < 12:
            # Blank line immediately before an already-collected signing unit marks the upper boundary of the sign-off block
            if sign_units and had_blank_before[end]:
                break
            cand = non_empty[end - 1]
            # Never swallow a wrapped attachment title sitting right under a bare '附件：' line
            if end - 2 >= idx:
                m_prev_att = ATTACHMENT_START_RE.match(non_empty[end - 2])
                if m_prev_att and not m_prev_att.group(1).strip() and not had_blank_before[end - 1]:
                    break
            # For 2nd+ joint signing units, require an authentic organ/unit suffix (or standalone block above date) and guard against attachment continuations
            if sign_units:
                if ATTACHMENT_CONT_RE.match(cand) or cand.startswith("《") or JOINT_ATT_DOC_SUFFIX_RE.search(cand):
                    break
                if not JOINT_ORG_SUFFIX_RE.search(cand):
                    break
            if (
                2 <= len(cand) <= 32
                and not re.search(r"[。！？!?；;：:,，|]", cand)
                and not NON_UNIT_PREFIX_RE.match(cand)
            ):
                sign_units.append(cand)
                end -= 1
            else:
                break
        sign_units.reverse()
    elif end > idx + 1:
        # Recognize dateless trailing organ/unit sign-off (e.g. short reminder ending in "办公室")
        att_nearby = any(ATTACHMENT_START_RE.match(non_empty[j]) for j in range(max(idx, end - 5), end))
        if not att_nearby:
            cand_units: list[str] = []
            probe_end = end
            while probe_end > idx + 1 and len(cand_units) < 2:
                cand = non_empty[probe_end - 1]
                if (
                    2 <= len(cand) <= 24
                    and not re.search(r"[。！？!?；;：:,，|]", cand)
                    and not NON_UNIT_PREFIX_RE.match(cand)
                    and not H1_RE.match(cand)
                    and not H2_RE.match(cand)
                    and not H3_RE.match(cand)
                    and not H4_RE.match(cand)
                    and not CHAPTER_RE.match(cand)
                    and not ARTICLE_RE.match(cand)
                    and not ATTENDANCE_RE.match(cand)
                    and JOINT_ORG_SUFFIX_RE.search(cand)
                ):
                    cand_units.append(cand)
                    probe_end -= 1
                else:
                    break
            if cand_units and probe_end > idx:
                prev_line = non_empty[probe_end - 1]
                if prev_line.endswith(("。", "！", "？", "）", "”")) or len(prev_line) >= 12:
                    cand_units.reverse()
                    sign_units = cand_units
                    end = probe_end
    sign_unit: str | None = sign_units[0] if sign_units else None

    # Detect recipient line right after title
    recipient: str | None = None
    if idx < end and RECIPIENT_RE.match(non_empty[idx]) and not ATTACHMENT_START_RE.match(non_empty[idx]):
        recipient = non_empty[idx]
        idx += 1

    # Separate body items (including Markdown pipe tables) and optional trailing attachment block
    body_items, attachments = _parse_body_and_attachments(non_empty[idx:end])

    return {
        "title": title,
        "subtitle": subtitle,
        "header_meta": header_meta,
        "inline_org": inline_org,
        "inline_doc_no": inline_doc_no,
        "inline_signer": inline_signer,
        "inline_cc": inline_cc,
        "recipient": recipient,
        "body_items": body_items,
        "attachments": attachments,
        "sign_unit": sign_unit,
        "sign_units": sign_units,
        "sign_date": sign_date,
        "postscript": postscript,
        "appended_docs": appended_docs,
        "trial_notice": trial_notice,
        "warnings": warnings,
    }


MD_INLINE_BOLD_RE = re.compile(r"(?<!\*)\*\*([^*\n]+?)\*\*(?!\*)")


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
    """Protect redaction masks like `张**、李**`, `张**与李**`, `张**同李**签订协议`, `138****2198`
    without breaking real bold phrases like `签订**和解协议**` or `责任单位为**和平街道**`."""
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


def _strip_inline_bold_markers(text: str) -> str:
    if "**" not in text:
        return text
    return "\n".join(
        MD_INLINE_BOLD_RE.sub(lambda m, s=seg: m.group(0) if _is_redaction_star_span(s, m) else m.group(1), seg)
        for seg in text.split("\n")
    )


def _runs_from_inline_md(text: str, font_name: str, size_half_pt: int, *, base_bold: bool = False) -> str:
    """Convert inline Markdown **bold** spans inside table cells into real OOXML bold runs while preserving redaction masks."""
    if "**" not in text:
        return _run(text, font_name, size_half_pt, bold=base_bold)
    parts: list[str] = []
    pos = 0
    for m in MD_INLINE_BOLD_RE.finditer(text):
        if _is_redaction_star_span(text, m):
            continue
        if m.start() > pos:
            parts.append(_run(text[pos : m.start()], font_name, size_half_pt, bold=base_bold))
        parts.append(_run(m.group(1), font_name, size_half_pt, bold=True))
        pos = m.end()
    if pos < len(text):
        parts.append(_run(text[pos:], font_name, size_half_pt, bold=base_bold))
    return "".join(parts) if parts else _run(text, font_name, size_half_pt, bold=base_bold)


def _normalize_cjk_header_parens(text: str) -> str:
    """Normalize half-width unit parentheses like `(万元)`/`(%)` in CJK headers to full-width `（...）`."""
    if "(" not in text or not re.search(r"[\u4e00-\u9fff]", text):
        return text

    def _repl(m: re.Match[str]) -> str:
        inner = m.group(1)
        return f"（{inner}）" if re.search(r"[\u4e00-\u9fff%％]", inner) else m.group(0)

    return _TBL_HDR_PAREN_RE.sub(_repl, text)


def _table_font_size_and_pad(ncols: int) -> tuple[int, int]:
    if ncols >= 8:
        return 20, 120  # 五号(10pt), left 60 + right 60 dxa
    if ncols >= 4:
        return 24, 220  # 小四号(12pt), left 110 + right 110 dxa
    return 28, 220  # 四号(14pt) for 2-3 col tables


def _is_table_summary_row(row: list[str], *, first_col_is_seq: bool = False) -> bool:
    if not row:
        return False
    c0 = _strip_inline_bold_markers(row[0]).strip()
    if _TBL_SUMMARY_RE.match(c0):
        return True
    if len(row) >= 2 and (not c0 or _TBL_PLACEHOLDER_RE.fullmatch(c0) or c0.isdigit() or first_col_is_seq):
        c1 = _strip_inline_bold_markers(row[1]).strip()
        if _TBL_SUMMARY_RE.match(c1):
            return True
    return False


def _render_markdown_table(tbl_data: dict, *, table_style: str = "grid", keep_with_footnote: bool = False) -> str:
    """Render a Markdown pipe table as a clean GB/T 9704 156mm fixed-width OOXML table (`grid` or `three-line`)."""
    headers: list[str] = [_normalize_cjk_header_parens(h) for h in tbl_data["headers"]]
    raw_aligns: list[str | None] = list(tbl_data.get("aligns") or [])
    rows: list[list[str]] = tbl_data["rows"]
    ncols = max(1, len(headers))
    is_three_line = table_style == "three-line"
    sz, cell_lr_pad = _table_font_size_and_pad(ncols)
    char_tw = sz * 10
    line_tw = 320 if sz <= 20 else (360 if sz <= 24 else 400)

    def _max_line_w(cell_txt: str) -> float:
        clean = _strip_inline_bold_markers(cell_txt)
        segs = clean.splitlines() or [clean]
        return max((_display_width_chars(seg.strip()) for seg in segs), default=0.0)

    col_weights: list[float] = []
    col_mins: list[int] = []
    col_floor_chars: list[float] = []
    col_samples: list[list[str]] = [[] for _ in range(ncols)]
    for r in rows:
        for c_i in range(min(ncols, len(r))):
            val_s = _strip_inline_bold_markers(r[c_i]).strip()
            if val_s:
                col_samples[c_i].append(val_s)

    for c_idx in range(ncols):
        hdr_clean = _strip_inline_bold_markers(headers[c_idx]).strip()
        hdr_w = _max_line_w(hdr_clean)
        data_ws = [_max_line_w(r[c_idx]) for r in rows if c_idx < len(r)]
        max_data_w = max(data_ws) if data_ws else 0.0
        vals = [v for v in col_samples[c_idx] if not _TBL_PLACEHOLDER_RE.fullmatch(v)]
        is_date_or_docno = bool(vals) and (
            sum(1 for v in vals if _TBL_DATE_RE.match(v)) * 5 >= len(vals) * 4
            or sum(1 for v in vals if _TBL_DOCNO_RE.match(v)) * 5 >= len(vals) * 4
        )
        m_hu = _TBL_HDR_UNIT_SPLIT_RE.match(hdr_clean)
        # Compact 2-line header estimate for narrow numeric/code columns so prose/notes columns get ample width
        if max_data_w <= 4.5 and hdr_w > max_data_w + 1.5:
            if m_hu:
                two_u = max(_display_width_chars(m_hu.group(1)), _display_width_chars(m_hu.group(2))) + 0.35
                max_w = max(max_data_w + 0.6, min(hdr_w, two_u))
                floor_c = min(max(max_data_w + 0.3, min(two_u, 4.2)), 4.6)
            else:
                max_w = max(max_data_w + 0.8, hdr_w * 0.62)
                floor_c = min(max(max_data_w + 0.4, min(hdr_w * 0.55, 3.6)), 4.0)
        elif is_date_or_docno and ncols <= 7:
            max_w = max(hdr_w, max_data_w)
            floor_c = min(max_data_w + 0.4, 9.5 if ncols <= 5 else 7.2)
        else:
            max_w = max(hdr_w, max_data_w)
            floor_c = min(max(max_data_w, min(hdr_w, 4.5)), 4.6)
        # Protect short headers (<=4.5 ems) from single-char orphan wraps
        if 0.0 < hdr_w <= 4.5 and ncols <= 7:
            floor_c = max(floor_c, hdr_w + 0.25)
        # Dampen long prose columns (>7 chars) gently so narrow label columns stay single-line while notes keep breathing room
        eff_w = max(3.5, min(max_w, 7.0) + (max(0.0, max_w - 7.0) ** 0.88))
        col_weights.append(eff_w)
        col_floor_chars.append(floor_c)
        col_mins.append(max(820, round(floor_c * char_tw) + cell_lr_pad + 80))

    if sum(col_mins) < CONTENT_W:
        rem_w = CONTENT_W - sum(col_mins)
        extra_weights = [max(0.25, w - fc) for w, fc in zip(col_weights, col_floor_chars)]
        extra_total = sum(extra_weights)
        col_widths = [m + round(rem_w * ew / extra_total) for m, ew in zip(col_mins, extra_weights)]
    else:
        total_w = sum(col_weights)
        safe_floor = min(760, max(240, (CONTENT_W // ncols) - 40))
        raw_widths = [max(safe_floor, round(CONTENT_W * w / total_w)) for w in col_weights]
        if sum(raw_widths) > CONTENT_W:
            scale = CONTENT_W / sum(raw_widths)
            col_widths = [max(180, int(w * scale)) for w in raw_widths]
        else:
            col_widths = raw_widths
    # Reconcile rounding safely across widest columns without violating min width 180 dxa
    diff = CONTENT_W - sum(col_widths)
    if diff != 0:
        step = 1 if diff > 0 else -1
        order = sorted(range(ncols), key=lambda c_i: col_widths[c_i], reverse=(diff < 0))
        remaining = abs(diff)
        if step > 0:
            for k in range(remaining):
                col_widths[order[k % ncols]] += 1
        else:
            for _ in range(remaining):
                reducible = [idx for idx in order if col_widths[idx] > 180]
                if not reducible:
                    break
                best = max(reducible, key=lambda idx: col_widths[idx])
                col_widths[best] -= 1

    # Resolve column alignments: explicit Markdown colons > semantic auto-inference (seq center, numeric right, short/date center, prose left)
    first_col_is_seq = bool(
        _TBL_SEQ_HDR_RE.match(_strip_inline_bold_markers(headers[0]).strip())
        or (col_samples[0] and all(v.isdigit() and len(v) <= 3 for v in col_samples[0] if not _TBL_SUMMARY_RE.match(v) and not _TBL_PLACEHOLDER_RE.fullmatch(v)))
    )
    resolved_aligns: list[str] = []
    for c_idx in range(ncols):
        exp_a = raw_aligns[c_idx] if c_idx < len(raw_aligns) else None
        if exp_a in {"left", "center", "right"}:
            resolved_aligns.append(exp_a)
            continue
        vals = col_samples[c_idx]
        hdr_s = _strip_inline_bold_markers(headers[c_idx]).strip()
        if not vals:
            resolved_aligns.append("left")
            continue
        is_seq = bool(_TBL_SEQ_HDR_RE.match(hdr_s)) or (c_idx == 0 and first_col_is_seq)
        non_ph = [v for v in vals if not _TBL_PLACEHOLDER_RE.fullmatch(v) and not _TBL_SUMMARY_RE.match(v)]
        is_meta = bool(non_ph) and (
            sum(1 for v in non_ph if _TBL_DATE_RE.match(v)) * 5 >= len(non_ph) * 4
            or sum(1 for v in non_ph if _TBL_DOCNO_RE.match(v)) * 5 >= len(non_ph) * 4
        )
        num_hits = sum(1 for v in non_ph if _TBL_NUMERIC_RE.match(v) and any(ch.isdigit() for ch in v))
        is_num_col = bool(non_ph) and (num_hits == len(non_ph) or (num_hits >= 2 and num_hits * 5 >= len(non_ph) * 3))
        if is_seq:
            resolved_aligns.append("center")
        elif is_num_col:
            resolved_aligns.append("right")
        elif is_meta or (non_ph and all(_display_width_chars(v) <= 5.5 and "\n" not in v for v in non_ph)):
            resolved_aligns.append("center")
        else:
            resolved_aligns.append("left")

    lr_each = cell_lr_pad // 2

    def _three_line_tc_bdr(*, is_hdr: bool, is_last: bool, is_sum: bool) -> str:
        top_b = (
            '<w:top w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            if is_hdr
            else ('<w:top w:val="single" w:sz="4" w:space="0" w:color="000000"/>' if is_sum else '<w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>')
        )
        bot_b = (
            '<w:bottom w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            if is_last
            else ('<w:bottom w:val="single" w:sz="6" w:space="0" w:color="000000"/>' if is_hdr else '<w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>')
        )
        return (
            f"<w:tcBorders>{top_b}"
            '<w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            f"{bot_b}"
            '<w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/></w:tcBorders>'
        )

    def _cell(
        txt: str,
        width: int,
        jc: str,
        *,
        header: bool = False,
        bold: bool = False,
        is_summary: bool = False,
        is_last_row: bool = False,
        keep_next: bool = False,
    ) -> str:
        if is_three_line:
            shd = ""
            tc_bdr = _three_line_tc_bdr(is_hdr=header, is_last=is_last_row, is_sum=is_summary)
        else:
            shd = (
                '<w:shd w:val="clear" w:color="auto" w:fill="F2F2F2"/>'
                if header
                else ('<w:shd w:val="clear" w:color="auto" w:fill="F7F7F7"/>' if is_summary else "")
            )
            tc_bdr = (
                '<w:tcBorders><w:bottom w:val="single" w:sz="8" w:space="0" w:color="000000"/></w:tcBorders>'
                if header
                else ('<w:tcBorders><w:top w:val="single" w:sz="6" w:space="0" w:color="000000"/></w:tcBorders>' if is_summary else "")
            )
        cell_txt = txt
        if header and "\n" not in cell_txt:
            m_hu = _TBL_HDR_UNIT_SPLIT_RE.match(cell_txt.strip())
            if m_hu and _display_width_chars(cell_txt.strip()) * char_tw > (width - cell_lr_pad - 20):
                cell_txt = f"{m_hu.group(1)}\n{m_hu.group(2)}"
        font_use = FONT_H1 if (header or is_summary) else FONT_BODY
        r_pad = 40 if (jc == "right" and not header) else 0
        segs = cell_txt.splitlines() or [""]
        ps = "".join(
            _p(
                _runs_from_inline_md(seg, font_use, sz, base_bold=(header or bold)),
                jc=jc,
                line_twips=line_tw,
                line_rule="atLeast",
                before=35 if s_i == 0 else 0,
                after=35 if s_i == len(segs) - 1 else 0,
                right_twips=r_pad,
                keep_next=keep_next,
            )
            for s_i, seg in enumerate(segs)
        )
        return f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{tc_bdr}{shd}<w:vAlign w:val="center"/></w:tcPr>{ps}</w:tc>'

    # Estimate visual lines to decide compact-table keep-together
    est_lines = 1.5
    for r in rows:
        max_rl = 1
        for c_i in range(min(ncols, len(r))):
            usable = max(1.5, (col_widths[c_i] - cell_lr_pad) / max(char_tw, 1))
            segs = _strip_inline_bold_markers(r[c_i]).splitlines() or [""]
            wl = sum(max(1, math.ceil(_display_width_chars(s) / usable)) for s in segs)
            max_rl = max(max_rl, wl)
        est_lines += max_rl
    keep_compact = len(rows) <= 5 and est_lines <= 9.5
    last_is_summary = bool(rows) and _is_table_summary_row(rows[-1], first_col_is_seq=first_col_is_seq)

    grid_xml = "".join(f'<w:gridCol w:w="{w}"/>' for w in col_widths)
    tr_parts: list[str] = []
    hdr_kn = bool(rows) or keep_with_footnote
    hdr_cells = "".join(
        _cell(headers[i], col_widths[i], "center", header=True, is_last_row=(not rows), keep_next=hdr_kn)
        for i in range(ncols)
    )
    tr_parts.append(f"<w:tr><w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>{hdr_cells}</w:tr>")
    n_rows = len(rows)
    for r_i, r in enumerate(rows):
        is_summary_row = _is_table_summary_row(r, first_col_is_seq=first_col_is_seq)
        is_last = r_i == n_rows - 1
        row_kn = (keep_compact and not is_last) or (last_is_summary and r_i == n_rows - 2) or (keep_with_footnote and is_last)
        row_cells_parts: list[str] = []
        for i in range(ncols):
            raw_v = r[i] if i < len(r) else ""
            clean_v = _strip_inline_bold_markers(raw_v).strip()
            base_jc = resolved_aligns[i] if i < len(resolved_aligns) else "left"
            if _TBL_PLACEHOLDER_RE.fullmatch(clean_v):
                cell_jc = "center"
            elif clean_v and base_jc == "right" and not _TBL_NUMERIC_RE.match(clean_v):
                cell_jc = "center" if _display_width_chars(clean_v) <= 5.5 else "left"
            else:
                cell_jc = base_jc
            row_cells_parts.append(
                _cell(
                    raw_v,
                    col_widths[i],
                    cell_jc,
                    header=False,
                    bold=is_summary_row,
                    is_summary=is_summary_row,
                    is_last_row=is_last,
                    keep_next=row_kn,
                )
            )
        tr_parts.append(f"<w:tr><w:trPr><w:cantSplit/></w:trPr>{''.join(row_cells_parts)}</w:tr>")

    if is_three_line:
        tbl_borders = (
            '<w:top w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            '<w:bottom w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            '<w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            '<w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            '<w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            '<w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        )
        tbl_cap = '<w:tblCaption w:val="GBT9704_THREE_LINE"/>'
    else:
        tbl_borders = (
            '<w:top w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
            '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
            '<w:left w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
            '<w:right w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
            '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
            '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        )
        tbl_cap = ""

    return (
        "<w:tbl><w:tblPr>"
        f'<w:tblW w:w="{CONTENT_W}" w:type="dxa"/>'
        '<w:jc w:val="center"/>'
        '<w:tblInd w:w="0" w:type="dxa"/>'
        f"<w:tblBorders>{tbl_borders}</w:tblBorders>"
        '<w:tblLayout w:type="fixed"/>'
        f'<w:tblCellMar><w:top w:w="70" w:type="dxa"/><w:bottom w:w="70" w:type="dxa"/><w:left w:w="{lr_each}" w:type="dxa"/><w:right w:w="{lr_each}" w:type="dxa"/></w:tblCellMar>'
        f"{tbl_cap}"
        "</w:tblPr>"
        f"<w:tblGrid>{grid_xml}</w:tblGrid>"
        f"{''.join(tr_parts)}</w:tbl>"
    )


def _split_inline_lead(text: str) -> tuple[str, str] | None:
    """Split inline lead heading on internal period (。) or early colon (：) outside parentheses."""
    depth = 0
    period = -1
    colon = -1
    for i, ch in enumerate(text):
        if ch in "（(":
            depth += 1
        elif ch in "）)":
            depth = max(0, depth - 1)
        elif depth == 0:
            if ch == "。" and period == -1:
                period = i
            elif ch == "：" and colon == -1:
                colon = i
    if period != -1 and period < len(text) - 1 and period <= 50:
        return text[: period + 1], text[period + 1 :]
    if colon != -1 and colon <= 24 and colon < len(text) - 1:
        return text[: colon + 1], text[colon + 1 :]
    return None


def _item_has_outline(kind: str, payload: object, *, in_article_doc: bool = False) -> bool:
    """Return True iff this body item renders as a standalone heading carrying a Word outlineLvl."""
    if kind in {"chapter", "h1"}:
        return True
    if kind not in {"h2", "h3", "h4"}:
        return False
    text = str(payload)
    if kind == "h2" and (in_article_doc or text.endswith(("；", ";"))):
        return False
    if _split_inline_lead(text) is not None:
        return False
    if text.endswith(("。", "；", ";")):
        return False
    return True


def _render_inline_heading_or_body(
    kind: str,
    payload: object,
    *,
    before: int = 0,
    after: int = 0,
    extra_keep_next: bool = False,
    in_article_doc: bool = False,
    table_style: str = "grid",
) -> str:
    """Render GB/T 9704 headings, tables, and paragraphs accurately using native Heading1-4 styles."""
    if kind == "table" and isinstance(payload, dict):
        return _render_markdown_table(payload, table_style=table_style)
    text = str(payload)
    if kind == "chapter":
        return _p(_run(text, FONT_H1, 32), jc="center", before=max(120, before), after=max(80, after), style_id="Heading1", outline_lvl=0, keep_next=True)
    if kind == "h1":
        return _p(_run(text, FONT_H1, 32), before=before, after=after, first_line_chars=200, style_id="Heading1", outline_lvl=0, keep_next=True)
    if kind == "h1_inline":
        split = _split_inline_lead(text)
        if split:
            lead, rest = split
            runs = _run(lead, FONT_H1, 32) + _run(rest, FONT_BODY, 32)
            return _p(runs, before=before, after=after, first_line_chars=200, keep_next=extra_keep_next)
        return _p(_run(text, FONT_BODY, 32), before=before, after=after, first_line_chars=200, keep_next=extra_keep_next)
    if kind == "h2":
        if in_article_doc or text.endswith(("；", ";")):
            # Enumerated sub-clauses under 第X条 or semicolon-terminated list items stay normal FangSong body
            return _p(_run(text, FONT_BODY, 32), before=before, after=after, first_line_chars=200, keep_next=extra_keep_next)
        split = _split_inline_lead(text)
        if split:
            lead, rest = split
            runs = _run(lead, FONT_H2, 32) + _run(rest, FONT_BODY, 32)
            # Inline body paragraph with KaiTi lead-in: keep clean TOC without outlineLvl pollution
            return _p(runs, before=before, after=after, first_line_chars=200, keep_next=extra_keep_next)
        if text.endswith("。"):
            # Complete single-sentence item: do not lock consecutive items with keep_next or stain long prose KaiTi
            if len(text) > 34:
                return _p(_run(text, FONT_BODY, 32), before=before, after=after, first_line_chars=200, keep_next=extra_keep_next)
            return _p(_run(text, FONT_H2, 32), before=before, after=after, first_line_chars=200, keep_next=extra_keep_next)
        return _p(_run(text, FONT_H2, 32), before=before, after=after, first_line_chars=200, style_id="Heading2", outline_lvl=1, keep_next=True)
    if kind == "h3":
        split = _split_inline_lead(text)
        if split:
            lead, rest = split
            # Explicit unbold=True guarantees body continuation stays non-bold FangSong; omit outlineLvl to keep TOC clean
            runs = _run(lead, FONT_BODY, 32, bold=True) + _run(rest, FONT_BODY, 32, unbold=True)
            return _p(runs, before=before, after=after, first_line_chars=200, keep_next=extra_keep_next)
        if text.endswith(("。", "；", ";")):
            if len(text) > 34:
                return _p(_run(text, FONT_BODY, 32), before=before, after=after, first_line_chars=200, keep_next=extra_keep_next)
            return _p(_run(text, FONT_BODY, 32, bold=True), before=before, after=after, first_line_chars=200, keep_next=extra_keep_next)
        return _p(_run(text, FONT_BODY, 32, bold=True), before=before, after=after, first_line_chars=200, style_id="Heading3", outline_lvl=2, keep_next=True)
    if kind == "h4":
        split = _split_inline_lead(text)
        if split:
            lead, rest = split
            runs = _run(lead, FONT_BODY, 32) + _run(rest, FONT_BODY, 32)
            return _p(runs, before=before, after=after, first_line_chars=200, keep_next=extra_keep_next)
        if text.endswith(("。", "；", ";")):
            return _p(_run(text, FONT_BODY, 32), before=before, after=after, first_line_chars=200, keep_next=extra_keep_next)
        return _p(_run(text, FONT_BODY, 32), before=before, after=after, first_line_chars=200, style_id="Heading4", outline_lvl=3, keep_next=extra_keep_next)
    if kind == "article":
        m = ARTICLE_RE.match(text)
        if m:
            runs = _run(m.group(1) + "　", FONT_BODY, 32, bold=True) + _run(m.group(3), FONT_BODY, 32)
            return _p(runs, before=before, after=after, first_line_chars=200, keep_next=extra_keep_next)
    if kind == "attendance":
        m = ATTENDANCE_RE.match(text)
        if m:
            runs = _run(f"{m.group(1)}：", FONT_H1, 32) + _run(m.group(2), FONT_BODY, 32)
            label_chars = (len(m.group(1)) + 1) * 100
            return _p(
                runs,
                before=before,
                after=after,
                left_chars=200 + label_chars,
                hanging_chars=label_chars,
                emit_char_units=False,
                keep_next=extra_keep_next,
            )
    return _p(_run(text, FONT_BODY, 32), before=before, after=after, first_line_chars=200, keep_next=extra_keep_next)


def _display_width_chars(s: str) -> float:
    w = 0.0
    for ch in s:
        w += 0.5 if ord(ch) < 128 else 1.0
    return w


def _signoff_width_chars(s: str) -> float:
    """Estimate rendered visual width (in 16pt CJK chars) accounting for Times New Roman digits & CJK-Latin kerning."""
    w = 0.0
    prev_ascii: bool | None = None
    for ch in s:
        is_ascii = ord(ch) < 128
        if prev_ascii is not None and is_ascii != prev_ascii:
            w += 0.15
        if is_ascii:
            w += 0.55 if ch.isalnum() else 0.35
        else:
            w += 1.0
        prev_ascii = is_ascii
    return w


def _att_num_prefix_chars(prefix: str) -> int:
    """Return hanging width in 1/100 CJK-char units for an attachment item number prefix like '1.' or '1. '."""
    units = 0
    for ch in prefix:
        if ch.isdigit():
            units += 50
        elif ch == ".":
            units += 25
        elif ch.isspace():
            units += 25
        else:
            units += 50
    return max(units, 72)


def _build_empty_footer_xml() -> str:
    """Empty footer part used to explicitly sever OOXML Link-to-Previous inheritance on separate colophon pages."""
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:p/>"
        "</w:ftr>"
    )


def _build_font_table_xml() -> str:
    """Declare GB/T 9704 fonts with single-name altName fallbacks (per MS-OI29500) and GB2312 charset hints."""
    entries = [
        (FONT_BODY, "FangSong", "86", "roman"),
        (FONT_TITLE, "STSong", "86", "roman"),
        (FONT_H1, "SimHei", "86", "modern"),
        (FONT_H2, "KaiTi", "86", "script"),
        (FONT_PAGE, "SimSun", "86", "auto"),
        (FONT_ASCII, None, "00", "roman"),
    ]
    parts: list[str] = []
    for name, alt, charset, family in entries:
        alt_xml = f'<w:altName w:val="{xml_escape(alt)}"/>' if alt else ""
        parts.append(
            f'<w:font w:name="{xml_escape(name)}">'
            f"{alt_xml}"
            f'<w:charset w:val="{charset}"/>'
            f'<w:family w:val="{family}"/>'
            '<w:pitch w:val="variable"/>'
            "</w:font>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:fonts xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"{''.join(parts)}"
        "</w:fonts>"
    )


def _build_footer_xml(align: str, *, right_chars: int = 0, left_chars: int = 0) -> str:
    # GB/T 9704 §7.5: 4号半角宋体阿拉伯数字 + 左右各一条一字线
    rpr = _rpr(FONT_PAGE, 28, ascii_font=FONT_PAGE)
    page_field = (
        f'<w:r>{rpr}<w:t xml:space="preserve">— </w:t></w:r>'
        f'<w:r>{rpr}<w:fldChar w:fldCharType="begin"/></w:r>'
        f'<w:r>{rpr}<w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
        f'<w:r>{rpr}<w:fldChar w:fldCharType="separate"/></w:r>'
        f'<w:r>{rpr}<w:t>1</w:t></w:r>'
        f'<w:r>{rpr}<w:fldChar w:fldCharType="end"/></w:r>'
        f'<w:r>{rpr}<w:t xml:space="preserve"> —</w:t></w:r>'
    )
    # 4号字 (14pt) = 280 twips per char (char_twips=2.8)
    p_xml = _p(page_field, jc=align, line_twips=360, left_chars=left_chars, right_chars=right_chars, char_twips=2.8)
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"{p_xml}"
        "</w:ftr>"
    )


def _redhead_banner_spec(banner_text: str, *, minutes: bool = False) -> tuple[list[str], int, int]:
    """按版心宽度 156mm (442.2pt) 自适应红头字号与折行，防 13+ 字机构名折出孤字或劈词。"""
    t = banner_text.strip()
    if not t:
        return [], 56 if minutes else 72, 720 if minutes else 860
    if "\n" in t:
        lines = [seg.strip() for seg in t.splitlines() if seg.strip()]
        max_w = max((_display_width_chars(seg) for seg in lines), default=0.0)
        sz = 56 if minutes else (72 if max_w <= 12.0 else 62 if max_w <= 14.0 else 54 if max_w <= 16.0 else 48)
        return lines, sz, int(sz * 12)
    w = _display_width_chars(t)
    if minutes:
        if w <= 15.0:
            return [t], 56, 720
        if w <= 18.0:
            return [t], 48, 620
        lines = _wrap_trapezoid_title(t, max_chars_per_line=15.0)
        return lines, 48, 620
    if w <= 12.0:
        return [t], 72, 860
    if w <= 14.0:
        return [t], 62, 760
    if w <= 16.0:
        return [t], 54, 680
    if w <= 18.0:
        return [t], 48, 620
    # > 18 字（如超长机构名或联合发文红头）：优先按空格/顿号分两行，否则避免拆断“文件”或机构后缀
    for sep in (" ", "　", "、"):
        if sep in t:
            parts = [p.strip() for p in t.split(sep) if p.strip()]
            if len(parts) >= 2:
                best_k = min(
                    range(1, len(parts)),
                    key=lambda k: abs(_display_width_chars(sep.join(parts[:k])) - _display_width_chars(sep.join(parts[k:]))),
                )
                l1 = sep.join(parts[:best_k]) + ("" if sep in (" ", "　") else sep)
                l2 = sep.join(parts[best_k:])
                max_w = max(_display_width_chars(l1), _display_width_chars(l2))
                sz = 56 if max_w <= 15.5 else 48
                return [l1, l2], sz, int(sz * 12)
    # 无分隔符超长单机构：确保“文件”紧跟前词且两行均衡
    core = t[:-2] if t.endswith("文件") else t
    suffix = "文件" if t.endswith("文件") else ""
    lines = _wrap_trapezoid_title(core, max_chars_per_line=14.0)
    if suffix:
        if lines and _display_width_chars(lines[-1]) + 2.0 <= 16.0:
            lines[-1] = lines[-1] + suffix
        else:
            lines.append(suffix)
    max_w = max((_display_width_chars(seg) for seg in lines), default=0.0)
    sz = 54 if max_w <= 16.0 else 48
    return lines, sz, int(sz * 12)


def _render_banner_runs(lines: list[str], sz: int) -> str:
    parts: list[str] = []
    for idx_l, seg in enumerate(lines):
        if idx_l > 0:
            parts.append("<w:r><w:br/></w:r>")
        parts.append(_run(seg, FONT_TITLE, sz, color=RED_HEX))
    return "".join(parts)


def build_docx(
    raw_text: str,
    output_path: Path,
    *,
    profile: str = "ordinary",
    title: str | None = None,
    org: str | None = None,
    doc_no: str | None = None,
    signer: str | None = None,
    cc: str | None = None,
    print_org: str | None = None,
    print_date: str | None = None,
    seal_mode: str = "stamped",
    page_numbers: str = "auto",
    table_style: str = "grid",
    letterhead_reserve_mm: float = 72.0,
    colophon_separate_page: bool = False,
    overwrite: bool = False,
    format_only: bool = False,
) -> dict:
    if profile not in PROFILES:
        raise ValueError(f"unsupported profile: {profile}")
    if seal_mode not in SEAL_MODES:
        raise ValueError(f"unsupported seal_mode: {seal_mode}")
    if page_numbers not in PAGE_NUMBER_MODES:
        raise ValueError(f"unsupported page_numbers: {page_numbers}")
    if table_style not in TABLE_STYLES:
        raise ValueError(f"unsupported table_style: {table_style}")
    if not isinstance(letterhead_reserve_mm, (int, float)) or not math.isfinite(letterhead_reserve_mm) or not (0.0 <= float(letterhead_reserve_mm) <= 200.0):
        raise ValueError(f"letterhead_reserve_mm 必须为 0–200 之间的有限数值: {letterhead_reserve_mm!r}")
    if output_path.exists() and not overwrite:
        raise FileExistsError(f"目标文件已存在（如需覆盖请显式传 --overwrite）: {output_path}")

    parsed = parse_document(
        raw_text,
        explicit_title=title,
        profile=profile,
        org=org,
        strip_trailing_notes=not format_only,
    )
    warnings: list[str] = list(parsed["warnings"])
    effective_doc_no = (doc_no or parsed.get("inline_doc_no") or "").strip() or None
    effective_signer = (signer or parsed.get("inline_signer") or "").strip() or None
    effective_cc = (cc or parsed.get("inline_cc") or "").strip() or None

    if effective_doc_no and profile in {"formal-preprinted", "formal-digital"}:
        if "〔" not in effective_doc_no or "〕" not in effective_doc_no:
            warnings.append(f"发文字号“{effective_doc_no}”未使用六角括号〔〕，建议按国标改用如“××发〔2026〕1号”")
    if print_date and ZERO_PAD_DATE_RE.search(print_date):
        warnings.append(f"印发日期含补零（{print_date}），国标规范一般不补零")

    effective_pn = page_numbers
    if effective_pn == "auto":
        effective_pn = "standard" if profile in {"formal-preprinted", "formal-digital", "minutes"} else "center"
    is_formal = profile in {"formal-preprinted", "formal-digital", "minutes"}

    blocks: list[str] = []

    # 1. Letterhead / Header zone
    if profile == "formal-preprinted":
        extra_mm = max(letterhead_reserve_mm - 37.0, 0.0)
        if extra_mm > 0:
            blocks.append(_p("", jc="left", line_twips=mm_to_twips(extra_mm)))
        if effective_doc_no and effective_signer:
            # Upward doc: doc_no left-1-char, signer right-1-char on same line using borderless 2-col table
            blocks.append(_doc_no_signer_table(effective_doc_no, effective_signer))
        elif effective_doc_no:
            blocks.append(_p(_run(effective_doc_no, FONT_BODY, 32), jc="center", after=120))
        elif effective_signer:
            blocks.append(
                _p(
                    _run("签发人：", FONT_BODY, 32) + _run(effective_signer, FONT_H2, 32),
                    jc="right",
                    right_chars=100,
                    after=120,
                    emit_char_units=False,
                )
            )
        blocks.append(_blank_p())
        blocks.append(_blank_p())
    elif profile == "formal-digital":
        banner_text = (org or parsed.get("inline_org") or parsed["sign_unit"] or "").strip()
        if not org and not parsed.get("inline_org") and parsed["sign_unit"]:
            warnings.append("formal-digital 版式未显式传 --org，已临时借用落款单位作版头；正式红头通常须以“……文件”结尾，请显式传入 --org")
        if banner_text:
            b_lines, b_sz, b_line_twips = _redhead_banner_spec(banner_text, minutes=False)
            blocks.append(
                _p(_render_banner_runs(b_lines, b_sz), jc="center", line_twips=b_line_twips, before=100, after=240)
            )
        if effective_doc_no and effective_signer:
            blocks.append(_doc_no_signer_table(effective_doc_no, effective_signer, red_rule=False))
            blocks.append(_p(_run(" ", FONT_BODY, 8), jc="left", line_twips=60, after=80, bottom_border=("single", 18, RED_HEX)))
        elif effective_doc_no:
            blocks.append(
                _p(_run(effective_doc_no, FONT_BODY, 32), jc="center", after=160, bottom_border=("single", 18, RED_HEX))
            )
        elif effective_signer:
            blocks.append(
                _p(
                    _run("签发人：", FONT_BODY, 32) + _run(effective_signer, FONT_H2, 32),
                    jc="right",
                    right_chars=100,
                    after=160,
                    emit_char_units=False,
                    bottom_border=("single", 18, RED_HEX),
                )
            )
        else:
            blocks.append(_p(_run(" ", FONT_BODY, 8), jc="left", line_twips=120, bottom_border=("single", 18, RED_HEX)))
        blocks.append(_blank_p())
        blocks.append(_blank_p())
    elif profile == "minutes":
        if org:
            m_lines, m_sz, m_line_twips = _redhead_banner_spec(org, minutes=True)
            blocks.append(_p(_render_banner_runs(m_lines, m_sz), jc="center", line_twips=m_line_twips, after=120))
        if effective_doc_no:
            blocks.append(_p(_run(effective_doc_no, FONT_BODY, 32), jc="center", after=120, bottom_border=("single", 12, RED_HEX)))
        elif org:
            blocks.append(_p("", jc="left", line_twips=80, bottom_border=("single", 12, RED_HEX)))
        blocks.append(_blank_p())

    # 1.5 Optional header metadata lines (e.g. 办理类别：B类 / 公开属性：主动公开) above title
    if parsed.get("header_meta"):
        for hm_line in parsed["header_meta"]:
            blocks.append(_p(_run(hm_line, FONT_BODY, 32), jc="right", right_chars=100, emit_char_units=False, keep_next=True))
        blocks.append(_blank_p(keep_next=True))

    # 2. Main Title (独立样式，不入目录，二号方正小标宋简体，梯形/菱形智能断行，居中不加粗，固定行距31磅=620 twips)
    title_lines = _wrap_trapezoid_title(parsed["title"]) if parsed["title"] else []
    if parsed["title"] and not (profile == "minutes" and org and org.strip() == parsed["title"].strip()):
        title_runs_parts: list[str] = []
        for idx_t, t_seg in enumerate(title_lines):
            if idx_t > 0:
                title_runs_parts.append(f'<w:r>{_rpr(FONT_TITLE, 44)}<w:br/></w:r>')
            title_runs_parts.append(_run(t_seg, FONT_TITLE, 44))
        blocks.append(
            _p(
                "".join(title_runs_parts),
                jc="center",
                line_twips=620,
                before=0,
                after=0,
                style_id="GongwenTitle",
                keep_next=True,
            )
        )
        if parsed.get("subtitle"):
            blocks.append(
                _p(
                    _run(parsed["subtitle"], FONT_H2, 32),
                    jc="center",
                    line_twips=520,
                    before=40,
                    after=0,
                    keep_next=True,
                )
            )
        if profile == "ordinary" and effective_doc_no:
            blocks.append(_p(_run(effective_doc_no, FONT_BODY, 32), jc="center", after=80, keep_next=True))
        if profile == "ordinary" and signer:
            warnings.append("ordinary 版式不含红头签发人栏，传入的 --signer 未排入正文；正式上行红头请改用 formal-preprinted 或 formal-digital")
        blocks.append(_blank_p())

    # 3. Main Recipient
    if parsed["recipient"]:
        blocks.append(_p(_run(parsed["recipient"], FONT_BODY, 32), jc="left", keep_next=True))

    # 4. Body Paragraphs & Headings (with clean pre/post table breathing room & orphan sign-off protection)
    sign_units: list[str] = parsed.get("sign_units") or ([parsed["sign_unit"]] if parsed["sign_unit"] else [])
    sign_unit = sign_units[0] if sign_units else None
    sign_date = parsed["sign_date"]
    has_signoff = bool(sign_units or sign_date)
    body_items = parsed["body_items"]
    in_article_doc = any(k == "article" for k, _ in body_items)
    def _render_body_sequence(
        items_seq: list[tuple[str, object]],
        *,
        seq_in_article: bool,
        allow_signoff_bind: bool = False,
    ) -> int:
        added_headings = 0
        n_items = len(items_seq)
        for s_idx, (kind, text) in enumerate(items_seq):
            prev_item = items_seq[s_idx - 1] if s_idx > 0 else None
            next_item = items_seq[s_idx + 1] if s_idx + 1 < n_items else None
            next2_item = items_seq[s_idx + 2] if s_idx + 2 < n_items else None
            prev_is_table = prev_item is not None and prev_item[0] == "table"
            next_is_table = next_item is not None and next_item[0] == "table"
            if kind == "table" and isinstance(text, dict):
                n_cols_w = len(text.get("headers") or [])
                if n_cols_w >= 6:
                    warnings.append(
                        f"正文中嵌入了 {n_cols_w} 列宽表（≥6列），建议按 GB/T 9704 §8 移作另面横排附件或精简列数以保证阅读清晰度"
                    )
                next_is_tbl_footnote = (
                    next_item is not None
                    and next_item[0] == "body"
                    and bool(TABLE_FOOTNOTE_RE.match(str(next_item[1]).strip()))
                )
                blocks.append(
                    _render_markdown_table(
                        text,
                        table_style=table_style,
                        keep_with_footnote=next_is_tbl_footnote,
                    )
                )
                continue

            txt_s = str(text).strip()
            next_is_unit_before_tbl = (
                next_item is not None
                and next_item[0] == "body"
                and next2_item is not None
                and next2_item[0] == "table"
                and bool(TABLE_UNIT_LINE_RE.match(str(next_item[1]).strip()))
            )
            is_tbl_caption = (
                (next_is_table or next_is_unit_before_tbl)
                and (
                    (kind == "body" and _is_table_caption_text(txt_s))
                    or (kind in {"h2", "h3", "h4"} and len(txt_s) <= 44 and bool(TABLE_CAPTION_RE.match(txt_s)))
                )
            )
            is_tbl_unit = (
                kind == "body"
                and next_is_table
                and bool(TABLE_UNIT_LINE_RE.match(txt_s))
            )
            is_tbl_footnote = (
                kind == "body"
                and prev_is_table
                and bool(TABLE_FOOTNOTE_RE.match(txt_s))
            )

            if is_tbl_caption:
                blocks.append(
                    _p(
                        _run(txt_s, FONT_H1, 28, bold=True),
                        jc="center",
                        line_twips=420,
                        before=140,
                        after=40 if next_is_unit_before_tbl else 80,
                        keep_next=True,
                    )
                )
                continue
            if is_tbl_unit:
                next_tbl_cols = len(next_item[1].get("headers") or []) if (next_item and isinstance(next_item[1], dict)) else 4
                u_sz, _ = _table_font_size_and_pad(max(1, next_tbl_cols))
                prev_was_cap = (
                    prev_item is not None
                    and (
                        (prev_item[0] == "body" and _is_table_caption_text(str(prev_item[1]).strip()))
                        or (prev_item[0] in {"h2", "h3", "h4"} and len(str(prev_item[1]).strip()) <= 44 and bool(TABLE_CAPTION_RE.match(str(prev_item[1]).strip())))
                    )
                )
                blocks.append(
                    _p(
                        _run(txt_s, FONT_BODY, u_sz),
                        jc="right",
                        line_twips=320,
                        before=0 if prev_was_cap else 80,
                        after=40,
                        keep_next=True,
                    )
                )
                continue
            if is_tbl_footnote:
                prev_tbl_cols = len(prev_item[1].get("headers") or []) if (prev_item and isinstance(prev_item[1], dict)) else 4
                fn_sz = 24 if prev_tbl_cols >= 4 else 28
                fn_lt = 360 if prev_tbl_cols >= 4 else 420
                blocks.append(
                    _p(
                        _run(txt_s, FONT_BODY, fn_sz),
                        jc="both",
                        line_twips=fn_lt,
                        before=60,
                        after=120,
                    )
                )
                continue

            if _item_has_outline(kind, text, in_article_doc=seq_in_article):
                added_headings += 1

            if kind == "attendance" and s_idx > 0 and items_seq[s_idx - 1][0] != "attendance":
                blocks.append(_blank_p(keep_next=True))
            next_is_attendance = next_item is not None and next_item[0] == "attendance"
            est_att_lines = sum(
                max(1, math.ceil((_display_width_chars(a) + 3.0) / 28.0))
                for a in parsed["attachments"]
            )
            is_last_short_before_signoff = (
                allow_signoff_bind
                and s_idx == n_items - 1
                and has_signoff
                and (not parsed["attachments"] or (len(parsed["attachments"]) <= 3 and est_att_lines <= 6))
                and len(txt_s) <= 120
            )
            blocks.append(
                _render_inline_heading_or_body(
                    kind,
                    text,
                    before=160 if prev_is_table else 0,
                    after=140 if next_is_table else 0,
                    extra_keep_next=(next_is_table or is_last_short_before_signoff or (kind == "attendance" and next_is_attendance)),
                    in_article_doc=seq_in_article,
                    table_style=table_style,
                )
            )
        return added_headings

    heading_count = _render_body_sequence(body_items, seq_in_article=in_article_doc, allow_signoff_bind=True)

    # 5. Attachments Note (国标：正文下空一行，左空二字，多件悬挂对齐，纯 twips 保障 Word/WPS/LibreOffice 一致)
    if parsed["attachments"]:
        blocks.append(_blank_p(keep_next=True))
        att_total = len(parsed["attachments"])
        for idx_a, att_line in enumerate(parsed["attachments"]):
            kn = idx_a < att_total - 1 or has_signoff
            if idx_a == 0:
                m_num0 = re.match(r"^附件[：:]\s*(\d+\.\s*)", att_line)
                if m_num0:
                    num_c = _att_num_prefix_chars(m_num0.group(1))
                    blocks.append(
                        _p(
                            _run(att_line, FONT_BODY, 32),
                            left_chars=500 + num_c,
                            hanging_chars=300 + num_c,
                            emit_char_units=False,
                            keep_next=kn,
                        )
                    )
                else:
                    blocks.append(
                        _p(
                            _run(att_line, FONT_BODY, 32),
                            left_chars=500,
                            hanging_chars=300,
                            emit_char_units=False,
                            keep_next=kn,
                        )
                    )
            else:
                m_num = re.match(r"^(\d+\.\s*)", att_line)
                if m_num:
                    num_c = _att_num_prefix_chars(m_num.group(1))
                    blocks.append(
                        _p(
                            _run(att_line, FONT_BODY, 32),
                            left_chars=500 + num_c,
                            hanging_chars=num_c,
                            emit_char_units=False,
                            keep_next=kn,
                        )
                    )
                else:
                    blocks.append(
                        _p(
                            _run(att_line, FONT_BODY, 32),
                            left_chars=500,
                            emit_char_units=False,
                            keep_next=kn,
                        )
                    )

    # 6. Sign-off Unit(s) & Date (bind keepNext across separator blanks & signing units to prevent orphan sign-off pages)
    if has_signoff:
        if is_formal and seal_mode == "unstamped":
            blocks.append(_blank_p(keep_next=True))
            if sign_units and sign_date:
                max_uw = max(_signoff_width_chars(u) for u in sign_units)
                dw = _signoff_width_chars(sign_date)
                if len(sign_units) >= 2:
                    # Multi-unit joint unstamped sign-off (GB/T 9704 §7.3.5.3): left-align all signing units, date starts 2 chars right of units' first char
                    if max_uw >= dw + 2.0:
                        longest_rc = 200
                        date_rc = max(round((max_uw - dw - 2.0) * 100) + 200, 0)
                    else:
                        date_rc = 200
                        longest_rc = round((dw - max_uw + 2.0) * 100) + 200
                    for u in sign_units:
                        uw = _signoff_width_chars(u)
                        u_rc = max(round(longest_rc + (max_uw - uw) * 100), 0)
                        blocks.append(_p(_run(u, FONT_BODY, 32), jc="right", right_chars=u_rc, emit_char_units=False, keep_next=True))
                    blocks.append(_p(_run(sign_date, FONT_BODY, 32), jc="right", right_chars=date_rc, emit_char_units=False))
                else:
                    # Single-unit unstamped sign-off (GB/T 9704 §7.3.5.3): date starts 2 chars right of unit's first char
                    if max_uw >= dw + 2.0:
                        unit_rc = 200
                        date_rc = max(round((max_uw - dw - 2.0) * 100) + 200, 0)
                    else:
                        date_rc = 200
                        unit_rc = round((dw - max_uw + 2.0) * 100) + 200
                    blocks.append(_p(_run(sign_units[0], FONT_BODY, 32), jc="right", right_chars=unit_rc, emit_char_units=False, keep_next=True))
                    blocks.append(_p(_run(sign_date, FONT_BODY, 32), jc="right", right_chars=date_rc, emit_char_units=False))
            elif sign_units:
                max_uw = max(_signoff_width_chars(u) for u in sign_units)
                for i_u, u in enumerate(sign_units):
                    uw = _signoff_width_chars(u)
                    u_rc = max(round(200 + (max_uw - uw) * 50), 0)
                    blocks.append(_p(_run(u, FONT_BODY, 32), jc="right", right_chars=u_rc, emit_char_units=False, keep_next=(i_u < len(sign_units) - 1)))
            elif sign_date:
                blocks.append(_p(_run(sign_date, FONT_BODY, 32), jc="right", right_chars=200, emit_char_units=False))
        elif is_formal and seal_mode == "stamped":
            blocks.append(_blank_p(keep_next=True))
            blocks.append(_blank_p(keep_next=True))
            if sign_units and sign_date:
                dw = _signoff_width_chars(sign_date)
                date_rc = 400
                for u in sign_units:
                    uw = _signoff_width_chars(u)
                    unit_rc = max(round(date_rc + (dw - uw) * 50), 0)
                    blocks.append(_p(_run(u, FONT_BODY, 32), jc="right", right_chars=unit_rc, emit_char_units=False, keep_next=True))
                blocks.append(_p(_run(sign_date, FONT_BODY, 32), jc="right", right_chars=date_rc, emit_char_units=False))
            elif sign_units:
                max_uw = max(_signoff_width_chars(u) for u in sign_units)
                for i_u, u in enumerate(sign_units):
                    uw = _signoff_width_chars(u)
                    u_rc = max(round(400 + (max_uw - uw) * 50), 0)
                    blocks.append(_p(_run(u, FONT_BODY, 32), jc="right", right_chars=u_rc, emit_char_units=False, keep_next=(i_u < len(sign_units) - 1)))
            elif sign_date:
                blocks.append(_p(_run(sign_date, FONT_BODY, 32), jc="right", right_chars=400, emit_char_units=False))
        else:
            # ordinary / minutes: 3 blank lines (aligned with format-gbt9704.md), unit right-2-chars, date centered below
            blocks.append(_blank_p(keep_next=True))
            blocks.append(_blank_p(keep_next=True))
            blocks.append(_blank_p(keep_next=True))
            if sign_units and sign_date:
                max_uw = max(_signoff_width_chars(u) for u in sign_units)
                dw = _signoff_width_chars(sign_date)
                unit_rc = 200
                date_rc = max(round(unit_rc + (max_uw - dw) * 50), 0)
                for u in sign_units:
                    uw = _signoff_width_chars(u)
                    u_rc = max(round(unit_rc + (max_uw - uw) * 50), 0)
                    blocks.append(_p(_run(u, FONT_BODY, 32), jc="right", right_chars=u_rc, emit_char_units=False, keep_next=True))
                blocks.append(_p(_run(sign_date, FONT_BODY, 32), jc="right", right_chars=date_rc, emit_char_units=False))
            elif sign_units:
                max_uw = max(_signoff_width_chars(u) for u in sign_units)
                for i_u, u in enumerate(sign_units):
                    uw = _signoff_width_chars(u)
                    u_rc = max(round(200 + (max_uw - uw) * 50), 0)
                    blocks.append(_p(_run(u, FONT_BODY, 32), jc="right", right_chars=u_rc, emit_char_units=False, keep_next=(i_u < len(sign_units) - 1)))
            elif sign_date:
                blocks.append(_p(_run(sign_date, FONT_BODY, 32), jc="right", right_chars=200, emit_char_units=False))

    # Optional trailing contact / public-release postscript block directly below sign-off (GB/T 9704 §7.3.6)
    postscript_lines = parsed.get("postscript") or []
    if postscript_lines:
        if has_signoff:
            blocks.append(_blank_p())
        for ps_line in postscript_lines:
            blocks.append(_p(_run(ps_line, FONT_BODY, 32), first_line_chars=200))

    # Optional appended official document(s) for composite issuance notices (另面起排，GB/T 9704 §7.3.7：第1行标附件，第2行空行，第3行排标题)
    for app_doc in parsed.get("appended_docs") or []:
        first_break = True
        if app_doc.get("label"):
            blocks.append(_p(_run(app_doc["label"], FONT_H1, 32), jc="left", keep_next=True, page_break_before=True))
            blocks.append(_blank_p(keep_next=True))
            first_break = False
        app_title_lines = _wrap_trapezoid_title(app_doc["title"])
        app_t_runs: list[str] = []
        for idx_t, t_seg in enumerate(app_title_lines):
            if idx_t > 0:
                app_t_runs.append(f'<w:r>{_rpr(FONT_TITLE, 44)}<w:br/></w:r>')
            app_t_runs.append(_run(t_seg, FONT_TITLE, 44))
        blocks.append(
            _p(
                "".join(app_t_runs),
                jc="center",
                line_twips=620,
                style_id="GongwenTitle",
                keep_next=True,
                page_break_before=first_break,
            )
        )
        blocks.append(_blank_p())
        app_items = app_doc["body_items"]
        app_in_article = any(k == "article" for k, _ in app_items)
        heading_count += _render_body_sequence(app_items, seq_in_article=app_in_article, allow_signoff_bind=False)
        if app_doc.get("attachments"):
            blocks.append(_blank_p(keep_next=True))
            for att_line in app_doc["attachments"]:
                blocks.append(_p(_run(att_line, FONT_BODY, 32), left_chars=500, hanging_chars=300, emit_char_units=False))

    # Trial/external trailing notices are deliberately stripped before layout so AI disclaimers never print onto official paper.

    # Section properties (A4, GB/T 9704 margins, footers)
    footer_refs = ""
    if effective_pn == "standard":
        footer_refs = (
            '<w:footerReference w:type="default" r:id="rIdFooterOdd"/>'
            '<w:footerReference w:type="even" r:id="rIdFooterEven"/>'
        )
    elif effective_pn == "center":
        footer_refs = '<w:footerReference w:type="default" r:id="rIdFooterCenter"/>'

    def _make_sect_pr(f_refs: str, *, break_type: str | None = None) -> str:
        bt = f'<w:type w:val="{break_type}"/>' if break_type else ""
        return (
            "<w:sectPr>"
            f"{f_refs}{bt}"
            f'<w:pgSz w:w="{A4_W}" w:h="{A4_H}"/>'
            f'<w:pgMar w:top="{M_TOP}" w:right="{M_RIGHT}" w:bottom="{M_BOT}" w:left="{M_LEFT}" '
            f'w:header="{M_HEADER}" w:footer="{M_FOOTER}" w:gutter="0"/>'
            '<w:docGrid w:type="linesAndChars" w:linePitch="560" w:charSpace="-841"/>'
            "</w:sectPr>"
        )

    # 7. Optional Colophon (版记，四号仿宋，156mm 定宽表格保障 Word/WPS/QuickLook 一致渲染)
    need_empty_footer = False
    if effective_cc or print_org or print_date:
        p_org = (print_org or "").strip()
        p_date = (print_date or "").strip()
        if cc and not p_org and not p_date:
            warnings.append("仅提供了抄送机关，未提供印发机关与印发日期，版记未自动补填印发栏（如需完整版记请显式传入 --print-org 与 --print-date）")
        if colophon_separate_page:
            # GB/T 9704 §7.4: separate colophon page carries no page number footer;
            # use minimal 1pt carrier spacing so a full 22-line page never spills an extra blank page before the colophon
            need_empty_footer = True
            blocks.append(
                '<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="20" w:lineRule="exact"/>'
                f"{_make_sect_pr(footer_refs)}</w:pPr></w:p>"
            )
            blocks.append(_colophon_table(cc=effective_cc, print_org=p_org, print_date=p_date))
            blocks.append('<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="exact"/></w:pPr></w:p>')
            if effective_pn == "standard":
                empty_refs = (
                    '<w:footerReference w:type="default" r:id="rIdFooterEmpty"/>'
                    '<w:footerReference w:type="even" r:id="rIdFooterEmpty"/>'
                )
            else:
                empty_refs = '<w:footerReference w:type="default" r:id="rIdFooterEmpty"/>'
            sect_pr = _make_sect_pr(empty_refs, break_type="nextPage")
        else:
            blocks.append(_blank_p())
            blocks.append(_colophon_table(cc=effective_cc, print_org=p_org, print_date=p_date))
            sect_pr = _make_sect_pr(footer_refs)
    else:
        sect_pr = _make_sect_pr(footer_refs)

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<w:body>{''.join(blocks)}{sect_pr}</w:body>"
        "</w:document>"
    )

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:docDefaults><w:rPrDefault>"
        f"{_rpr(FONT_BODY, 32)}"
        "</w:rPrDefault><w:pPrDefault><w:pPr>"
        '<w:spacing w:before="0" w:after="0" w:line="560" w:lineRule="exact"/>'
        "</w:pPr></w:pPrDefault></w:docDefaults>"
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/>'
        f"{_rpr(FONT_BODY, 32)}"
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="GongwenTitle">'
        '<w:name w:val="公文标题"/>'
        '<w:basedOn w:val="Normal"/>'
        f"{_rpr(FONT_TITLE, 44)}"
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading1">'
        '<w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
        '<w:pPr><w:outlineLvl w:val="0"/></w:pPr>'
        f"{_rpr(FONT_H1, 32)}"
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading2">'
        '<w:name w:val="heading 2"/><w:basedOn w:val="Normal"/>'
        '<w:pPr><w:outlineLvl w:val="1"/></w:pPr>'
        f"{_rpr(FONT_H2, 32)}"
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading3">'
        '<w:name w:val="heading 3"/><w:basedOn w:val="Normal"/>'
        '<w:pPr><w:outlineLvl w:val="2"/></w:pPr>'
        f"{_rpr(FONT_BODY, 32, bold=True)}"
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading4">'
        '<w:name w:val="heading 4"/><w:basedOn w:val="Normal"/>'
        '<w:pPr><w:outlineLvl w:val="3"/></w:pPr>'
        f"{_rpr(FONT_BODY, 32)}"
        "</w:style>"
        "</w:styles>"
    )

    settings_flags = ""
    if is_formal:
        settings_flags += "<w:mirrorMargins/>"
    if effective_pn == "standard":
        settings_flags += "<w:evenAndOddHeaders/>"
    settings_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:settings xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"{settings_flags}"
        "<w:compat><w:compatSetting w:name=\"compatibilityMode\" w:uri=\"http://schemas.microsoft.com/office/word\" w:val=\"15\"/></w:compat>"
        "</w:settings>"
    )

    rels_entries = [
        '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>',
        '<Relationship Id="rIdSettings" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>',
        '<Relationship Id="rIdFontTable" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/fontTable" Target="fontTable.xml"/>',
    ]
    ct_overrides = [
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>',
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>',
        '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>',
        '<Override PartName="/word/fontTable.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.fontTable+xml"/>',
    ]
    extra_parts: dict[str, str] = {"word/fontTable.xml": _build_font_table_xml()}
    if effective_pn == "standard":
        rels_entries.append('<Relationship Id="rIdFooterOdd" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer_odd.xml"/>')
        rels_entries.append('<Relationship Id="rIdFooterEven" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer_even.xml"/>')
        ct_overrides.append('<Override PartName="/word/footer_odd.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>')
        ct_overrides.append('<Override PartName="/word/footer_even.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>')
        extra_parts["word/footer_odd.xml"] = _build_footer_xml("right", right_chars=100)
        extra_parts["word/footer_even.xml"] = _build_footer_xml("left", left_chars=100)
    elif effective_pn == "center":
        rels_entries.append('<Relationship Id="rIdFooterCenter" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer_center.xml"/>')
        ct_overrides.append('<Override PartName="/word/footer_center.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>')
        extra_parts["word/footer_center.xml"] = _build_footer_xml("center")
    if need_empty_footer:
        rels_entries.append('<Relationship Id="rIdFooterEmpty" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer_empty.xml"/>')
        ct_overrides.append('<Override PartName="/word/footer_empty.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>')
        extra_parts["word/footer_empty.xml"] = _build_empty_footer_xml()

    doc_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{''.join(rels_entries)}"
        "</Relationships>"
    )
    root_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f"{''.join(ct_overrides)}"
        "</Types>"
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    had_existing_output = output_path.exists()
    fd, tmp_name = tempfile.mkstemp(prefix=".build_docx_", suffix=".docx", dir=str(output_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types_xml.encode("utf-8"))
            zf.writestr("_rels/.rels", root_rels_xml.encode("utf-8"))
            zf.writestr("word/_rels/document.xml.rels", doc_rels_xml.encode("utf-8"))
            zf.writestr("word/document.xml", document_xml.encode("utf-8"))
            zf.writestr("word/styles.xml", styles_xml.encode("utf-8"))
            zf.writestr("word/settings.xml", settings_xml.encode("utf-8"))
            for part_name, part_xml in extra_parts.items():
                zf.writestr(part_name, part_xml.encode("utf-8"))

        # Self-verify ZIP integrity, GB/T 9704 OpenXML compliance, pagination estimate, and prose_lint
        has_colophon = bool(effective_cc or print_org or print_date)
        est_pages, tail_lines = _estimate_pagination(
            profile=profile,
            letterhead_reserve_mm=letterhead_reserve_mm,
            has_org=bool(org or (profile == "formal-digital" and (parsed.get("inline_org") or parsed["sign_unit"]))),
            has_doc_no=bool(effective_doc_no),
            title_line_count=len(title_lines),
            parsed=parsed,
            has_colophon=has_colophon,
            seal_mode=seal_mode,
        )
        pagination_note = ""
        if est_pages >= 2 and 1 <= tail_lines <= 3:
            colophon_tip = (
                "；若版记单独挤落末页，可在核页后改用 --colophon-separate-page 分节不编页码"
                if (has_colophon and not colophon_separate_page)
                else ""
            )
            pagination_note = (
                f"按国标22行/页粗略估算约{est_pages}页、末页余约{tail_lines}行（仅供参考，非实际渲染页数），"
                f"供用户印制前在 Word/WPS 核对分页{colophon_tip}，无需调用本机办公软件探针"
            )

        verify_report = verify_docx(tmp_path, profile=profile, page_numbers=effective_pn)
        if not verify_report["zip_ok"]:
            raise OSError(f"DOCX 自检失败: {verify_report.get('error')}")

        docx_fmt_findings: list = []
        extracted = read_docx(tmp_path, scope="main-document", format_findings=docx_fmt_findings)
        lint_items = scan(
            str(output_path),
            extracted,
            include_format=True,
            include_structure=True,
            delivery_mode="draft-body",
        )
        lint_items.extend(docx_fmt_findings)
        title_shell_labels: list[str] = []
        if parsed.get("title"):
            title_lint = scan(str(output_path), parsed["title"], include_format=False, include_structure=False, delivery_mode="draft-body")
            title_shell_labels = [
                it.label for it in title_lint if it.label in {"delivery-explanation", "delivery-boilerplate", "delivery-metadata"}
            ]
            if title_shell_labels:
                warnings.append("首行疑似对话或交付外壳，已阻断成稿校验，请去掉开场白后再生成正式 Word 文档")
        lint_labels = list(dict.fromkeys([item.label for item in lint_items] + title_shell_labels))
        blocking_lint_labels = list(
            dict.fromkeys([item.label for item in lint_items if item.severity == "high"] + title_shell_labels)
        )
        content_ok = len(blocking_lint_labels) == 0
        final_ok = verify_report["ok"] if format_only else (verify_report["ok"] and content_ok)

        if not final_ok and had_existing_output:
            warnings.append("成稿自检未通过，已保护既有正式文件未被覆盖")
        else:
            os.replace(tmp_path, output_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

    return {
        "ok": final_ok,
        "format_ok": verify_report["ok"],
        "content_ok": content_ok,
        "format_only": format_only,
        "output": str(output_path.resolve()),
        "profile": profile,
        "seal_mode": seal_mode,
        "page_numbers": effective_pn,
        "table_style": table_style,
        "mirror_margins": is_formal,
        "title": parsed["title"],
        "title_lines": title_lines,
        "body_paragraphs": len(parsed["body_items"]),
        "headings_with_outline": heading_count,
        "attachments": len(parsed["attachments"]),
        "extracted_nonws_chars": len(re.sub(r"\s+", "", extracted)),
        "estimated_pages": est_pages,
        "pages_verified": False,
        "tail_lines_on_last_page": tail_lines,
        "pagination_note": pagination_note,
        "zip_ok": verify_report["zip_ok"],
        "gbt9704_checks_passed": f"{verify_report['passed']}/{verify_report['total']}",
        "gbt9704_failed": verify_report["failed_items"],
        "lint_findings_count": len(lint_items),
        "lint_labels": lint_labels,
        "blocking_lint_labels": blocking_lint_labels,
        "warnings": warnings,
    }


def _estimate_pagination(
    *,
    profile: str,
    letterhead_reserve_mm: float,
    has_org: bool,
    has_doc_no: bool,
    title_line_count: int,
    parsed: dict,
    has_colophon: bool,
    seal_mode: str = "stamped",
) -> tuple[int, int]:
    """按 GB/T 9704-2012 每面 22 行 × 每行 28 字估算总页数与末页行数。"""
    lines = 0
    if profile == "formal-preprinted":
        lines += max(round((letterhead_reserve_mm - 37.0) / 9.88), 0) + (1 if has_doc_no else 0) + 2
    elif profile == "formal-digital":
        lines += (3 if has_org else 0) + (1 if has_doc_no else 0) + 2
    elif profile == "minutes":
        lines += (2 if has_org else 0) + (1 if has_doc_no else 0) + 1
    lines += (title_line_count + 1) if title_line_count else 0  # title + blank line
    if parsed["recipient"]:
        lines += max(1, math.ceil(_display_width_chars(parsed["recipient"]) / 28.0))
    for kind, item in parsed["body_items"]:
        if kind == "table" and isinstance(item, dict):
            lines += len(item.get("rows", [])) + 2
        else:
            w = _display_width_chars(str(item)) + 2.0  # first-line 2-char indent
            lines += max(1, math.ceil(w / 28.0))
    if parsed["attachments"]:
        lines += 1
        for att in parsed["attachments"]:
            lines += max(1, math.ceil((_display_width_chars(att) + 3.0) / 28.0))
    sign_units = parsed.get("sign_units") or ([parsed["sign_unit"]] if parsed["sign_unit"] else [])
    if sign_units or parsed["sign_date"]:
        if profile in {"formal-preprinted", "formal-digital"}:
            sign_blank = 1 if seal_mode == "unstamped" else 2
        else:
            sign_blank = 3
        lines += sign_blank + len(sign_units) + (1 if parsed["sign_date"] else 0)
    if parsed.get("postscript"):
        lines += len(parsed["postscript"])
    for app_doc in parsed.get("appended_docs") or []:
        # Appended doc starts on a new page; round current line count up to page boundary
        if lines % 22 != 0:
            lines += 22 - (lines % 22)
        lines += (2 if app_doc.get("label") else 0) + len(_wrap_trapezoid_title(app_doc["title"])) + 1
        for akind, aitem in app_doc["body_items"]:
            if akind == "table" and isinstance(aitem, dict):
                lines += len(aitem.get("rows", [])) + 2
            else:
                lines += max(1, math.ceil((_display_width_chars(str(aitem)) + 2.0) / 28.0))
    if has_colophon:
        lines += 3
    pages = max(1, math.ceil(lines / 22.0))
    tail = lines - (pages - 1) * 22
    return pages, tail


def verify_docx(docx_path: Path, *, profile: str | None = None, page_numbers: str = "auto") -> dict:
    """确定性核验任意 .docx 文件是否符合 GB/T 9704-2012 关键 OpenXML 版式规范。"""
    if not docx_path.is_file():
        return {"ok": False, "zip_ok": False, "error": f"文件不存在: {docx_path}", "passed": 0, "total": 0, "failed_items": ["file-exists"]}

    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

    def _w(tag: str) -> str:
        return f"{{{w_ns}}}{tag}"

    def _safe_read_xml_text(zf: zipfile.ZipFile, name: str, total_budget: list[int]) -> str:
        info = zf.getinfo(name)
        if info.file_size > 20 * 1024 * 1024:
            raise ValueError(f"DOCX 部件过大: {name}")
        if info.compress_size > 0 and (info.file_size / info.compress_size) > 100:
            raise ValueError(f"DOCX 部件压缩比异常: {name}")
        total_budget[0] += info.file_size
        if total_budget[0] > 60 * 1024 * 1024:
            raise ValueError("DOCX 累计解压体积超过安全上限")
        raw = zf.read(name)
        if len(raw) > 20 * 1024 * 1024:
            raise ValueError(f"DOCX 部件实际大小超过限制: {name}")
        raw_lower = raw.lower()
        if b"<!doctype" in raw_lower or b"<!entity" in raw_lower:
            raise ValueError(f"DOCX XML 含不安全 DTD 声明: {name}")
        if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
            decoded = raw.decode("utf-16", errors="ignore").lower()
            if "<!doctype" in decoded or "<!entity" in decoded:
                raise ValueError(f"DOCX XML 含不安全 DTD 声明: {name}")
        return raw.decode("utf-8", errors="replace")

    checks: list[tuple[str, bool, str]] = []
    try:
        with zipfile.ZipFile(docx_path, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                return {"ok": False, "zip_ok": False, "error": f"ZIP CRC 损坏: {bad}", "passed": 0, "total": 1, "failed_items": ["zip-crc"]}
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                return {"ok": False, "zip_ok": False, "error": f"无效 DOCX（缺少 word/document.xml）: {docx_path}", "passed": 0, "total": 1, "failed_items": ["document-xml"]}
            total_budget = [0]
            doc_xml = _safe_read_xml_text(zf, "word/document.xml", total_budget)
            sty_xml = _safe_read_xml_text(zf, "word/styles.xml", total_budget) if "word/styles.xml" in names else ""
            set_xml = _safe_read_xml_text(zf, "word/settings.xml", total_budget) if "word/settings.xml" in names else ""
            footer_names = sorted(n for n in names if re.fullmatch(r"word/footer[^/]*\.xml", n))
            if len(footer_names) > 50:
                raise ValueError("DOCX 页脚部件数量超过安全上限")
            footer_xmls = [_safe_read_xml_text(zf, n, total_budget) for n in footer_names]
            footer_all = "\n".join(footer_xmls)

            doc_root = ET.fromstring(doc_xml)
            sty_root = ET.fromstring(sty_xml) if sty_xml.strip() else None
    except (zipfile.BadZipFile, ET.ParseError, OSError, ValueError) as exc:
        return {"ok": False, "zip_ok": False, "error": f"无效或已损坏的 DOCX 文件: {exc}", "passed": 0, "total": 1, "failed_items": ["zip-valid"]}

    def _rfonts_matches(root: ET.Element | None, tokens: tuple[str, ...]) -> bool:
        if root is None:
            return False
        for rf in root.iter(_w("rFonts")):
            vals = " ".join(v for v in rf.attrib.values() if v)
            if any(tok in vals for tok in tokens):
                return True
        return False

    sect_prs = list(doc_root.iter(_w("sectPr")))
    has_a4 = any(
        (pgsz := sp.find(_w("pgSz"))) is not None
        and pgsz.get(_w("w")) == str(A4_W)
        and pgsz.get(_w("h")) == str(A4_H)
        for sp in sect_prs
    )
    has_margins = any(
        (pgmar := sp.find(_w("pgMar"))) is not None
        and pgmar.get(_w("top")) == str(M_TOP)
        and pgmar.get(_w("bottom")) == str(M_BOT)
        and pgmar.get(_w("left")) == str(M_LEFT)
        and pgmar.get(_w("right")) == str(M_RIGHT)
        for sp in sect_prs
    )
    normal_style = None
    heading_ids: set[str] = set()
    if sty_root is not None:
        for st in sty_root.findall(_w("style")):
            sid = st.get(_w("styleId")) or ""
            if sid == "Normal":
                normal_style = st
            if sid in {"Heading1", "Heading2", "Heading3", "Heading4"}:
                heading_ids.add(sid)

    has_body_font = _rfonts_matches(normal_style, ("仿宋_GB2312", "仿宋")) or _rfonts_matches(doc_root, ("仿宋_GB2312", "仿宋"))
    has_title_font = _rfonts_matches(doc_root, ("方正小标宋简体", "方正小标宋")) or _rfonts_matches(sty_root, ("方正小标宋简体", "方正小标宋"))
    has_28pt_spacing = any(
        sp.get(_w("line")) == "560" and sp.get(_w("lineRule")) == "exact"
        for root_el in (normal_style, doc_root, sty_root)
        if root_el is not None
        for sp in root_el.iter(_w("spacing"))
    )

    actual_sz = ""
    actual_mar = ""
    if sect_prs:
        pgsz0 = sect_prs[0].find(_w("pgSz"))
        if pgsz0 is not None:
            w0, h0 = pgsz0.get(_w("w")) or "", pgsz0.get(_w("h")) or ""
            if w0.isdigit() and h0.isdigit():
                actual_sz = f"（实测 {int(w0) * 25.4 / 1440.0:.1f}mm×{int(h0) * 25.4 / 1440.0:.1f}mm）"
        pgmar0 = sect_prs[0].find(_w("pgMar"))
        if pgmar0 is not None:
            mt, mb, ml, mr = (pgmar0.get(_w(k)) or "" for k in ("top", "bottom", "left", "right"))
            if all(v.isdigit() for v in (mt, mb, ml, mr)):
                actual_mar = (
                    f"（实测上{int(mt) * 25.4 / 1440.0:.1f}mm/下{int(mb) * 25.4 / 1440.0:.1f}mm"
                    f"/左{int(ml) * 25.4 / 1440.0:.1f}mm/右{int(mr) * 25.4 / 1440.0:.1f}mm）"
                )
    checks.append(("a4-page-size", has_a4, "A4 (210mm×297mm)" if has_a4 else f"A4 (210mm×297mm){actual_sz}"))
    checks.append(("gbt9704-margins", has_margins, "上37mm/下35mm/左28mm/右26mm" if has_margins else f"上37mm/下35mm/左28mm/右26mm{actual_mar}"))
    checks.append(("body-font-fangsong", has_body_font, "正文三号仿宋_GB2312"))
    checks.append(("title-font-xiaobiaosong", has_title_font, "标题二号方正小标宋简体"))
    checks.append(("exact-28pt-line-spacing", has_28pt_spacing, "28磅固定行距"))
    checks.append(("heading-styles-defined", heading_ids == {"Heading1", "Heading2", "Heading3", "Heading4"}, "Heading1-4 样式已定义"))
    if page_numbers == "none":
        checks.append(("page-number-footer-none", "PAGE" not in footer_all, "按参数关闭页码（无 PAGE 域）"))
    else:
        checks.append(("page-number-footer", "PAGE" in footer_all and "—" in footer_all, "一字线页码域"))

    if profile in {"formal-preprinted", "formal-digital", "minutes"}:
        checks.append(("mirror-margins", "mirrorMargins" in set_xml, "镜像页边距"))
        if page_numbers != "none":
            checks.append(("even-odd-footers", "evenAndOddHeaders" in set_xml and len(footer_xmls) >= 2, "奇偶不同页脚"))
    if profile == "formal-preprinted":
        checks.append(("no-redhead-drawn", f'w:val="{RED_HEX}"' not in doc_xml and 'w:val="FF0000"' not in doc_xml, "预印套打不重绘红头红线"))
    if profile == "formal-digital":
        checks.append(("digital-redhead-present", f'w:val="{RED_HEX}"' in doc_xml or 'w:val="FF0000"' in doc_xml, "电子红头含红色要素"))

    # Data table structural, grid-closure, shading, and pagination checks
    data_tbls = 0
    data_tbls_ok = 0
    for tbl in doc_root.iter(_w("tbl")):
        cap_el = tbl.find(f"{_w('tblPr')}/{_w('tblCaption')}")
        cap_val = cap_el.get(_w("val")) if cap_el is not None else ""
        tbl_bdr = tbl.find(f"{_w('tblPr')}/{_w('tblBorders')}")
        has_outer_v = False
        if tbl_bdr is not None:
            for side in ("left", "right"):
                sb = tbl_bdr.find(_w(side))
                if sb is not None and (sb.get(_w("val")) or "none") not in {"none", "nil"}:
                    has_outer_v = True
                    break
        if not has_outer_v and cap_val != "GBT9704_THREE_LINE":
            continue
        data_tbls += 1
        tw_el = tbl.find(f"{_w('tblPr')}/{_w('tblW')}")
        tw = int(tw_el.get(_w("w"), "0")) if tw_el is not None and (tw_el.get(_w("w")) or "").isdigit() else 0
        gcols = [int(c.get(_w("w"), "0")) for c in tbl.findall(f"{_w('tblGrid')}/{_w('gridCol')}") if (c.get(_w("w")) or "").isdigit()]
        rows = tbl.findall(_w("tr"))
        has_mar = tbl.find(f"{_w('tblPr')}/{_w('tblCellMar')}") is not None
        cant_split_ok = bool(rows) and all(r.find(f"{_w('trPr')}/{_w('cantSplit')}") is not None for r in rows)
        hdr_ok = len(rows) <= 1 or rows[0].find(f"{_w('trPr')}/{_w('tblHeader')}") is not None
        width_ok = tw > 0 and bool(gcols) and all(w >= 180 for w in gcols) and abs(sum(gcols) - tw) <= 10
        # OOXML grid closure: each row's sum of gridSpan (default 1) must match len(gridCol)
        grid_closed = bool(gcols) and all(
            sum(
                int(tc.find(f"{_w('tcPr')}/{_w('gridSpan')}").get(_w("val"), "1"))
                if tc.find(f"{_w('tcPr')}/{_w('gridSpan')}") is not None
                and (tc.find(f"{_w('tcPr')}/{_w('gridSpan')}").get(_w("val")) or "").isdigit()
                else 1
                for tc in r.findall(_w("tc"))
            )
            == len(gcols)
            for r in rows
        )
        no_solid_shd = all(
            (shd.get(_w("val")) or "").lower() != "solid"
            for shd in tbl.iter(_w("shd"))
        )
        if has_mar and cant_split_ok and hdr_ok and width_ok and grid_closed and no_solid_shd:
            data_tbls_ok += 1
    if data_tbls > 0:
        checks.append(
            (
                "data-tables-valid",
                data_tbls_ok == data_tbls,
                f"数据表格具备定宽网格闭合、内边距、跨页表头与防劈裂（{data_tbls_ok}/{data_tbls}）",
            )
        )

    failed = [name for name, ok, _ in checks if not ok]
    return {
        "ok": len(failed) == 0,
        "zip_ok": True,
        "file": str(docx_path.resolve()),
        "profile": profile or "auto",
        "page_numbers": page_numbers,
        "passed": len(checks) - len(failed),
        "total": len(checks),
        "failed_items": failed,
        "checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks],
    }


def _doc_no_signer_table(doc_no: str, signer: str, *, red_rule: bool = False) -> str:
    col_l = CONTENT_W // 2
    col_r = CONTENT_W - col_l
    bdr_bot = f'<w:bottom w:val="single" w:sz="18" w:space="0" w:color="{RED_HEX}"/>' if red_rule else '<w:bottom w:val="none"/>'
    return (
        "<w:tbl><w:tblPr>"
        f'<w:tblW w:w="{CONTENT_W}" w:type="dxa"/>'
        "<w:tblBorders>"
        '<w:top w:val="none"/><w:left w:val="none"/><w:right w:val="none"/>'
        f"{bdr_bot}"
        '<w:insideH w:val="none"/><w:insideV w:val="none"/>'
        "</w:tblBorders>"
        '<w:tblLayout w:type="fixed"/>'
        '<w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/><w:left w:w="120" w:type="dxa"/><w:right w:w="120" w:type="dxa"/></w:tblCellMar>'
        "</w:tblPr>"
        f'<w:tblGrid><w:gridCol w:w="{col_l}"/><w:gridCol w:w="{col_r}"/></w:tblGrid>'
        "<w:tr>"
        f'<w:tc><w:tcPr><w:tcW w:w="{col_l}" w:type="dxa"/><w:vAlign w:val="bottom"/></w:tcPr>{_p(_run(doc_no, FONT_BODY, 32), jc="left", left_chars=100, after=80, emit_char_units=False)}</w:tc>'
        f'<w:tc><w:tcPr><w:tcW w:w="{col_r}" w:type="dxa"/><w:vAlign w:val="bottom"/></w:tcPr>{_p(_run("签发人：", FONT_BODY, 32) + _run(signer, FONT_H2, 32), jc="right", right_chars=100, after=80, emit_char_units=False)}</w:tc>'
        "</w:tr></w:tbl>"
    )


def _colophon_table(*, cc: str | None, print_org: str, print_date: str) -> str:
    col_l = round(CONTENT_W * 0.58)
    col_r = CONTENT_W - col_l
    date_label = f"{print_date}印发" if print_date and not print_date.endswith("印发") else print_date
    rows: list[str] = []
    if cc:
        cc_clean = cc.strip()
        if cc_clean and not cc_clean.endswith("。"):
            cc_clean += "。"
        # GB/T 9704 §7.4.2: 左右各空一字，回行时与冒号后的首字对齐 (left=4字, hanging=3字 => 首行缩进1字，回行对齐抄送：后首字)
        cc_p = _p(_run(f"抄送：{cc_clean}", FONT_BODY, 28), jc="both", line_twips=440, left_chars=400, right_chars=100, hanging_chars=300, char_twips=2.8)
        cc_bottom_sz = "6" if (print_org or date_label) else "12"
        rows.append(
            "<w:tr><w:tc><w:tcPr>"
            f'<w:tcW w:w="{CONTENT_W}" w:type="dxa"/><w:gridSpan w:val="2"/>'
            "<w:tcBorders>"
            '<w:top w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            f'<w:bottom w:val="single" w:sz="{cc_bottom_sz}" w:space="0" w:color="000000"/>'
            '<w:left w:val="none"/><w:right w:val="none"/>'
            "</w:tcBorders></w:tcPr>"
            f"{cc_p}</w:tc></w:tr>"
        )
    if print_org or date_label:
        top_bdr = (
            '<w:top w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
            if cc
            else '<w:top w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
        )
        cell_bdr = (
            "<w:tcBorders>"
            f"{top_bdr}"
            '<w:bottom w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            '<w:left w:val="none"/><w:right w:val="none"/>'
            "</w:tcBorders>"
        )
        rows.append(
            "<w:tr>"
            f'<w:tc><w:tcPr><w:tcW w:w="{col_l}" w:type="dxa"/>{cell_bdr}</w:tcPr>'
            f'{_p(_run(print_org, FONT_BODY, 28), jc="left", left_chars=100, line_twips=440, char_twips=2.8)}</w:tc>'
            f'<w:tc><w:tcPr><w:tcW w:w="{col_r}" w:type="dxa"/>{cell_bdr}</w:tcPr>'
            f'{_p(_run(date_label, FONT_BODY, 28), jc="right", right_chars=100, line_twips=440, char_twips=2.8)}</w:tc>'
            "</w:tr>"
        )
    return (
        "<w:tbl><w:tblPr>"
        '<w:tblpPr w:leftFromText="0" w:rightFromText="0" w:topFromText="180" w:bottomFromText="0" '
        'w:vertAnchor="margin" w:horzAnchor="margin" w:tblpXSpec="center" w:tblpYSpec="bottom"/>'
        '<w:tblOverlap w:val="never"/>'
        f'<w:tblW w:w="{CONTENT_W}" w:type="dxa"/>'
        "<w:tblBorders>"
        '<w:top w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
        '<w:bottom w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
        '<w:insideH w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
        '<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        "</w:tblBorders>"
        '<w:tblLayout w:type="fixed"/>'
        '<w:tblCellMar><w:top w:w="60" w:type="dxa"/><w:bottom w:w="60" w:type="dxa"/><w:left w:w="80" w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tblCellMar>'
        "</w:tblPr>"
        f'<w:tblGrid><w:gridCol w:w="{col_l}"/><w:gridCol w:w="{col_r}"/></w:tblGrid>'
        f"{''.join(rows)}</w:tbl>"
    )


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", help="UTF-8 纯文本/Markdown 路径，或传 '-' 从标准输入读取。")
    parser.add_argument("--output", help="输出 .docx 文件路径。")
    parser.add_argument("--verify", help="仅核验模式：检测既有 .docx 文件是否符合 GB/T 9704 关键版式规范。")
    parser.add_argument("--profile", choices=PROFILES, default="ordinary")
    parser.add_argument("--title", help="显式指定主标题（省略时取首行）。")
    parser.add_argument("--org", help="发文机关标志（用于 formal-digital 或 minutes）。")
    parser.add_argument("--doc-no", help="发文字号（如“××发〔2026〕1号”）或纪要期号。")
    parser.add_argument("--signer", help="上行文签发人姓名（可选）。")
    parser.add_argument("--cc", help="版记抄送机关（可选，传入时自动生成版记）。")
    parser.add_argument("--print-org", help="版记印发机关（可选）。")
    parser.add_argument("--print-date", help="版记印发日期（如“2026年11月22日”，可选）。")
    parser.add_argument("--seal-mode", choices=SEAL_MODES, default="stamped")
    parser.add_argument("--page-numbers", choices=PAGE_NUMBER_MODES, default="auto")
    parser.add_argument("--table-style", choices=TABLE_STYLES, default="grid", help="数据表格样式：grid（公文全网格，默认）或 three-line（三线表，适合调研/可研报告）。")
    parser.add_argument("--letterhead-reserve-mm", type=float, default=72.0, help="formal-preprinted 首面预留红头高度（毫米，默认 72）。")
    parser.add_argument("--colophon-separate-page", action="store_true", help="将版记独立分节排于末页且不编页码（符合 GB/T 9704 §7.4）。")
    parser.add_argument("--overwrite", action="store_true", help="允许覆盖已存在的输出文件。")
    parser.add_argument("--format-only", action="store_true", help="仅按版式校验决定返回码（内容体检仍输出供参考，但不阻断成稿导出）。")
    args = parser.parse_args(argv)
    try:
        if args.verify:
            v_res = verify_docx(Path(args.verify), profile=args.profile, page_numbers=args.page_numbers)
            print(json.dumps(v_res, ensure_ascii=False, indent=2))
            return 0 if v_res["ok"] else 1
        if not args.input or not args.output:
            raise ValueError("生成模式必须同时提供 --input 和 --output（核验既有文件请用 --verify <docx>）")
        out_path = Path(args.output)
        if out_path.suffix.lower() != ".docx":
            raise ValueError(f"输出文件扩展名必须为 .docx: {out_path}")
        if args.input != "-":
            in_p = Path(args.input)
            if in_p.resolve() == out_path.resolve() or (in_p.exists() and out_path.exists() and os.path.samefile(in_p, out_path)):
                raise ValueError("禁止原地覆盖输入文件，请将 --output 指向新的 .docx 路径")
        if args.input == "-":
            if hasattr(sys.stdin, "buffer"):
                try:
                    raw = sys.stdin.buffer.read().decode("utf-8-sig")
                except UnicodeDecodeError as exc:
                    raise ValueError("标准输入包含非法 UTF-8 字节序列，请转换编码后重试") from exc
            else:
                raw = sys.stdin.read().lstrip("\ufeff")
                if any(0xD800 <= ord(ch) <= 0xDFFF for ch in raw):
                    raise ValueError("标准输入包含非法 UTF-8 字节序列，请转换编码后重试")
        else:
            raw_bytes = Path(args.input).read_bytes()
            raw = None
            for enc in ("utf-8-sig", "utf-8", "gb18030"):
                try:
                    raw = raw_bytes.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            if raw is None:
                raise ValueError(f"无法按 UTF-8 或 GB18030 解码输入文件: {args.input}")
        result = build_docx(
            raw,
            out_path,
            profile=args.profile,
            title=args.title,
            org=args.org,
            doc_no=args.doc_no,
            signer=args.signer,
            cc=args.cc,
            print_org=args.print_org,
            print_date=args.print_date,
            seal_mode=args.seal_mode,
            page_numbers=args.page_numbers,
            table_style=args.table_style,
            letterhead_reserve_mm=args.letterhead_reserve_mm,
            colophon_separate_page=args.colophon_separate_page,
            overwrite=args.overwrite,
            format_only=args.format_only,
        )
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        print("ERROR: interrupted by user", file=sys.stderr)
        return 130
    except (ValueError, OSError, zipfile.BadZipFile, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    try:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except BrokenPipeError:
        return 0
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
