#!/usr/bin/env python3
"""Zero-dependency shared CLI error catalog, input size guards, and atomic write helpers."""

from __future__ import annotations

import errno
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile


MAX_TEXT_INPUT_BYTES = 10 * 1024 * 1024
MAX_TEXT_INPUT_CHARS = 500_000
MAX_JSON_INPUT_BYTES = 10 * 1024 * 1024
DEFAULT_REPLACE_RETRIES = 3
DEFAULT_REPLACE_DELAY_SEC = 0.15

# Unified user-facing error dictionary: error_code -> (plain Chinese summary, recovery hint)
ERROR_CATALOG: dict[str, tuple[str, str]] = {
    "E_INPUT_MISSING": ("输入文件不存在", "请检查文件路径是否正确，或改用标准输入传入正文"),
    "E_INPUT_IS_DIR": ("输入路径是目录而非文件", "请指定具体的 .txt/.md/.docx/.xlsx 文件路径"),
    "E_INPUT_INVALID": ("输入参数或内容不符合要求", "请按提示补齐必要参数或修正格式后重试"),
    "E_ENCODING": ("文本编码无法解码", "请将文件另存为 UTF-8 编码或通过 UTF-8 标准输入重试"),
    "E_JSON_INVALID": ("JSON 格式有误，无法解析", "请核对括号、引号与逗号是否完整，确保为合法 UTF-8 JSON"),
    "E_SIZE_LIMIT": ("输入文件或正文体积超过安全上限", "请拆分超长内容或移除冗余嵌入对象后重试"),
    "E_DOCX_CORRUPT": ("Word/表格文件损坏或不是标准开放文档格式", "请用 Word/WPS 重新另存为 .docx/.xlsx，或改传纯文本降级处理"),
    "E_WRONG_FORMAT": ("输入文件格式与要求不符", "请按提示另存为标准 .docx/.xlsx 后重试，或直接粘贴正文"),
    "E_FILE_LOCKED": ("目标文件正被其他程序占用", "请先在 Word/WPS 中关闭该文件，或换一个输出文件名后重试"),
    "E_PERMISSION": ("没有读取或写入目标路径的权限", "请检查目录权限，或换到当前工作目录输出"),
    "E_OUTPUT_EXISTS": ("输出文件已存在，已拒绝覆盖原件", "请更换新文件名，或确认可覆盖后显式加 --overwrite"),
    "E_INTERRUPTED": ("操作已由用户中断", "如需继续，请重新执行命令"),
    "E_IO": ("文件读写发生异常", "请确认磁盘空间与路径有效后重试"),
    "E_INTERNAL": ("脚本执行遇到未预期异常", "请检查输入内容格式，必要时改以纯文本方式交付"),
}

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def read_limited_bytes(
    source: Path | str | None,
    *,
    max_bytes: int = MAX_TEXT_INPUT_BYTES,
    label: str = "<stdin>",
) -> bytes:
    """Read raw bytes from a file path or stdin with an explicit upper-bound size guard."""
    limit_mb = max(1, max_bytes // (1024 * 1024))
    if source is None or str(source) == "-":
        if hasattr(sys.stdin, "buffer"):
            data = sys.stdin.buffer.read(max_bytes + 1)
        else:
            raw_text = sys.stdin.read(max_bytes + 1)
            data = raw_text.encode("utf-8", errors="surrogatepass")
        if len(data) > max_bytes:
            raise ValueError(f"输入体积超过安全上限（{limit_mb} MB）: {label}")
        return data

    path = Path(source)
    if not path.exists():
        raise FileNotFoundError(f"文件不存在: {path}")
    if path.is_dir():
        raise IsADirectoryError(f"输入路径是目录而非文件: {path}")
    try:
        size = path.stat().st_size
    except OSError:
        size = -1
    if size > max_bytes:
        raise ValueError(f"输入体积超过安全上限（{limit_mb} MB）: {path}")
    with path.open("rb") as fh:
        data = fh.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"输入体积超过安全上限（{limit_mb} MB）: {path}")
    return data


def decode_utf8_stdin_bytes(raw: bytes, *, label: str = "<stdin>") -> str:
    """Decode UTF-8 stdin bytes cleanly and reject invalid sequences or lone surrogates."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"标准输入包含非法 UTF-8 字节序列，请转换编码后重试: {label}") from exc
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in text):
        raise ValueError(f"标准输入包含非法 UTF-8 字节序列，请转换编码后重试: {label}")
    return text


def check_text_length(
    text: str,
    *,
    max_chars: int = MAX_TEXT_INPUT_CHARS,
    label: str = "<input>",
) -> str:
    """Guard scripts against runaway text payloads."""
    if len(text) > max_chars:
        raise ValueError(f"输入字数超过安全上限（{max_chars} 字符）: {label}")
    return text


def replace_with_retry(
    src: Path,
    dst: Path,
    *,
    retries: int = DEFAULT_REPLACE_RETRIES,
    retry_delay: float = DEFAULT_REPLACE_DELAY_SEC,
) -> None:
    """Atomically replace dst with src, retrying briefly on transient Windows/WPS file locks."""
    attempts = max(1, retries)
    last_exc: OSError | None = None
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_exc = exc
        except OSError as exc:
            if exc.errno in {errno.EACCES, errno.EBUSY, errno.ETXTBSY}:
                last_exc = exc
            else:
                raise
        if attempt + 1 < attempts:
            time.sleep(retry_delay)
    raise PermissionError(f"目标文件正被占用或无写入权限: {dst}") from last_exc


def atomic_write_bytes(
    target: Path,
    data: bytes,
    *,
    retries: int = DEFAULT_REPLACE_RETRIES,
    retry_delay: float = DEFAULT_REPLACE_DELAY_SEC,
) -> None:
    """Write bytes atomically via a sibling temp file so failures never leave partial outputs."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.stem}_", suffix=".tmp", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
        replace_with_retry(tmp_path, target, retries=retries, retry_delay=retry_delay)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def classify_error(exc: BaseException) -> str:
    """Map an exception into a stable user-facing error code from ERROR_CATALOG."""
    msg = str(exc)
    if isinstance(exc, KeyboardInterrupt):
        return "E_INTERRUPTED"
    if isinstance(exc, FileNotFoundError) or "不存在" in msg:
        return "E_INPUT_MISSING"
    if isinstance(exc, IsADirectoryError) or "是目录" in msg:
        return "E_INPUT_IS_DIR"
    if isinstance(exc, FileExistsError) or "已存在" in msg:
        return "E_OUTPUT_EXISTS"
    if isinstance(exc, PermissionError):
        return "E_FILE_LOCKED" if ("占用" in msg or getattr(exc, "errno", None) in {errno.EBUSY, errno.EACCES}) else "E_PERMISSION"
    if isinstance(exc, json.JSONDecodeError):
        return "E_JSON_INVALID"
    if isinstance(exc, UnicodeError) or "编码" in msg or "UTF-8" in msg:
        return "E_ENCODING"
    if "并非标准 ." in msg or "后缀误改为 ." in msg or "而非 Word 文档" in msg or "而非 Excel 表格" in msg or "文件为空（0 字节）" in msg:
        return "E_WRONG_FORMAT"
    if isinstance(exc, (zipfile.BadZipFile, ET.ParseError)) or "DOCX" in msg or "ZIP" in msg or "损坏" in msg:
        return "E_DOCX_CORRUPT"
    if "超过上限" in msg or "超过安全上限" in msg or "过大" in msg or "压缩比" in msg:
        return "E_SIZE_LIMIT"
    if isinstance(exc, ValueError):
        return "E_INPUT_INVALID"
    if isinstance(exc, OSError):
        if exc.errno in {errno.EBUSY, errno.ETXTBSY}:
            return "E_FILE_LOCKED"
        if exc.errno in {errno.EACCES, errno.EPERM}:
            return "E_PERMISSION"
        return "E_IO"
    if type(exc).__name__ == "InputReadError":
        return "E_INPUT_INVALID"
    return "E_INTERNAL"


_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_RTF_MAGIC = b"{\\rtf"
_PDF_MAGIC = b"%PDF-"


def diagnose_ooxml_file(path: Path | str, *, expected: str = "docx") -> str | None:
    """Zero-dependency magic-byte triage for misnamed or legacy office files (.doc/.wps/.rtf/.pdf/.xlsx/.pptx)."""
    try:
        p = Path(path)
        if not p.is_file():
            return None
        size = p.stat().st_size
        if size == 0:
            return f"文件为空（0 字节），无法解析为 .{expected}，请确认原件是否正常保存或直接粘贴正文"
        with p.open("rb") as fh:
            head = fh.read(16)
    except OSError:
        return None
    if head.startswith(_OLE2_MAGIC):
        return (
            f"该文件是旧版 .doc/.wps/.xls 二进制格式，并非标准 .{expected}；"
            f"请在 Word/WPS 中另存为 .{expected} 后重试，或直接复制粘贴正文给我继续处理"
        )
    if head.startswith(_RTF_MAGIC):
        return f"该文件实际为 RTF 富文本格式，并非标准 .{expected}；请在 Word/WPS 中另存为 .{expected} 或直接粘贴正文"
    if head.startswith(_PDF_MAGIC):
        return f"该文件实际为 PDF 文档（后缀误改为 .{expected}），请先提取纯文本或转换为 .{expected} 后重试"
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(p, "r") as zf:
                names = set(zf.namelist())
            if expected == "docx":
                if any(n.startswith("xl/") for n in names) and "word/document.xml" not in names:
                    return "该文件实际是 Excel 表格（.xlsx）而非 Word 文档（.docx），请核对文件后再传"
                if any(n.startswith("ppt/") for n in names) and "word/document.xml" not in names:
                    return "该文件实际是 PPT 演示文稿（.pptx）而非 Word 文档（.docx），请核对文件后再传"
            elif expected == "xlsx":
                if "word/document.xml" in names and not any(n.startswith("xl/") for n in names):
                    return "该文件实际是 Word 文档（.docx）而非 Excel 表格（.xlsx），请核对文件后再传"
        except (zipfile.BadZipFile, OSError):
            return None
    return None


def format_cli_error(exc: BaseException) -> str:
    """Format any CLI exception into a concise Chinese error message with error code and hint."""
    code = classify_error(exc)
    summary, hint = ERROR_CATALOG.get(code, ERROR_CATALOG["E_INTERNAL"])
    raw = str(exc).strip()
    if isinstance(exc, json.JSONDecodeError):
        detail = f"{summary}（第 {exc.lineno} 行第 {exc.colno} 列）"
    elif raw and _CJK_RE.search(raw):
        detail = raw
    elif isinstance(exc, FileNotFoundError) and getattr(exc, "filename", None):
        detail = f"文件不存在: {exc.filename}"
    elif isinstance(exc, IsADirectoryError) and getattr(exc, "filename", None):
        detail = f"输入路径是目录而非文件: {exc.filename}"
    elif isinstance(exc, FileExistsError) and getattr(exc, "filename", None):
        detail = f"输出文件已存在: {exc.filename}"
    elif isinstance(exc, PermissionError) and getattr(exc, "filename", None):
        detail = f"{summary}: {exc.filename}"
    elif isinstance(exc, KeyboardInterrupt):
        detail = summary
    else:
        detail = summary
    if code == "E_WRONG_FORMAT" and detail != summary:
        return f"ERROR: {detail} [{code}]"
    return f"ERROR: {detail} [{code}]（建议：{hint}）"
