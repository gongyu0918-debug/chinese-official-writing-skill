#!/usr/bin/env python3
"""Zero-dependency high-fidelity DOCX surgical patcher, Track Changes, and Comment injector.

Uses Python 3 standard library only (zipfile + xml.etree.ElementTree).
Preserves 100% of untouched ZIP entries (redheads, shapes, images, headers, footers, styles,
themes, tables) while supporting:
  1. --inspect <file.docx>: List body and table-cell paragraphs with indices and text.
  2. --input <src.docx> --output <dst.docx> --plan <-|plan.json>:
     - Surgical in-place text replacement preserving original run formatting (<w:rPr>)
     - Native Word Track Changes (<w:del> + <w:ins>) for accept/reject review workflows
     - Native Word Comments (<w:commentRangeStart>/<w:commentRangeEnd>/<w:commentReference> + word/comments.xml)
"""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import difflib
import io
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _cli_errors import (  # noqa: E402
    MAX_JSON_INPUT_BYTES,
    atomic_write_bytes,
    decode_utf8_stdin_bytes,
    diagnose_ooxml_file,
    format_cli_error,
    read_limited_bytes,
)

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
XML_NS = "http://www.w3.org/XML/1998/namespace"
W15_NS = "http://schemas.microsoft.com/office/word/2012/wordml"
COMMENTS_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments"
COMMENTS_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"

DEFAULT_NS = {
    "w": W_NS,
    "r": R_NS,
    "w15": W15_NS,
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "w14": "http://schemas.microsoft.com/office/word/2010/wordml",
    "v": "urn:schemas-microsoft-com:vml",
    "o": "urn:schemas-microsoft-com:office:office",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
    "wpg": "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup",
    "wpc": "http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas",
}


def _w(tag: str) -> str:
    return f"{{{W_NS}}}{tag}"


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _extract_root_xmlns(xml_bytes: bytes) -> list[tuple[str, str]]:
    """Extract all xmlns:prefix declarations from the document root opening tag."""
    m = re.search(rb"<[^?>!\s][^>]*>", xml_bytes[:16384])
    if not m:
        return []
    tag_str = m.group(0).decode("utf-8", errors="ignore")
    return re.findall(r'xmlns:([A-Za-z0-9_.-]+)=["\']([^"\']+)["\']', tag_str)


def _restore_missing_root_xmlns(serialized: bytes, orig_xmlns: list[tuple[str, str]]) -> bytes:
    """Re-attach any source root xmlns:* declarations (e.g. mc:Ignorable prefixes) pruned by ET."""
    if not orig_xmlns:
        return serialized
    m = re.search(rb"<[^?>!\s][^>]*>", serialized[:32768])
    if not m:
        return serialized
    tag_str = m.group(0).decode("utf-8", errors="replace")
    existing = set(re.findall(r'xmlns:([A-Za-z0-9_.-]+)=', tag_str))
    missing = [
        (p, u) for p, u in orig_xmlns
        if p != "xml" and not re.fullmatch(r"ns\d+", p) and p not in existing
    ]
    if not missing:
        return serialized
    parts = []
    for prefix, uri in missing:
        safe_uri = uri.replace("&", "&amp;").replace('"', "&quot;")
        parts.append(f' xmlns:{prefix}="{safe_uri}"')
    extra = "".join(parts).encode("utf-8")
    close_offset = m.end() - 2 if m.group(0).endswith(b"/>") else m.end() - 1
    return serialized[:close_offset] + extra + serialized[close_offset:]


def _register_namespaces_from_xml(xml_bytes: bytes) -> None:
    """Register standard + source document namespace prefixes so ET preserves prefixes cleanly."""
    for prefix, uri in DEFAULT_NS.items():
        ET.register_namespace(prefix, uri)
    head = xml_bytes[:16384].decode("utf-8", errors="ignore")
    for prefix, uri in re.findall(r'xmlns:([A-Za-z0-9_.-]+)=["\']([^"\']+)["\']', head):
        if prefix == "xml" or re.fullmatch(r"ns\d+", prefix):
            continue
        ET.register_namespace(prefix, uri)


def _iter_paragraphs(body: ET.Element, *, part_prefix: str = "body") -> list[tuple[int, str, ET.Element]]:
    """Collect all <w:p> nodes across body, tables, content controls, and textboxes in document order."""
    result: list[tuple[int, str, ET.Element]] = []
    seen_ids: set[int] = set()
    tbl_idx = 0
    txbx_idx = 0
    mc_alt = "{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent"
    mc_choice = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Choice"
    mc_fallback = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"

    def collect_textboxes(node: ET.Element, prefix: str) -> None:
        nonlocal txbx_idx
        for child in list(node):
            if child.tag == mc_alt:
                choice = child.find(mc_choice)
                fallback = child.find(mc_fallback)
                branch = choice if (choice is not None and any(True for _ in choice.iter(_w("txbxContent")))) else fallback
                if branch is not None:
                    collect_textboxes(branch, prefix)
                continue
            if child.tag == _w("txbxContent"):
                cur_tb = txbx_idx
                txbx_idx += 1
                walk_container(child, f"{prefix}.textbox[{cur_tb}]")
                continue
            collect_textboxes(child, prefix)

    def walk_container(container: ET.Element, prefix: str) -> None:
        nonlocal tbl_idx
        for child in list(container):
            if child.tag == _w("p"):
                pid = id(child)
                if pid not in seen_ids:
                    seen_ids.add(pid)
                    result.append((len(result), prefix, child))
                # Also collect nested textbox paragraphs inside drawings/picts of this paragraph
                collect_textboxes(child, prefix)
            elif child.tag == _w("tbl"):
                cur_t = tbl_idx
                tbl_idx += 1
                r_idx = 0

                def _iter_table_rows(tbl_container: ET.Element) -> list[ET.Element]:
                    out_rows: list[ET.Element] = []
                    for tc_node in list(tbl_container):
                        if tc_node.tag == _w("tr"):
                            out_rows.append(tc_node)
                        elif tc_node.tag == _w("sdt"):
                            sc = tc_node.find(_w("sdtContent"))
                            if sc is not None:
                                out_rows.extend(_iter_table_rows(sc))
                    return out_rows

                def _iter_row_cells(row_container: ET.Element) -> list[ET.Element]:
                    out_cells: list[ET.Element] = []
                    for rc_node in list(row_container):
                        if rc_node.tag == _w("tc"):
                            out_cells.append(rc_node)
                        elif rc_node.tag == _w("sdt"):
                            sc = rc_node.find(_w("sdtContent"))
                            if sc is not None:
                                out_cells.extend(_iter_row_cells(sc))
                    return out_cells

                for tr in _iter_table_rows(child):
                    c_idx = 0
                    for tc in _iter_row_cells(tr):
                        walk_container(tc, f"{prefix}.table[{cur_t}].r[{r_idx}].c[{c_idx}]" if prefix != "body" else f"table[{cur_t}].r[{r_idx}].c[{c_idx}]")
                        c_idx += 1
                    r_idx += 1
            elif child.tag == _w("sdt"):
                sdt_content = child.find(_w("sdtContent"))
                if sdt_content is not None:
                    walk_container(sdt_content, f"{prefix}.sdt")

    walk_container(body, part_prefix)
    return result


def _collect_mc_fallback_map(root: ET.Element) -> dict[int, list[ET.Element]]:
    """Map each <mc:Choice> textbox <w:p> id to its sibling <mc:Fallback> textbox <w:p> mirror list."""
    mc_alt = "{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent"
    mc_choice = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Choice"
    mc_fallback = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
    mapping: dict[int, list[ET.Element]] = {}
    for alt in root.iter(mc_alt):
        choice = alt.find(mc_choice)
        fallback = alt.find(mc_fallback)
        if choice is None or fallback is None:
            continue
        choice_ps = [p for tb in choice.iter(_w("txbxContent")) for p in tb.iter(_w("p"))]
        fallback_ps = [p for tb in fallback.iter(_w("txbxContent")) for p in tb.iter(_w("p"))]
        if not choice_ps or not fallback_ps:
            continue
        for idx, cp in enumerate(choice_ps):
            ordered: list[ET.Element] = []
            if idx < len(fallback_ps):
                ordered.append(fallback_ps[idx])
            for j, fp in enumerate(fallback_ps):
                if j != idx:
                    ordered.append(fp)
            mapping[id(cp)] = ordered
    return mapping


def _explode_compound_runs(p: ET.Element) -> None:
    """Split multi-child direct <w:r> elements into single-payload runs so <w:br/>/<w:tab/> are never dropped."""
    for child in list(p):
        if child.tag != _w("r"):
            continue
        rpr = child.find(_w("rPr"))
        payload = [c for c in list(child) if c.tag != _w("rPr")]
        if len(payload) <= 1:
            continue
        idx = list(p).index(child)
        p.remove(child)
        for offset_i, sub in enumerate(payload):
            new_r = ET.Element(_w("r"))
            if rpr is not None:
                new_r.append(copy.deepcopy(rpr))
            new_r.append(sub)
            p.insert(idx + offset_i, new_r)


def _strip_proof_errors(p: ET.Element) -> None:
    """Remove direct <w:proofErr> markers inside an edited paragraph to avoid orphaned spellStart/spellEnd tags."""
    for child in list(p):
        if child.tag == _w("proofErr"):
            p.remove(child)


NON_BREAKING_PARA_META_TAGS = frozenset({
    "pPr",
    "proofErr",
    "bookmarkStart",
    "bookmarkEnd",
    "commentRangeStart",
    "commentRangeEnd",
    "permStart",
    "permEnd",
})

ALLOWED_PLAN_KEYS = frozenset({"author", "replacements", "comments"})
ALLOWED_REPLACEMENT_KEYS = frozenset({"old", "new", "track_changes", "author", "p_index", "occurrence", "replace_all"})
ALLOWED_COMMENT_KEYS = frozenset({"anchor", "text", "author", "p_index", "occurrence"})
ALL_DOC_ID_TAGS = (
    "ins",
    "del",
    "moveFrom",
    "moveTo",
    "moveFromRangeStart",
    "moveFromRangeEnd",
    "moveToRangeStart",
    "moveToRangeEnd",
    "cellIns",
    "cellDel",
    "cellMerge",
    "tblGridChange",
    "tblPrExChange",
    "numberingChange",
    "bookmarkStart",
    "bookmarkEnd",
    "rPrChange",
    "pPrChange",
    "tblPrChange",
    "trPrChange",
    "tcPrChange",
    "sectPrChange",
    "commentRangeStart",
    "commentRangeEnd",
    "commentReference",
    "comment",
)
NON_BREAKING_RUN_META_TAGS = frozenset({
    "lastRenderedPageBreak",
    "proofErr",
    "permStart",
    "permEnd",
})


def _collect_direct_text_chunks(container: ET.Element) -> list[tuple[int, str]]:
    """Return contiguous direct-run text chunks as (raw_direct_offset, text) without bridging across ins/del/sdt/br/tab."""
    chunks: list[tuple[int, str]] = []
    cur_parts: list[str] = []
    cur_start = 0
    offset = 0

    def _flush() -> None:
        nonlocal cur_parts
        if cur_parts:
            chunks.append((cur_start, "".join(cur_parts)))
            cur_parts = []

    for child in list(container):
        local = child.tag.rsplit("}", 1)[-1]
        if child.tag == _w("r"):
            payload = [sub for sub in list(child) if sub.tag != _w("rPr")]
            if not payload:
                continue
            for sub in payload:
                if sub.tag == _w("t"):
                    txt = sub.text or ""
                    if txt:
                        if not cur_parts:
                            cur_start = offset
                        cur_parts.append(txt)
                        offset += len(txt)
                elif _local_tag(sub.tag) in NON_BREAKING_RUN_META_TAGS:
                    continue
                else:
                    # Non-text payload (<w:br>, <w:tab>, <w:drawing>, <w:fldChar>, etc.) breaks contiguity
                    _flush()
        elif local in NON_BREAKING_PARA_META_TAGS:
            continue
        else:
            # Intervening <w:ins>, <w:del>, <w:sdt>, <w:hyperlink>, etc. breaks direct-run contiguity
            _flush()
    _flush()
    return chunks


def _find_contiguous_span(container: ET.Element, needle: str, want_occ: int, seen_occ: int) -> tuple[int, int, int]:
    """Search needle strictly within contiguous direct-run chunks; return (start, end, updated_seen_occ)."""
    for chunk_start, chunk_txt in _collect_direct_text_chunks(container):
        search_from = 0
        while True:
            pos = chunk_txt.find(needle, search_from)
            if pos == -1:
                break
            seen_occ += 1
            if seen_occ == want_occ:
                abs_start = chunk_start + pos
                return abs_start, abs_start + len(needle), seen_occ
            search_from = pos + len(needle)
    return -1, -1, seen_occ


def _validate_optional_int(value: object, field_name: str, *, min_value: int, max_value: int | None = None) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"字段 {field_name} 必须为整数（收到 {type(value).__name__}）")
    if value < min_value or (max_value is not None and value > max_value):
        bound = f"{min_value}..{max_value}" if max_value is not None else f">={min_value}"
        raise ValueError(f"字段 {field_name}={value} 越界（有效范围 {bound}）")
    return value


def _collect_direct_text_runs(p: ET.Element) -> list[tuple[int, ET.Element, int, int, str]]:
    """Collect direct child <w:r> elements containing <w:t> text (skipping runs inside <w:del>/<w:ins>)."""
    runs: list[tuple[int, ET.Element, int, int, str]] = []
    offset = 0
    for child_idx, child in enumerate(list(p)):
        if child.tag != _w("r"):
            continue
        t_nodes = child.findall(_w("t"))
        if not t_nodes:
            continue
        text = "".join(t.text or "" for t in t_nodes)
        if not text:
            continue
        runs.append((child_idx, child, offset, offset + len(text), text))
        offset += len(text)
    return runs


def _iter_inline_sdt_contents(container: ET.Element) -> list[ET.Element]:
    """Collect <w:sdtContent> containers from direct inline <w:sdt> children (recursing into nested inline <w:sdt>)."""
    contents: list[ET.Element] = []
    for child in list(container):
        if child.tag == _w("sdt"):
            sdt_content = child.find(_w("sdtContent"))
            if sdt_content is not None:
                contents.append(sdt_content)
                contents.extend(_iter_inline_sdt_contents(sdt_content))
    return contents


def _iter_inline_link_containers(container: ET.Element) -> list[ET.Element]:
    """Collect direct <w:hyperlink> / <w:fldSimple> containers (including those nested inside inline <w:sdt>)."""
    links: list[ET.Element] = []
    for child in list(container):
        if child.tag in {_w("hyperlink"), _w("fldSimple")}:
            links.append(child)
        elif child.tag == _w("sdt"):
            sdt_content = child.find(_w("sdtContent"))
            if sdt_content is not None:
                links.extend(_iter_inline_link_containers(sdt_content))
    return links


def _is_gongwen_title_para(p: ET.Element) -> bool:
    ppr = p.find(_w("pPr"))
    if ppr is None:
        return False
    pstyle = ppr.find(_w("pStyle"))
    return pstyle is not None and (pstyle.get(_w("val")) or "") == "GongwenTitle"


def _collect_visible_segments(p: ET.Element) -> list[tuple[int, ET.Element, str, int, int, str]]:
    """Collect visible text segments across direct <w:r>, <w:ins>, inline <w:sdt>, <w:hyperlink>, and <w:fldSimple> (excluding <w:del>)."""
    segs: list[tuple[int, ET.Element, str, int, int, str]] = []
    offset = 0
    for child_idx, child in enumerate(list(p)):
        if child.tag == _w("r"):
            t_nodes = child.findall(_w("t"))
            if not t_nodes:
                continue
            text = "".join(t.text or "" for t in t_nodes)
            if not text:
                continue
            segs.append((child_idx, child, "r", offset, offset + len(text), text))
            offset += len(text)
        elif child.tag == _w("ins"):
            text = _para_visible_text(child)
            if not text:
                continue
            segs.append((child_idx, child, "ins", offset, offset + len(text), text))
            offset += len(text)
        elif child.tag == _w("moveTo"):
            text = _para_visible_text(child)
            if not text:
                continue
            segs.append((child_idx, child, "moveTo", offset, offset + len(text), text))
            offset += len(text)
        elif child.tag == _w("sdt"):
            sdt_content = child.find(_w("sdtContent"))
            if sdt_content is None:
                continue
            text = _para_visible_text(sdt_content)
            if not text:
                continue
            segs.append((child_idx, child, "sdt", offset, offset + len(text), text))
            offset += len(text)
        elif child.tag in {_w("hyperlink"), _w("fldSimple")}:
            text = _para_visible_text(child)
            if not text:
                continue
            kind = "hyperlink" if child.tag == _w("hyperlink") else "fldSimple"
            segs.append((child_idx, child, kind, offset, offset + len(text), text))
            offset += len(text)
    return segs


def _para_visible_text(p: ET.Element) -> str:
    """Read visible text of a paragraph (direct runs + inserted runs, skipping deleted runs)."""
    return "".join(seg[5] for seg in _collect_visible_segments(p))


def _clone_rpr(run_el: ET.Element) -> ET.Element | None:
    rpr = run_el.find(_w("rPr"))
    return copy.deepcopy(rpr) if rpr is not None else None


_XML_ILLEGAL_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")
_DOCX_MAX_XML_PART_BYTES = 20 * 1024 * 1024
_DOCX_MAX_PACKAGE_BYTES = 100 * 1024 * 1024
_DOCX_MAX_COMPRESSION_RATIO = 100
_DOCX_RATIO_FLOOR_BYTES = 512 * 1024
_DOCX_MAX_HF_PARTS = 50


def _has_dtd_payload(raw: bytes) -> bool:
    lower = raw.lower()
    if b"<!doctype" in lower or b"<!entity" in lower:
        return True
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        decoded = raw.decode("utf-16", errors="ignore").lower()
        if "<!doctype" in decoded or "<!entity" in decoded:
            return True
    elif b"\x00" in raw[:128]:
        for enc in ("utf-16-le", "utf-16-be"):
            decoded = raw[:65536].decode(enc, errors="ignore").lower()
            if "<!doctype" in decoded or "<!entity" in decoded:
                return True
    return False


def _safe_read_zip_member(zf: zipfile.ZipFile, name: str, total_budget: list[int], *, max_bytes: int) -> bytes:
    info = zf.getinfo(name)
    if info.file_size > max_bytes:
        raise ValueError(f"DOCX 部件过大: {name}")
    if info.compress_size > 0 and info.file_size > _DOCX_RATIO_FLOOR_BYTES and (info.file_size / info.compress_size) > _DOCX_MAX_COMPRESSION_RATIO:
        raise ValueError(f"DOCX 部件压缩比异常: {name}")
    with zf.open(info, "r") as stream:
        raw = stream.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError(f"DOCX 部件实际大小超过限制: {name}")
    if info.compress_size > 0 and len(raw) > _DOCX_RATIO_FLOOR_BYTES and (len(raw) / info.compress_size) > _DOCX_MAX_COMPRESSION_RATIO:
        raise ValueError(f"DOCX 部件压缩比异常: {name}")
    total_budget[0] += len(raw)
    if total_budget[0] > _DOCX_MAX_PACKAGE_BYTES:
        raise ValueError("DOCX 累计解压体积超过安全上限")
    return raw


def _safe_parse_xml(raw: bytes, label: str) -> ET.Element:
    if _has_dtd_payload(raw):
        raise ValueError(f"DOCX XML 含不安全 DTD 声明，已拒绝解析: {label}")
    return ET.fromstring(raw)


def _sanitize_xml_text(text: str) -> str:
    return _XML_ILLEGAL_CTRL_RE.sub("", text.replace("\x0b", " ").replace("\x0c", ""))


def _make_text_run(text: str, rpr: ET.Element | None, *, deleted: bool = False) -> ET.Element:
    r = ET.Element(_w("r"))
    if rpr is not None:
        r.append(copy.deepcopy(rpr))
    clean = _sanitize_xml_text(text).replace("\r\n", "\n").replace("\r", "\n")
    t_tag = _w("delText" if deleted else "t")
    if "\n" not in clean and "\t" not in clean:
        t = ET.SubElement(r, t_tag)
        t.set(f"{{{XML_NS}}}space", "preserve")
        t.text = clean
        return r
    parts = re.split(r"(\n|\t)", clean)
    for part in parts:
        if part == "\n":
            ET.SubElement(r, _w("br"))
        elif part == "\t":
            ET.SubElement(r, _w("tab"))
        elif part:
            t = ET.SubElement(r, t_tag)
            t.set(f"{{{XML_NS}}}space", "preserve")
            t.text = part
    return r


def _rpr_key(rpr: ET.Element | None) -> bytes:
    return ET.tostring(rpr, encoding="utf-8") if rpr is not None else b""


def _build_styled_runs(
    matched_runs: list[ET.Element],
    old_txt: str,
    new_txt: str,
    first_rpr: ET.Element | None,
) -> tuple[list[ET.Element], list[ET.Element], bool]:
    """Build deleted runs (preserving exact per-run rPr) and replacement runs (preserving cross-format boundaries)."""
    run_specs: list[tuple[str, ET.Element | None, bytes]] = []
    for r_el in matched_runs:
        r_txt = "".join(t.text or "" for t in r_el.findall(_w("t")))
        rpr = _clone_rpr(r_el)
        run_specs.append((r_txt, rpr, _rpr_key(rpr)))

    del_runs = [_make_text_run(txt, rpr, deleted=True) for txt, rpr, _ in run_specs if txt]
    if not del_runs and old_txt:
        del_runs = [_make_text_run(old_txt, first_rpr, deleted=True)]

    if not new_txt:
        return del_runs, [], False

    distinct_keys = {k for _, _, k in run_specs}
    joined_old = "".join(txt for txt, _, _ in run_specs)
    if len(distinct_keys) <= 1 or joined_old != old_txt or not old_txt:
        return del_runs, [_make_text_run(new_txt, first_rpr, deleted=False)], False

    char_styles: list[tuple[ET.Element | None, bytes]] = []
    for txt, rpr, key in run_specs:
        char_styles.extend([(rpr, key)] * len(txt))

    out_chars: list[tuple[str, ET.Element | None, bytes]] = []
    ambiguous = False
    sm = difflib.SequenceMatcher(None, old_txt, new_txt, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for idx_off, ch in enumerate(new_txt[j1:j2]):
                rpr, key = char_styles[i1 + idx_off]
                out_chars.append((ch, rpr, key))
        elif tag == "replace":
            span_keys = {char_styles[k][1] for k in range(i1, i2)}
            if len(span_keys) > 1:
                ambiguous = True
            rpr, key = char_styles[i1]
            for ch in new_txt[j1:j2]:
                out_chars.append((ch, rpr, key))
        elif tag == "insert":
            ref_idx = i1 if i1 < len(char_styles) else len(char_styles) - 1
            rpr, key = char_styles[ref_idx]
            for ch in new_txt[j1:j2]:
                out_chars.append((ch, rpr, key))

    ins_runs: list[ET.Element] = []
    for ch, rpr, key in out_chars:
        if ins_runs and ins_runs[-1][2] == key:
            ins_runs[-1][0].append(ch)
        else:
            ins_runs.append(([ch], rpr, key))
    return del_runs, [_make_text_run("".join(chars), rpr, deleted=False) for chars, rpr, _ in ins_runs], ambiguous


def _split_runs_at_span(p: ET.Element, start: int, end: int) -> tuple[list[ET.Element], ET.Element | None]:
    """Explode compound runs then split direct <w:r> runs at [start, end); return matched runs & first rPr."""
    _explode_compound_runs(p)
    runs = _collect_direct_text_runs(p)
    if not runs:
        return [], None

    # Split from right boundary first, then left boundary, keeping preceding offsets valid.
    for cut in (end, start):
        runs = _collect_direct_text_runs(p)
        for child_idx, r_el, r_start, r_end, r_text in runs:
            if r_start < cut < r_end:
                split_at = cut - r_start
                left_txt = r_text[:split_at]
                right_txt = r_text[split_at:]
                rpr = _clone_rpr(r_el)
                left_run = _make_text_run(left_txt, rpr)
                right_run = _make_text_run(right_txt, rpr)
                p.remove(r_el)
                p.insert(child_idx, left_run)
                p.insert(child_idx + 1, right_run)
                break

    runs = _collect_direct_text_runs(p)
    matched: list[ET.Element] = []
    first_rpr: ET.Element | None = None
    for _, r_el, r_start, r_end, _ in runs:
        if r_start >= start and r_end <= end:
            if first_rpr is None:
                first_rpr = _clone_rpr(r_el)
            matched.append(r_el)
    return matched, first_rpr


def _split_ins_at_offset(
    p: ET.Element,
    child_idx: int,
    ins_el: ET.Element,
    split_at: int,
    new_rev_id: str,
) -> None:
    """Split a <w:ins> element into two adjacent sibling <w:ins> elements at visible char offset split_at."""
    _explode_compound_runs(ins_el)
    runs = _collect_direct_text_runs(ins_el)
    split_child_pos: int | None = None
    for r_child_idx, r_el, r_start, r_end, r_text in runs:
        if r_start < split_at < r_end:
            local_cut = split_at - r_start
            rpr = _clone_rpr(r_el)
            left_run = _make_text_run(r_text[:local_cut], rpr)
            right_run = _make_text_run(r_text[local_cut:], rpr)
            ins_el.remove(r_el)
            ins_el.insert(r_child_idx, left_run)
            ins_el.insert(r_child_idx + 1, right_run)
            split_child_pos = r_child_idx + 1
            break
        if r_start == split_at:
            split_child_pos = r_child_idx
            break
    if split_child_pos is None:
        return
    trailing = list(ins_el)[split_child_pos:]
    if not trailing:
        return
    for node in trailing:
        ins_el.remove(node)
    right_ins = ET.Element(_w("ins"))
    right_ins.set(_w("id"), new_rev_id)
    if ins_el.get(_w("author")):
        right_ins.set(_w("author"), ins_el.get(_w("author")) or "")
    if ins_el.get(_w("date")):
        right_ins.set(_w("date"), ins_el.get(_w("date")) or "")
    for node in trailing:
        right_ins.append(node)
    p.insert(child_idx + 1, right_ins)


def _split_visible_at_span(
    p: ET.Element,
    start: int,
    end: int,
    alloc_rev_id=None,
) -> list[ET.Element]:
    """Locate visible nodes (<w:r>, <w:ins>, inline <w:sdt>) overlapping [start, end), splitting <w:r> and <w:ins> at exact boundaries."""
    _explode_compound_runs(p)
    if not _collect_visible_segments(p):
        return []

    for cut in (end, start):
        segs = _collect_visible_segments(p)
        for child_idx, el, kind, seg_start, seg_end, seg_text in segs:
            if not (seg_start < cut < seg_end):
                continue
            split_at = cut - seg_start
            if kind == "r":
                rpr = _clone_rpr(el)
                left_run = _make_text_run(seg_text[:split_at], rpr)
                right_run = _make_text_run(seg_text[split_at:], rpr)
                p.remove(el)
                p.insert(child_idx, left_run)
                p.insert(child_idx + 1, right_run)
                break
            if kind == "ins":
                next_id = alloc_rev_id() if callable(alloc_rev_id) else str(_max_existing_id(p, ("ins", "del")) + 1)
                _split_ins_at_offset(p, child_idx, el, split_at, next_id)
                break

    segs = _collect_visible_segments(p)
    return [el for _, el, _, seg_start, seg_end, _ in segs if seg_end > start and seg_start < end]


def _max_existing_id(root: ET.Element, tags: tuple[str, ...]) -> int:
    max_id = 0
    for tag in tags:
        for el in root.iter(_w(tag)):
            val = el.get(_w("id"))
            if val and val.isdigit():
                max_id = max(max_id, int(val))
    return max_id


def _header_footer_part_names(names: list[str] | set[str]) -> list[str]:
    return sorted(
        n for n in names
        if re.fullmatch(r"word/(?:header|footer)[^/]*\.xml", n)
    )


def inspect_docx(docx_path: Path) -> dict:
    """Return read-only summary of all non-empty paragraphs across body, tables, textboxes, and headers/footers."""
    if not docx_path.is_file():
        raise FileNotFoundError(f"文件不存在: {docx_path}")
    try:
        with zipfile.ZipFile(docx_path, "r") as zf:
            names = zf.namelist()
            if "word/document.xml" not in names:
                raise ValueError(f"无效 DOCX（缺少 word/document.xml）: {docx_path}")
            hf_names = _header_footer_part_names(names)
            if len(hf_names) > _DOCX_MAX_HF_PARTS:
                raise ValueError("DOCX 页眉/页脚部件数量超过安全上限")
            total_budget = [0]
            doc_xml = _safe_read_zip_member(zf, "word/document.xml", total_budget, max_bytes=_DOCX_MAX_XML_PART_BYTES)
            hf_xmls = [(n, _safe_read_zip_member(zf, n, total_budget, max_bytes=_DOCX_MAX_XML_PART_BYTES)) for n in hf_names]
            has_comments = "word/comments.xml" in names
            comments_xml = _safe_read_zip_member(zf, "word/comments.xml", total_budget, max_bytes=_DOCX_MAX_XML_PART_BYTES) if has_comments else None
            parts_count = len(names)

        root = _safe_parse_xml(doc_xml, "word/document.xml")
        parsed_hf = [(n, _safe_parse_xml(b, n)) for n, b in hf_xmls]
    except (zipfile.BadZipFile, ET.ParseError) as exc:
        diag = diagnose_ooxml_file(docx_path, expected="docx")
        raise ValueError(diag or f"无效或已损坏的 DOCX 文件: {docx_path} ({exc})") from exc
    body = root.find(_w("body"))
    if body is None:
        raise ValueError("DOCX 缺少 <w:body>")

    comments_info: list[dict] = []
    if comments_xml is not None:
        try:
            c_root = _safe_parse_xml(comments_xml, "word/comments.xml")
            for c_el in c_root.findall(_w("comment")):
                c_txt = "".join(t.text or "" for t in c_el.iter(_w("t"))).strip()
                comments_info.append({
                    "id": c_el.get(_w("id")) or "",
                    "author": c_el.get(_w("author")) or "",
                    "date": c_el.get(_w("date")) or "",
                    "text": c_txt,
                })
        except ET.ParseError:
            comments_info.clear()

    items = []
    next_idx = 0
    for _, loc, p in _iter_paragraphs(body, part_prefix="body"):
        txt = _para_visible_text(p)
        if not txt.strip():
            next_idx += 1
            continue
        has_rev = (p.find(_w("ins")) is not None) or (p.find(_w("del")) is not None)
        items.append({
            "p_index": next_idx,
            "location": loc,
            "text": txt,
            "has_track_changes": has_rev,
        })
        next_idx += 1

    for hf_name, hf_root in parsed_hf:
        short_name = Path(hf_name).name
        for _, loc, p in _iter_paragraphs(hf_root, part_prefix=short_name):
            txt = _para_visible_text(p)
            if not txt.strip():
                next_idx += 1
                continue
            has_rev = (p.find(_w("ins")) is not None) or (p.find(_w("del")) is not None)
            items.append({
                "p_index": next_idx,
                "location": loc,
                "text": txt,
                "has_track_changes": has_rev,
            })
            next_idx += 1

    return {
        "file": str(docx_path.resolve()),
        "parts_count": parts_count,
        "has_comments_part": has_comments,
        "comments_count": len(comments_info),
        "comments": comments_info,
        "non_empty_paragraphs": len(items),
        "paragraphs": items,
    }


def _register_comments_content_type(ct_bytes: bytes) -> bytes:
    ET.register_namespace("", CT_NS)
    root = _safe_parse_xml(ct_bytes, "[Content_Types].xml")
    for ov in root.findall(f"{{{CT_NS}}}Override"):
        if ov.get("PartName") == "/word/comments.xml":
            return ct_bytes
    ov = ET.SubElement(root, f"{{{CT_NS}}}Override")
    ov.set("PartName", "/word/comments.xml")
    ov.set("ContentType", COMMENTS_CONTENT_TYPE)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _register_comments_relationship(rels_bytes: bytes) -> bytes:
    ET.register_namespace("", REL_NS)
    root = _safe_parse_xml(rels_bytes, "word/_rels/document.xml.rels")
    max_num = 0
    for rel in root.findall(f"{{{REL_NS}}}Relationship"):
        if rel.get("Type") == COMMENTS_REL_TYPE or rel.get("Target") == "comments.xml":
            return rels_bytes
        rid = rel.get("Id", "")
        m = re.match(r"^rId(\d+)$", rid)
        if m:
            max_num = max(max_num, int(m.group(1)))
    rel = ET.SubElement(root, f"{{{REL_NS}}}Relationship")
    rel.set("Id", f"rId{max_num + 1}")
    rel.set("Type", COMMENTS_REL_TYPE)
    rel.set("Target", "comments.xml")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _build_or_append_comments_xml(existing_bytes: bytes | None, new_comments: list[tuple[int, str, str, str]]) -> bytes:
    ET.register_namespace("w", W_NS)
    ET.register_namespace("w15", W15_NS)
    orig_xmlns: list[tuple[str, str]] = []
    if existing_bytes:
        orig_xmlns = _extract_root_xmlns(existing_bytes)
        _register_namespaces_from_xml(existing_bytes)
        root = _safe_parse_xml(existing_bytes, "word/comments.xml")
    else:
        root = ET.Element(_w("comments"))

    for cid, author, iso_date, text in new_comments:
        c = ET.SubElement(root, _w("comment"))
        c.set(_w("id"), str(cid))
        c.set(_w("author"), author)
        c.set(_w("date"), iso_date)
        for line in text.splitlines() or [text]:
            p = ET.SubElement(c, _w("p"))
            r = ET.SubElement(p, _w("r"))
            t = ET.SubElement(r, _w("t"))
            t.set(f"{{{XML_NS}}}space", "preserve")
            t.text = line
    serialized = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return _restore_missing_root_xmlns(serialized, orig_xmlns) if orig_xmlns else serialized


def patch_docx(
    input_path: Path,
    output_path: Path,
    plan: dict,
    *,
    overwrite: bool = False,
) -> dict:
    """Apply surgical replacements, Track Changes, and/or Comments while preserving all other DOCX parts."""
    if not input_path.is_file():
        raise FileNotFoundError(f"源文件不存在: {input_path}")
    if input_path.resolve() == output_path.resolve() or (
        output_path.exists() and os.path.samefile(input_path, output_path)
    ):
        raise ValueError("禁止原地覆盖原稿，请将 --output 指向新文件路径")
    if output_path.exists() and not overwrite:
        raise FileExistsError(f"目标文件已存在（如需覆盖请显式传 --overwrite）: {output_path}")
    if not isinstance(plan, dict):
        raise ValueError("修改计划必须为 JSON 对象")
    unknown_top = sorted(set(plan.keys()) - ALLOWED_PLAN_KEYS)
    if unknown_top:
        raise ValueError(
            f"修改计划含未识别顶层字段: {', '.join(unknown_top)}（仅支持 author / replacements / comments）"
        )
    if "author" in plan and plan["author"] is not None and not isinstance(plan["author"], str):
        raise ValueError("顶层字段 author 必须为字符串")

    default_author = _sanitize_xml_text(str(plan.get("author") or "公文核稿")) or "公文核稿"
    replacements = plan.get("replacements") if plan.get("replacements") is not None else []
    comments = plan.get("comments") if plan.get("comments") is not None else []
    if not isinstance(replacements, list) or not isinstance(comments, list):
        raise ValueError("replacements 与 comments 必须为列表")

    iso_now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    try:
        with zipfile.ZipFile(input_path, "r") as zf:
            names = zf.namelist()
            if "word/document.xml" not in names:
                raise ValueError(f"无效 DOCX（缺少 word/document.xml）: {input_path}")
            hf_names = _header_footer_part_names(names)
            if len(hf_names) > _DOCX_MAX_HF_PARTS:
                raise ValueError("DOCX 页眉/页脚部件数量超过安全上限")
            total_budget = [0]
            entries = {}
            for name in names:
                part_cap = _DOCX_MAX_XML_PART_BYTES if name.lower().endswith((".xml", ".rels")) else _DOCX_MAX_PACKAGE_BYTES
                entries[name] = _safe_read_zip_member(zf, name, total_budget, max_bytes=part_cap)

        doc_bytes = entries["word/document.xml"]
        orig_xmlns = _extract_root_xmlns(doc_bytes)
        _register_namespaces_from_xml(doc_bytes)
        root = _safe_parse_xml(doc_bytes, "word/document.xml")

        # Parse document.xml plus any header/footer parts (only mutated parts will be re-serialized)
        part_meta: dict[str, tuple[ET.Element, bytes, list[tuple[str, str]]]] = {
            "word/document.xml": (root, doc_bytes, orig_xmlns),
        }
        parsed_hf_entries: list[tuple[str, ET.Element]] = []
        for hf_name in hf_names:
            hf_bytes = entries[hf_name]
            hf_xmlns = _extract_root_xmlns(hf_bytes)
            _register_namespaces_from_xml(hf_bytes)
            hf_root = _safe_parse_xml(hf_bytes, hf_name)
            part_meta[hf_name] = (hf_root, hf_bytes, hf_xmlns)
            parsed_hf_entries.append((hf_name, hf_root))

        aux_roots: list[tuple[ET.Element, tuple[str, ...]]] = []
        for aux_part, aux_tags in (
            ("word/comments.xml", ALL_DOC_ID_TAGS),
            ("word/footnotes.xml", ALL_DOC_ID_TAGS + ("footnote",)),
            ("word/endnotes.xml", ALL_DOC_ID_TAGS + ("endnote",)),
        ):
            if aux_part in entries:
                aux_roots.append((_safe_parse_xml(entries[aux_part], aux_part), aux_tags))
    except (zipfile.BadZipFile, ET.ParseError) as exc:
        diag = diagnose_ooxml_file(input_path, expected="docx")
        raise ValueError(diag or f"无效或已损坏的 DOCX 文件: {input_path} ({exc})") from exc
    body = root.find(_w("body"))
    if body is None:
        raise ValueError("DOCX 缺少 <w:body>")

    fallback_mirrors: dict[int, list[ET.Element]] = _collect_mc_fallback_map(body)
    paragraphs: list[tuple[int, str, str, ET.Element]] = []
    for _, loc, p in _iter_paragraphs(body, part_prefix="body"):
        paragraphs.append((len(paragraphs), "word/document.xml", loc, p))

    for hf_name, hf_root in parsed_hf_entries:
        fallback_mirrors.update(_collect_mc_fallback_map(hf_root))
        short_name = Path(hf_name).name
        for _, loc, p in _iter_paragraphs(hf_root, part_prefix=short_name):
            paragraphs.append((len(paragraphs), hf_name, loc, p))
    p_meta: dict[int, tuple[int, str]] = {id(p): (idx, loc) for idx, _, loc, p in paragraphs}

    # Unified monotonic w:id allocator across all revisions, bookmarks, footnotes, endnotes, and comments (ECMA-376 §17.13.5)
    next_id = max(_max_existing_id(pm[0], ALL_DOC_ID_TAGS) for pm in part_meta.values())
    for aux_root, aux_tags in aux_roots:
        next_id = max(next_id, _max_existing_id(aux_root, aux_tags))

    def _alloc_id() -> int:
        nonlocal next_id
        next_id += 1
        return next_id

    applied_plain = 0
    applied_tracked = 0
    applied_comments = 0
    applied_details: list[dict] = []
    missed: list[dict] = []
    warnings: list[str] = []
    comments_to_write: list[tuple[int, str, str, str]] = []
    mutated_parts: set[str] = set()

    def _count_contiguous_occurrences(container: ET.Element, needle: str) -> int:
        count = 0
        for _, chunk_txt in _collect_direct_text_chunks(container):
            pos = 0
            while True:
                hit = chunk_txt.find(needle, pos)
                if hit == -1:
                    break
                count += 1
                pos = hit + len(needle)
        return count

    def _find_target_para(needle: str, p_index: int | None, occurrence: int | None) -> tuple[str | None, ET.Element | None, int, int]:
        candidates = [paragraphs[p_index]] if p_index is not None else paragraphs
        seen_occ = 0
        want_occ = occurrence if occurrence is not None else 1
        for _, part_name, _, p in candidates:
            start, end, seen_occ = _find_contiguous_span(p, needle, want_occ, seen_occ)
            if start != -1:
                return part_name, p, start, end
        return None, None, -1, -1

    def _find_inline_sdt_target(needle: str, p_index: int | None, occurrence: int | None) -> tuple[str | None, ET.Element | None, ET.Element | None, int, int]:
        """Fallback for edits targeting text inside inline content controls (<w:p>/<w:sdt>/<w:sdtContent>)."""
        candidates = [paragraphs[p_index]] if p_index is not None else paragraphs
        seen_occ = 0
        want_occ = occurrence if occurrence is not None else 1
        for _, part_name, _, p in candidates:
            for sdt_content in _iter_inline_sdt_contents(p):
                start, end, seen_occ = _find_contiguous_span(sdt_content, needle, want_occ, seen_occ)
                if start != -1:
                    return part_name, p, sdt_content, start, end
        return None, None, None, -1, -1

    def _find_inline_link_target(needle: str, p_index: int | None, occurrence: int | None) -> tuple[str | None, ET.Element | None, ET.Element | None, int, int]:
        """Fallback for edits targeting text inside <w:hyperlink> or <w:fldSimple>."""
        candidates = [paragraphs[p_index]] if p_index is not None else paragraphs
        seen_occ = 0
        want_occ = occurrence if occurrence is not None else 1
        for _, part_name, _, p in candidates:
            for link_el in _iter_inline_link_containers(p):
                start, end, seen_occ = _find_contiguous_span(link_el, needle, want_occ, seen_occ)
                if start != -1:
                    return part_name, p, link_el, start, end
        return None, None, None, -1, -1

    def _find_ins_target(
        needle: str,
        p_index: int | None,
        occurrence: int | None,
        *,
        allowed_ins_ids: set[int] | None = None,
    ) -> tuple[str | None, ET.Element | None, ET.Element | None, int, int]:
        """Fallback for second-pass edits targeting text inside an existing <w:ins> revision block."""
        candidates = [paragraphs[p_index]] if p_index is not None else paragraphs
        seen_occ = 0
        want_occ = occurrence if occurrence is not None else 1
        for _, part_name, _, p in candidates:
            for ins_el in p.findall(_w("ins")):
                if allowed_ins_ids is not None and id(ins_el) not in allowed_ins_ids:
                    continue
                start, end, seen_occ = _find_contiguous_span(ins_el, needle, want_occ, seen_occ)
                if start != -1:
                    return part_name, p, ins_el, start, end
        return None, None, None, -1, -1

    def _find_gongwen_title_br_target(
        needle: str,
        p_index: int | None,
        occurrence: int | None,
    ) -> tuple[str | None, ET.Element | None, int, int]:
        """Fallback ONLY for GongwenTitle paragraphs whose soft trapezoid <w:br/> splits a title string."""
        candidates = [paragraphs[p_index]] if p_index is not None else paragraphs
        seen_occ = 0
        want_occ = occurrence if occurrence is not None else 1
        for _, part_name, _, p in candidates:
            if not _is_gongwen_title_para(p):
                continue
            direct_runs = _collect_direct_text_runs(p)
            full_txt = "".join(r[4] for r in direct_runs)
            search_from = 0
            while True:
                pos = full_txt.find(needle, search_from)
                if pos == -1:
                    break
                seen_occ += 1
                if seen_occ == want_occ:
                    return part_name, p, pos, pos + len(needle)
                search_from = pos + len(needle)
        return None, None, -1, -1

    def _matches_across_br_in_body(needle: str, p_index: int | None) -> bool:
        candidates = [paragraphs[p_index]] if p_index is not None else paragraphs
        for _, _, _, p in candidates:
            if _is_gongwen_title_para(p):
                continue
            has_br = any(r.find(_w("br")) is not None for r in p.findall(_w("r")))
            if not has_br:
                continue
            joined = "".join(r[4] for r in _collect_direct_text_runs(p))
            if needle in joined:
                return True
        return False

    def _find_comment_target(needle: str, p_index: int | None, occurrence: int | None) -> tuple[ET.Element | None, int, int, str | None]:
        # ECMA-376 §17.3.3.31: comments are only valid in document.xml main/table body, NEVER inside <w:txbxContent>
        if p_index is not None:
            _, p_part, p_loc, _ = paragraphs[p_index]
            if p_part != "word/document.xml":
                return None, -1, -1, "页眉/页脚段落不支持直接挂载批注"
            if ".textbox[" in p_loc:
                return None, -1, -1, "文本框内段落不支持直接挂载批注（ECMA-376 限制）"
            candidates = [paragraphs[p_index]]
        else:
            candidates = [
                item for item in paragraphs
                if item[1] == "word/document.xml" and ".textbox[" not in item[2]
            ]
        seen_occ = 0
        want_occ = occurrence if occurrence is not None else 1
        for _, _, _, p in candidates:
            segs = _collect_visible_segments(p)
            visible_txt = "".join(seg[5] for seg in segs)
            search_from = 0
            while True:
                pos = visible_txt.find(needle, search_from)
                if pos == -1:
                    break
                seen_occ += 1
                if seen_occ == want_occ:
                    return p, pos, pos + len(needle), None
                search_from = pos + len(needle)
        return None, -1, -1, None

    def _local_occurrence_at(container: ET.Element, needle: str, target_start: int) -> int:
        """Return 1-based contiguous occurrence index of needle at target_start within container."""
        occ_idx = 0
        for chunk_start, chunk_txt in _collect_direct_text_chunks(container):
            pos = 0
            while True:
                hit = chunk_txt.find(needle, pos)
                if hit == -1:
                    break
                occ_idx += 1
                if chunk_start + hit == target_start:
                    return occ_idx
                pos = hit + len(needle)
        return 1

    def _sync_mc_fallback(
        choice_p: ET.Element,
        old_txt: str,
        new_txt: str,
        *,
        tracked: bool,
        author: str,
        local_occ: int = 1,
    ) -> None:
        """Mirror a <mc:Choice> textbox replacement into its sibling <mc:Fallback> VML textbox at matching local_occ."""
        mirrors = fallback_mirrors.get(id(choice_p))
        if not mirrors:
            return
        for fb_p in mirrors:
            fb_start, fb_end, _ = _find_contiguous_span(fb_p, old_txt, local_occ, 0)
            if fb_start != -1:
                m_runs, f_rpr = _split_runs_at_span(fb_p, fb_start, fb_end)
                if not m_runs:
                    return
                _strip_proof_errors(fb_p)
                ins_idx = list(fb_p).index(m_runs[0])
                for r_el in m_runs:
                    fb_p.remove(r_el)
                if tracked:
                    del_runs, ins_runs, _ = _build_styled_runs(m_runs, old_txt, new_txt, f_rpr)
                    nodes: list[ET.Element] = []
                    if del_runs:
                        d_el = ET.Element(_w("del"))
                        d_el.set(_w("id"), str(_alloc_id()))
                        d_el.set(_w("author"), author)
                        d_el.set(_w("date"), iso_now)
                        for dr in del_runs:
                            d_el.append(dr)
                        nodes.append(d_el)
                    if ins_runs:
                        i_el = ET.Element(_w("ins"))
                        i_el.set(_w("id"), str(_alloc_id()))
                        i_el.set(_w("author"), author)
                        i_el.set(_w("date"), iso_now)
                        for ir in ins_runs:
                            i_el.append(ir)
                        nodes.append(i_el)
                    for off_i, n in enumerate(nodes):
                        fb_p.insert(ins_idx + off_i, n)
                else:
                    _, ins_runs, _ = _build_styled_runs(m_runs, old_txt, new_txt, f_rpr)
                    for off_i, ir in enumerate(ins_runs):
                        fb_p.insert(ins_idx + off_i, ir)
                return
            # Second-pass fallback inside existing <w:ins> of <mc:Fallback>
            seen_fb_ins = 0
            for fb_ins in fb_p.findall(_w("ins")):
                ins_start_ch, ins_end_ch, seen_fb_ins = _find_contiguous_span(fb_ins, old_txt, local_occ, seen_fb_ins)
                if ins_start_ch != -1:
                    m_runs, f_rpr = _split_runs_at_span(fb_ins, ins_start_ch, ins_end_ch)
                    if not m_runs:
                        return
                    ip = list(fb_ins).index(m_runs[0])
                    for r_el in m_runs:
                        fb_ins.remove(r_el)
                    if tracked:
                        p_pos = list(fb_p).index(fb_ins)
                        orig_a = fb_ins.get(_w("author")) or author
                        orig_d = fb_ins.get(_w("date")) or iso_now
                        if orig_a == author:
                            if new_txt:
                                fb_ins.insert(ip, _make_text_run(new_txt, f_rpr, deleted=False))
                                fb_ins.set(_w("date"), iso_now)
                            if len(list(fb_ins)) == 0:
                                fb_p.remove(fb_ins)
                        else:
                            trailing = list(fb_ins)[ip:]
                            for tc in trailing:
                                fb_ins.remove(tc)
                            if old_txt:
                                d_el = ET.Element(_w("del"))
                                d_el.set(_w("id"), str(_alloc_id()))
                                d_el.set(_w("author"), author)
                                d_el.set(_w("date"), iso_now)
                                d_el.append(_make_text_run(old_txt, f_rpr, deleted=True))
                                fb_ins.insert(ip, d_el)
                            sibs: list[ET.Element] = []
                            if new_txt:
                                ni_el = ET.Element(_w("ins"))
                                ni_el.set(_w("id"), str(_alloc_id()))
                                ni_el.set(_w("author"), author)
                                ni_el.set(_w("date"), iso_now)
                                ni_el.append(_make_text_run(new_txt, f_rpr, deleted=False))
                                sibs.append(ni_el)
                            if trailing:
                                ti_el = ET.Element(_w("ins"))
                                ti_el.set(_w("id"), str(_alloc_id()))
                                ti_el.set(_w("author"), orig_a)
                                ti_el.set(_w("date"), orig_d)
                                for tc in trailing:
                                    ti_el.append(tc)
                                sibs.append(ti_el)
                            at_idx = p_pos + 1
                            if len(list(fb_ins)) == 0:
                                fb_p.remove(fb_ins)
                                at_idx = p_pos
                            for off_i, n in enumerate(sibs):
                                fb_p.insert(at_idx + off_i, n)
                    else:
                        if new_txt:
                            fb_ins.insert(ip, _make_text_run(new_txt, f_rpr, deleted=False))
                        if len(list(fb_ins)) == 0:
                            fb_p.remove(fb_ins)
                    return

    def _apply_container_span(
        container: ET.Element,
        start: int,
        end: int,
        old_txt: str,
        new_txt: str,
        *,
        tracked: bool,
        author: str,
        remove_intervening_br: bool = False,
    ) -> bool:
        nonlocal applied_plain, applied_tracked
        matched_runs, first_rpr = _split_runs_at_span(container, start, end)
        if not matched_runs:
            return False
        _strip_proof_errors(container)
        insert_pos = list(container).index(matched_runs[0])
        if remove_intervening_br and len(matched_runs) >= 2:
            last_pos = list(container).index(matched_runs[-1])
            nodes_to_remove = [
                el for el in list(container)[insert_pos : last_pos + 1]
                if el in matched_runs or (el.tag == _w("r") and el.find(_w("br")) is not None and el.find(_w("t")) is None)
            ]
        else:
            nodes_to_remove = matched_runs
        for r_el in nodes_to_remove:
            container.remove(r_el)
        del_runs, ins_runs, cross_fmt_ambiguous = _build_styled_runs(matched_runs, old_txt, new_txt, first_rpr)
        if cross_fmt_ambiguous:
            warnings.append(f"替换项“{old_txt[:24]}”跨多种字符格式边界且变更段含格式切换，新文本变更部分已沿用起始格式，建议核对视觉效果")
        if tracked:
            nodes_to_insert: list[ET.Element] = []
            if del_runs:
                del_el = ET.Element(_w("del"))
                del_el.set(_w("id"), str(_alloc_id()))
                del_el.set(_w("author"), author)
                del_el.set(_w("date"), iso_now)
                for dr in del_runs:
                    del_el.append(dr)
                nodes_to_insert.append(del_el)
            if ins_runs:
                ins_el = ET.Element(_w("ins"))
                ins_el.set(_w("id"), str(_alloc_id()))
                ins_el.set(_w("author"), author)
                ins_el.set(_w("date"), iso_now)
                for ir in ins_runs:
                    ins_el.append(ir)
                nodes_to_insert.append(ins_el)
            for offset_i, node in enumerate(nodes_to_insert):
                container.insert(insert_pos + offset_i, node)
            applied_tracked += 1
            applied_details.append({"kind": "track_change", "old": old_txt, "new": new_txt})
        else:
            for offset_i, ir in enumerate(ins_runs):
                container.insert(insert_pos + offset_i, ir)
            applied_plain += 1
            applied_details.append({"kind": "replacement", "old": old_txt, "new": new_txt})
        return True

    def _apply_ins_span(
        ins_p: ET.Element,
        ins_el: ET.Element,
        ins_start: int,
        ins_end: int,
        old_txt: str,
        new_txt: str,
        *,
        tracked: bool,
        author: str,
    ) -> bool:
        nonlocal applied_plain, applied_tracked
        matched_ins_runs, first_rpr = _split_runs_at_span(ins_el, ins_start, ins_end)
        if not matched_ins_runs:
            return False
        ins_pos = list(ins_el).index(matched_ins_runs[0])
        for r_el in matched_ins_runs:
            ins_el.remove(r_el)
        if tracked:
            parent_pos = list(ins_p).index(ins_el)
            orig_author = ins_el.get(_w("author")) or author
            orig_date = ins_el.get(_w("date")) or iso_now
            if orig_author == author:
                # Same author revising their own unaccepted insertion: never emit a sibling <w:del> that would corrupt Reject-All baseline
                if new_txt:
                    ins_el.insert(ins_pos, _make_text_run(new_txt, first_rpr, deleted=False))
                    ins_el.set(_w("date"), iso_now)
                if len(list(ins_el)) == 0:
                    ins_p.remove(ins_el)
            else:
                # Different author deleting inserted text: nest <w:del> inside original <w:ins> per OOXML so Reject-All restores true baseline
                trailing_children = list(ins_el)[ins_pos:]
                for tc in trailing_children:
                    ins_el.remove(tc)
                if old_txt:
                    del_el = ET.Element(_w("del"))
                    del_el.set(_w("id"), str(_alloc_id()))
                    del_el.set(_w("author"), author)
                    del_el.set(_w("date"), iso_now)
                    del_el.append(_make_text_run(old_txt, first_rpr, deleted=True))
                    ins_el.insert(ins_pos, del_el)
                new_siblings: list[ET.Element] = []
                if new_txt:
                    new_ins = ET.Element(_w("ins"))
                    new_ins.set(_w("id"), str(_alloc_id()))
                    new_ins.set(_w("author"), author)
                    new_ins.set(_w("date"), iso_now)
                    new_ins.append(_make_text_run(new_txt, first_rpr, deleted=False))
                    new_siblings.append(new_ins)
                if trailing_children:
                    tail_ins = ET.Element(_w("ins"))
                    tail_ins.set(_w("id"), str(_alloc_id()))
                    tail_ins.set(_w("author"), orig_author)
                    tail_ins.set(_w("date"), orig_date)
                    for tc in trailing_children:
                        tail_ins.append(tc)
                    new_siblings.append(tail_ins)
                insert_at = parent_pos + 1
                if len(list(ins_el)) == 0:
                    ins_p.remove(ins_el)
                    insert_at = parent_pos
                for offset_i, node in enumerate(new_siblings):
                    ins_p.insert(insert_at + offset_i, node)
            applied_tracked += 1
            applied_details.append({"kind": "track_change", "old": old_txt, "new": new_txt})
        else:
            if new_txt:
                ins_el.insert(ins_pos, _make_text_run(new_txt, first_rpr, deleted=False))
            if len(list(ins_el)) == 0:
                ins_p.remove(ins_el)
            applied_plain += 1
            applied_details.append({"kind": "replacement", "old": old_txt, "new": new_txt})
        return True

    # 1. Apply replacements (silent high-fidelity OR native Word Track Changes, including textboxes/headers/inline sdt/hyperlink/existing <w:ins>)
    max_p_idx = len(paragraphs) - 1 if paragraphs else 0
    for item in replacements:
        if not isinstance(item, dict):
            raise ValueError("每条 replacement 必须为 JSON 对象")
        unknown_rep = sorted(set(item.keys()) - ALLOWED_REPLACEMENT_KEYS)
        if unknown_rep:
            raise ValueError(
                f"replacement 含未识别字段: {', '.join(unknown_rep)}（仅支持 old / new / track_changes / author / p_index / occurrence / replace_all）"
            )
        if not isinstance(item.get("old"), str) or not item["old"]:
            raise ValueError("每条 replacement 必须包含非空字符串字段 old")
        if "new" in item and not isinstance(item["new"], str):
            raise ValueError("每条 replacement 的字段 new 必须为字符串（如需删除请传空字符串 \"\" 或省略）")
        if "track_changes" in item and not isinstance(item["track_changes"], bool):
            raise ValueError("每条 replacement 的字段 track_changes 必须为布尔值（true/false）")
        if "replace_all" in item and not isinstance(item["replace_all"], bool):
            raise ValueError("每条 replacement 的字段 replace_all 必须为布尔值（true/false）")
        if "author" in item and item["author"] is not None and not isinstance(item["author"], str):
            raise ValueError("每条 replacement 的字段 author 必须为字符串")
        old_txt = item["old"]
        new_txt = item.get("new", "")
        tracked = item.get("track_changes", False)
        replace_all = item.get("replace_all", False)
        author = _sanitize_xml_text(str(item.get("author") or default_author)) or default_author
        p_index = _validate_optional_int(item.get("p_index"), "p_index", min_value=0, max_value=max_p_idx) if paragraphs else None
        occurrence = _validate_optional_int(item.get("occurrence"), "occurrence", min_value=1)
        if replace_all and occurrence is not None:
            raise ValueError("replacement 不可同时指定 replace_all=true 与 occurrence")

        candidates = [paragraphs[p_index]] if p_index is not None else paragraphs
        existing_ins_ids = {id(ins_el) for _, _, _, p in candidates for ins_el in p.iter(_w("ins"))}

        def _collect_unified_matches(needle: str) -> list[tuple[str, str, ET.Element, Any, int, int]]:
            """Collect all occurrences in true visible document order across direct/sdt/link/ins/GongwenTitle-<w:br/> layers,
            preserving sentinel entries for cross-container matches so occurrence indices never silently shift."""
            hits: list[tuple[str, str, ET.Element, Any, int, int]] = []

            for _, part_name, _, p in candidates:
                para_entries: list[tuple[int, int, tuple[str, str, ET.Element, Any, int, int]]] = []
                direct_spans: list[tuple[int, int]] = []
                vis_chunks: list[tuple[int, str]] = []
                vis_cur_start = 0
                vis_cur_parts: list[str] = []
                vis_offset = 0

                def _flush_vis() -> None:
                    nonlocal vis_cur_parts
                    if vis_cur_parts:
                        vis_chunks.append((vis_cur_start, "".join(vis_cur_parts)))
                        vis_cur_parts = []

                def _add_vis(txt: str) -> int:
                    nonlocal vis_offset, vis_cur_start
                    if not txt:
                        return vis_offset
                    if not vis_cur_parts:
                        vis_cur_start = vis_offset
                    start_here = vis_offset
                    vis_cur_parts.append(txt)
                    vis_offset += len(txt)
                    return start_here

                def _scan_container(
                    kind_c: str,
                    part_c: str,
                    p_c: ET.Element,
                    container: ET.Element,
                    parent_c: ET.Element | None = None,
                ) -> None:
                    dir_offset = 0
                    cur_start = 0
                    cur_vis_start = 0
                    cur_parts: list[str] = []

                    def _flush_sub() -> None:
                        nonlocal cur_parts
                        if not cur_parts:
                            return
                        chunk_txt = "".join(cur_parts)
                        pos = 0
                        while True:
                            h = chunk_txt.find(needle, pos)
                            if h == -1:
                                break
                            s_i, e_i = cur_start + h, cur_start + h + len(needle)
                            vs, ve = cur_vis_start + h, cur_vis_start + h + len(needle)
                            if kind_c == "direct":
                                direct_spans.append((s_i, e_i))
                                para_entries.append((vs, ve, ("direct", part_c, p_c, container, s_i, e_i)))
                            elif kind_c == "nested_ins":
                                para_entries.append((vs, ve, ("nested_ins", part_c, p_c, (parent_c, container), s_i, e_i)))
                            elif kind_c != "vis_only":
                                para_entries.append((vs, ve, (kind_c, part_c, p_c, container, s_i, e_i)))
                            pos = h + len(needle)
                        cur_parts = []

                    editable_wrapper = kind_c in {"direct", "sdt", "link"}
                    for sub in list(container):
                        local = _local_tag(sub.tag)
                        if sub.tag == _w("r"):
                            payload = [rc for rc in list(sub) if rc.tag != _w("rPr")]
                            if not payload:
                                continue
                            for rc in payload:
                                if rc.tag == _w("t"):
                                    txt = rc.text or ""
                                    if txt:
                                        v_pos = _add_vis(txt)
                                        if not cur_parts:
                                            cur_start = dir_offset
                                            cur_vis_start = v_pos
                                        cur_parts.append(txt)
                                        dir_offset += len(txt)
                                elif _local_tag(rc.tag) in NON_BREAKING_RUN_META_TAGS:
                                    # Layout/proofing hints (e.g. Word's <w:lastRenderedPageBreak/>) do not break prose contiguity
                                    continue
                                elif _local_tag(rc.tag) == "commentReference":
                                    _flush_sub()
                                else:
                                    _flush_sub()
                                    _flush_vis()
                        elif local in NON_BREAKING_PARA_META_TAGS:
                            continue
                        elif sub.tag in {_w("del"), _w("moveFrom")}:
                            # Invisible in final visible text; break local run contiguity without splitting visible flow
                            _flush_sub()
                        elif sub.tag == _w("sdt"):
                            _flush_sub()
                            nested_sc = sub.find(_w("sdtContent"))
                            if nested_sc is not None:
                                _scan_container("sdt" if editable_wrapper else "vis_only", part_c, p_c, nested_sc, parent_c=container)
                        elif sub.tag in {_w("hyperlink"), _w("fldSimple")}:
                            _flush_sub()
                            _scan_container("link" if editable_wrapper else "vis_only", part_c, p_c, sub, parent_c=container)
                        elif sub.tag == _w("ins"):
                            _flush_sub()
                            if kind_c == "direct" and id(sub) in existing_ins_ids:
                                _scan_container("ins", part_c, p_c, sub, parent_c=container)
                            elif kind_c in {"sdt", "link"} and id(sub) in existing_ins_ids:
                                _scan_container("nested_ins", part_c, p_c, sub, parent_c=container)
                            else:
                                _scan_container("vis_only", part_c, p_c, sub, parent_c=container)
                        elif sub.tag == _w("moveTo"):
                            _flush_sub()
                            _scan_container("vis_only", part_c, p_c, sub, parent_c=container)
                        else:
                            _flush_sub()
                            _flush_vis()
                    _flush_sub()

                _scan_container("direct", part_name, p, p)
                _flush_vis()

                # Soft trapezoid <w:br/>-split GongwenTitle matches: merge in strict visible order
                if _is_gongwen_title_para(p) and any(r.find(_w("br")) is not None for r in p.findall(_w("r"))):
                    full_txt = "".join(r[4] for r in _collect_direct_text_runs(p))
                    pos = 0
                    while True:
                        h = full_txt.find(needle, pos)
                        if h == -1:
                            break
                        s_i, e_i = h, h + len(needle)
                        if not any(not (e_i <= ds or s_i >= de) for ds, de in direct_spans):
                            para_entries.append((s_i, e_i, ("title_br", part_name, p, p, s_i, e_i)))
                        pos = h + len(needle)

                # Detect any visible match spanning container boundaries (e.g., <w:hyperlink> + sibling <w:r>)
                covered_vis = [(vs, ve) for vs, ve, _ in para_entries]
                for chunk_vs, chunk_txt in vis_chunks:
                    pos = 0
                    while True:
                        h = chunk_txt.find(needle, pos)
                        if h == -1:
                            break
                        vs, ve = chunk_vs + h, chunk_vs + h + len(needle)
                        if not any(not (ve <= cvs or vs >= cve) for cvs, cve in covered_vis):
                            para_entries.append((vs, ve, ("cross_container", part_name, p, p, vs, ve)))
                            covered_vis.append((vs, ve))
                        pos = h + len(needle)

                para_entries.sort(key=lambda item: (item[0], item[1]))
                hits.extend(item[2] for item in para_entries)
            return hits

        def _tag_last_detail(p_m: ET.Element) -> None:
            meta = p_meta.get(id(p_m))
            if meta is not None and applied_details:
                applied_details[-1]["p_index"] = meta[0]
                applied_details[-1]["location"] = meta[1]

        def _apply_match_entry(entry: tuple[str, str, ET.Element, Any, int, int]) -> bool:
            kind_m, part_m, p_m, cont_m, s_m, e_m = entry
            if kind_m == "direct":
                loc_occ = _local_occurrence_at(p_m, old_txt, s_m)
                if not _apply_container_span(p_m, s_m, e_m, old_txt, new_txt, tracked=tracked, author=author):
                    return False
                _tag_last_detail(p_m)
                _sync_mc_fallback(p_m, old_txt, new_txt, tracked=tracked, author=author, local_occ=loc_occ)
                mutated_parts.add(part_m)
                return True
            if kind_m in ("sdt", "link"):
                if not _apply_container_span(cont_m, s_m, e_m, old_txt, new_txt, tracked=tracked, author=author):
                    return False
                _tag_last_detail(p_m)
                mutated_parts.add(part_m)
                return True
            if kind_m == "ins":
                loc_occ = _local_occurrence_at(cont_m, old_txt, s_m)
                for prev_ins in p_m.findall(_w("ins")):
                    if prev_ins is cont_m:
                        break
                    loc_occ += _count_contiguous_occurrences(prev_ins, old_txt)
                if not _apply_ins_span(p_m, cont_m, s_m, e_m, old_txt, new_txt, tracked=tracked, author=author):
                    return False
                _tag_last_detail(p_m)
                _sync_mc_fallback(p_m, old_txt, new_txt, tracked=tracked, author=author, local_occ=loc_occ)
                mutated_parts.add(part_m)
                return True
            if kind_m == "nested_ins":
                parent_m, ins_m = cont_m
                if not _apply_ins_span(parent_m, ins_m, s_m, e_m, old_txt, new_txt, tracked=tracked, author=author):
                    return False
                _tag_last_detail(p_m)
                mutated_parts.add(part_m)
                return True
            if kind_m == "title_br":
                if not _apply_container_span(
                    p_m, s_m, e_m, old_txt, new_txt, tracked=tracked, author=author, remove_intervening_br=True
                ):
                    return False
                _tag_last_detail(p_m)
                mutated_parts.add(part_m)
                return True
            return False

        all_matches = _collect_unified_matches(old_txt)
        total_matches = len(all_matches)

        if replace_all:
            hit_any = False
            cross_skipped = 0
            # Apply in strict reverse document/offset order so replacements (even when new_txt contains old_txt) never shift earlier offsets
            for entry in reversed(all_matches):
                if entry[0] == "cross_container":
                    cross_skipped += 1
                    continue
                if _apply_match_entry(entry):
                    hit_any = True
            if cross_skipped > 0:
                missed.append(
                    {
                        "kind": "replacement",
                        "old": old_txt[:60],
                        "reason": f"有 {cross_skipped} 处目标文本跨超链接/内容控件/修订边界，未执行跨容器替换；请拆分替换或分别定位",
                    }
                )
            elif not hit_any:
                reason = (
                    "目标文本跨软换行(<w:br/>)，未执行跨换行替换；请分段替换或拆为单行片段"
                    if _matches_across_br_in_body(old_txt, p_index)
                    else "未在目标段落正文、文本框、超链接或页眉页脚中找到精确匹配"
                )
                missed.append({"kind": "replacement", "old": old_txt[:60], "reason": reason})
            continue

        if occurrence is None and total_matches > 1:
            warnings.append(
                f"目标文本“{old_txt[:30]}”在目标范围中共出现 {total_matches} 处，默认仅替换第 1 处；如需全部替换请设 replace_all: true 或指定 p_index / occurrence"
            )

        want_idx = (occurrence - 1) if occurrence is not None else 0
        if 0 <= want_idx < total_matches:
            target_entry = all_matches[want_idx]
            if target_entry[0] == "cross_container":
                missed.append(
                    {
                        "kind": "replacement",
                        "old": old_txt[:60],
                        "reason": "目标文本跨超链接/内容控件/修订边界，未执行跨容器替换；请拆分替换或分别定位",
                    }
                )
            elif not _apply_match_entry(target_entry):
                missed.append({"kind": "replacement", "old": old_txt[:60], "reason": "run 拆分失败"})
            continue

        reason = (
            "目标文本跨软换行(<w:br/>)，未执行跨换行替换；请分段替换或拆为单行片段"
            if _matches_across_br_in_body(old_txt, p_index)
            else "未在目标段落正文、文本框、超链接或页眉页脚中找到精确匹配"
        )
        missed.append({"kind": "replacement", "old": old_txt[:60], "reason": reason})

    def _next_rev_id() -> str:
        return str(_alloc_id())

    # 2. Inject Word Native Comments anchored to exact visible substrings (including <w:ins>) or paragraphs in document.xml
    for item in comments:
        if not isinstance(item, dict):
            raise ValueError("每条 comment 必须为 JSON 对象")
        unknown_com = sorted(set(item.keys()) - ALLOWED_COMMENT_KEYS)
        if unknown_com:
            raise ValueError(
                f"comment 含未识别字段: {', '.join(unknown_com)}（仅支持 anchor / text / author / p_index / occurrence）"
            )
        if not isinstance(item.get("text"), str) or not item["text"].strip():
            raise ValueError("每条 comment 必须包含非空字符串字段 text")
        if "anchor" in item and item["anchor"] is not None and not isinstance(item["anchor"], str):
            raise ValueError("每条 comment 的字段 anchor 必须为字符串")
        if "author" in item and item["author"] is not None and not isinstance(item["author"], str):
            raise ValueError("每条 comment 的字段 author 必须为字符串")
        anchor = item.get("anchor")
        comment_text = _sanitize_xml_text(item["text"].strip())
        author = _sanitize_xml_text(str(item.get("author") or default_author)) or default_author
        p_index = _validate_optional_int(item.get("p_index"), "p_index", min_value=0, max_value=max_p_idx) if paragraphs else None
        occurrence = _validate_optional_int(item.get("occurrence"), "occurrence", min_value=1)
        if not (isinstance(anchor, str) and anchor) and p_index is None:
            raise ValueError("每条 comment 必须提供非空 anchor 或有效 p_index")

        target_p: ET.Element | None = None
        matched_nodes: list[ET.Element] = []
        miss_reason = "未定位到可锚定文本"
        if isinstance(anchor, str) and anchor:
            target_p, start, end, err_msg = _find_comment_target(anchor, p_index, occurrence)
            if err_msg:
                miss_reason = err_msg
            if target_p is not None:
                matched_nodes = _split_visible_at_span(target_p, start, end, alloc_rev_id=_next_rev_id)
        elif isinstance(p_index, int) and 0 <= p_index < len(paragraphs):
            _, p_part, p_loc, cand_p = paragraphs[p_index]
            if p_part != "word/document.xml":
                miss_reason = "页眉/页脚段落不支持直接挂载批注"
            elif ".textbox[" in p_loc:
                miss_reason = "文本框内段落不支持直接挂载批注（ECMA-376 限制）"
            else:
                target_p = cand_p
                segs = _collect_visible_segments(target_p)
                matched_nodes = [seg[1] for seg in segs]

        if target_p is None or not matched_nodes:
            missed.append({"kind": "comment", "anchor": str(anchor or f"p_index={p_index}")[:60], "reason": miss_reason})
            continue

        cid = _alloc_id()
        cid_str = str(cid)
        crs = ET.Element(_w("commentRangeStart"))
        crs.set(_w("id"), cid_str)
        cre = ET.Element(_w("commentRangeEnd"))
        cre.set(_w("id"), cid_str)
        ref_run = ET.Element(_w("r"))
        ref_rpr = ET.SubElement(ref_run, _w("rPr"))
        ref_style = ET.SubElement(ref_rpr, _w("rStyle"))
        ref_style.set(_w("val"), "CommentReference")
        ref_el = ET.SubElement(ref_run, _w("commentReference"))
        ref_el.set(_w("id"), cid_str)

        start_idx = list(target_p).index(matched_nodes[0])
        target_p.insert(start_idx, crs)
        end_idx = list(target_p).index(matched_nodes[-1])
        target_p.insert(end_idx + 1, cre)
        target_p.insert(end_idx + 2, ref_run)

        comments_to_write.append((cid, author, iso_now, comment_text))
        applied_comments += 1
        mutated_parts.add("word/document.xml")
        c_detail = {
            "kind": "comment",
            "id": cid,
            "anchor": str(anchor or f"p_index={p_index}"),
            "text": comment_text,
        }
        c_meta = p_meta.get(id(target_p))
        if c_meta is not None:
            c_detail["p_index"] = c_meta[0]
            c_detail["location"] = c_meta[1]
        applied_details.append(c_detail)

    # 2.5 Strip <w:cantSplit/> on table rows whose modified cell expanded to >=260 visible chars
    # so long replaced text flows cleanly across pages instead of breaking pagination.
    if "word/document.xml" in mutated_parts and (applied_plain + applied_tracked) > 0:
        modified_p_indices = {
            d["p_index"]
            for d in applied_details
            if d.get("kind") in {"replacement", "track_change"} and isinstance(d.get("p_index"), int)
        }
        modified_p_ids = {
            id(paragraphs[idx][3])
            for idx in modified_p_indices
            if 0 <= idx < len(paragraphs)
        }
        if modified_p_ids:
            doc_root_m = part_meta["word/document.xml"][0]
            for tr in doc_root_m.iter(_w("tr")):
                tr_pr = tr.find(_w("trPr"))
                if tr_pr is None:
                    continue
                cant_splits = tr_pr.findall(_w("cantSplit"))
                if not cant_splits:
                    continue
                row_has_long_modified_cell = False
                for tc in tr.findall(_w("tc")):
                    tc_ps = list(tc.iter(_w("p")))
                    if not any(id(p) in modified_p_ids for p in tc_ps):
                        continue
                    cell_vis_len = sum(
                        len("".join(seg[5] for seg in _collect_visible_segments(p)).strip())
                        for p in tc_ps
                    )
                    if cell_vis_len >= 260:
                        row_has_long_modified_cell = True
                        break
                if row_has_long_modified_cell:
                    for cs in cant_splits:
                        tr_pr.remove(cs)

    # 3. Serialize ONLY modified XML parts while keeping every untouched part byte-identical
    mutated = set(mutated_parts) | (
        {"word/comments.xml", "[Content_Types].xml", "word/_rels/document.xml.rels"}
        if comments_to_write
        else set()
    )
    untouched_names = sorted(n for n in entries if n not in mutated)

    for m_part in sorted(mutated_parts):
        p_root, p_orig_bytes, p_orig_xmlns = part_meta[m_part]
        _register_namespaces_from_xml(p_orig_bytes)
        serialized = ET.tostring(p_root, encoding="utf-8", xml_declaration=True)
        entries[m_part] = _restore_missing_root_xmlns(serialized, p_orig_xmlns)

    if comments_to_write:
        entries["word/comments.xml"] = _build_or_append_comments_xml(entries.get("word/comments.xml"), comments_to_write)
        if "[Content_Types].xml" in entries:
            entries["[Content_Types].xml"] = _register_comments_content_type(entries["[Content_Types].xml"])
        if "word/_rels/document.xml.rels" in entries:
            entries["word/_rels/document.xml.rels"] = _register_comments_relationship(entries["word/_rels/document.xml.rels"])
        else:
            minimal_rels = (
                f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<Relationships xmlns="{REL_NS}"/>'
            ).encode("utf-8")
            entries["word/_rels/document.xml.rels"] = _register_comments_relationship(minimal_rels)

    # 4. Build ZIP and self-verify CRC & XML well-formedness IN MEMORY before writing to disk
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    buf.seek(0)
    with zipfile.ZipFile(buf, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise OSError(f"输出 DOCX ZIP CRC 校验失败: {bad}")
        for m_part in sorted(mutated_parts | {"word/document.xml"}):
            ET.fromstring(zf.read(m_part))
        if comments_to_write:
            ET.fromstring(zf.read("word/comments.xml"))

    output_existed = output_path.exists()
    output_preserved = False
    if len(missed) == 0 or not output_existed:
        atomic_write_bytes(output_path, buf.getvalue())
    else:
        output_preserved = True
        warnings.append("存在未命中的修订/批注项，已保留原有输出文件不被部分修改稿覆盖；修正定位后重跑即可。")

    return {
        "ok": len(missed) == 0,
        "zip_ok": True,
        "output_preserved": output_preserved,
        "untouched_parts_preserved": True,
        "untouched_parts": untouched_names,
        "input": str(input_path.resolve()),
        "output": str(output_path.resolve()),
        "preserved_parts_count": len(entries),
        "applied_replacements": applied_plain,
        "applied_track_changes": applied_tracked,
        "applied_comments": applied_comments,
        "applied_details": applied_details,
        "missed_items": missed,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inspect", help="只读检查既有 .docx，列出正文和表格中的全部非空段落及索引。")
    parser.add_argument("--input", help="源 .docx 模板或原稿路径。")
    parser.add_argument("--output", help="输出新 .docx 路径（禁止覆盖原稿）。")
    parser.add_argument("--plan", help="修改计划 JSON 路径，或传 '-' 从标准输入读取。")
    parser.add_argument("--overwrite", action="store_true", help="允许覆盖已存在的目标输出文件（仍禁止覆盖 --input）。")
    args = parser.parse_args(argv)
    try:
        if args.inspect:
            res = inspect_docx(Path(args.inspect))
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if not args.input or not args.output or not args.plan:
            raise ValueError("改稿模式必须同时提供 --input、--output 和 --plan（查看段落请用 --inspect <docx>）")
        if args.plan == "-":
            raw = decode_utf8_stdin_bytes(read_limited_bytes(None, max_bytes=MAX_JSON_INPUT_BYTES, label="<plan-stdin>"), label="<plan-stdin>")
        else:
            raw = decode_utf8_stdin_bytes(read_limited_bytes(args.plan, max_bytes=MAX_JSON_INPUT_BYTES, label=args.plan), label=args.plan)
        plan = json.loads(raw)
        res = patch_docx(Path(args.input), Path(args.output), plan, overwrite=args.overwrite)
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt as exc:
        print(format_cli_error(exc), file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001
        print(format_cli_error(exc), file=sys.stderr)
        return 2
    try:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    except BrokenPipeError:
        return 0
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
