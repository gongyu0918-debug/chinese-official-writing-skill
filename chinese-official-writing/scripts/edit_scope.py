#!/usr/bin/env python3
"""Compare or generate a candidate from explicit replacements in the original."""

from __future__ import annotations

import argparse
import hashlib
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
from material_diff import occurrences, read_plain


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def expected_text(original: str, plan: dict) -> str:
    if not isinstance(plan, dict) or set(plan) - {"edits", "source_sha256"}:
        raise ValueError("计划只能包含 edits 和可选 source_sha256")
    if "source_sha256" in plan:
        digest = plan["source_sha256"]
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            raise ValueError("source_sha256 必须是64位十六进制字符串")
        if digest.lower() != text_sha256(original):
            raise ValueError("source_sha256 不匹配：请核对最新版原稿")
    edits = plan.get("edits")
    if not isinstance(edits, list):
        raise ValueError("edits 必须是列表；空列表表示逐字保留")
    spans = []
    for index, edit in enumerate(edits):
        label = f"edits[{index}]"
        if not isinstance(edit, dict) or set(edit) - {"old", "new", "start"}:
            raise ValueError(f"{label}: 只能包含 old、new 和可选 start")
        old, new = edit.get("old"), edit.get("new")
        if not isinstance(old, str) or not old or not isinstance(new, str):
            raise ValueError(f"{label}: old 必须非空，new 必须为字符串")
        try:
            old.encode("utf-8")
            new.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ValueError(f"{label}: old 和 new 必须为可编码的 Unicode 文本，不能含孤立代理项") from exc
        if "start" in edit:
            start = edit["start"]
            if type(start) is not int or start < 0 or not original.startswith(old, start):
                raise ValueError(f"{label}: start 必须指向原稿中 old 的起点")
        else:
            found = occurrences(original, old)
            if len(found) != 1:
                raise ValueError(f"{label}: old 出现 {len(found)} 次；请核对原文，重复目标须指定 start")
            start = found[0]
        spans.append((start, start + len(old), new))
    spans.sort(key=lambda item: item[0])
    cursor, parts = 0, []
    for start, end, new in spans:
        if start < cursor:
            raise ValueError("替换范围重叠；所有 start 均相对于修改前原稿")
        parts.extend((original[cursor:start], new))
        cursor = end
    return "".join([*parts, original[cursor:]])


def check_scope(original: str, candidate: str, plan: dict) -> dict:
    expected = expected_text(original, plan)
    matches = expected == candidate
    difference = None
    if not matches:
        start = next((i for i, (a, b) in enumerate(zip(expected, candidate)) if a != b),
                     min(len(expected), len(candidate)))
        left = max(0, start - 24)
        difference = {
            "offset": start, "context_start": left,
            "expected_context": expected[left:start + 40],
            "candidate_context": candidate[left:start + 40],
        }
    return {
        "scope": "exact-text-replacement-plan", "matches": matches,
        "source_sha256": text_sha256(original), "edit_count": len(plan["edits"]),
        "expected_length": len(expected), "candidate_length": len(candidate),
        "first_difference": difference,
    }


def generate_in_memory(original: str, plan: dict) -> dict:
    """Apply the validated literal plan strictly in memory with zero disk writes."""
    expected = expected_text(original, plan)
    payload = expected.encode("utf-8")
    return {
        "scope": "exact-text-replacement-plan",
        "action": "generated-in-memory",
        "source_sha256": text_sha256(original),
        "output_sha256": hashlib.sha256(payload).hexdigest(),
        "edit_count": len(plan["edits"]),
        "output_length": len(expected),
        "output_text": expected,
    }


def write_candidate(original: str, plan: dict, output: str) -> dict:
    """Apply the validated literal plan to a new file; never overwrite a draft."""
    expected = expected_text(original, plan)
    path = Path(output)
    if path.suffix.lower() not in {".txt", ".md"}:
        raise ValueError("输出仅支持新的 UTF-8 TXT/MD 文件")
    payload = expected.encode("utf-8")
    if path.exists():
        raise FileExistsError(f"输出文件已存在，已拒绝覆盖原稿: {path}")
    with path.open("xb") as stream:
        stream.write(payload)
    return {
        "scope": "exact-text-replacement-plan", "action": "created",
        "output": str(path), "source_sha256": text_sha256(original),
        "output_sha256": hashlib.sha256(payload).hexdigest(),
        "edit_count": len(plan["edits"]), "output_length": len(expected),
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", newline="")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", help="最新版原稿，UTF-8 TXT/MD。")
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--candidate", help="比较改后稿件，UTF-8 TXT/MD。")
    destination.add_argument("--output", help="按计划生成新的 UTF-8 TXT/MD（不覆盖已有文件），或传 '-' 经标准输出返回纯文本。")
    parser.add_argument("--plan", help="依本轮修改要求预先确定的 JSON 替换计划文件路径，或传 '-' 从标准输入读取。")
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="零落盘内存模式：从标准输入读取 UTF-8 JSON（含 original、edits，及可选 source_sha256、candidate）。",
    )
    args = parser.parse_args(argv)
    try:
        if args.stdin:
            if args.original or args.plan or args.output is not None or args.candidate is not None:
                raise ValueError("--stdin 模式不可与文件路径参数混用")
            raw_stdin = decode_utf8_stdin_bytes(read_limited_bytes(None, max_bytes=MAX_JSON_INPUT_BYTES, label="<stdin>"), label="<stdin>")
            raw = json.loads(raw_stdin)
            if not isinstance(raw, dict):
                raise ValueError("--stdin 输入必须为 JSON 对象")
            allowed_keys = {"original", "edits", "source_sha256", "candidate"}
            if set(raw) - allowed_keys:
                raise ValueError(f"--stdin 输入含未支持字段：{sorted(set(raw) - allowed_keys)}")
            original = raw.get("original")
            if not isinstance(original, str):
                raise ValueError("--stdin 必须包含字符串字段 original")
            check_text_length(original, label="<stdin:original>")
            plan = {"edits": raw.get("edits")}
            if "source_sha256" in raw:
                plan["source_sha256"] = raw["source_sha256"]
            if "candidate" in raw:
                candidate = raw["candidate"]
                if not isinstance(candidate, str):
                    raise ValueError("--stdin 的 candidate 必须为字符串")
                check_text_length(candidate, label="<stdin:candidate>")
                report = check_scope(original, candidate, plan)
                print(json.dumps(report, ensure_ascii=False, indent=2))
                return 0 if report["matches"] else 1
            report = generate_in_memory(original, plan)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0

        if not args.original or not args.plan or (args.output is None and args.candidate is None):
            raise ValueError("非 --stdin 模式必须提供 --original、--plan 以及 --output 或 --candidate")
        if args.plan == "-":
            plan = json.loads(decode_utf8_stdin_bytes(read_limited_bytes(None, max_bytes=MAX_JSON_INPUT_BYTES, label="<plan-stdin>"), label="<plan-stdin>"))
        else:
            plan = json.loads(decode_utf8_stdin_bytes(read_limited_bytes(args.plan, max_bytes=MAX_JSON_INPUT_BYTES, label=args.plan), label=args.plan))
        original = check_text_length(read_plain(args.original), label=args.original)
        if args.output == "-":
            sys.stdout.write(expected_text(original, plan))
            return 0
        if args.output is not None:
            report = write_candidate(original, plan, args.output)
        else:
            report = check_scope(original, check_text_length(read_plain(args.candidate), label=args.candidate), plan)
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt as exc:
        print(format_cli_error(exc), file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001
        print(format_cli_error(exc), file=sys.stderr)
        return 2
    try:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except BrokenPipeError:
        return 0
    return 0 if args.output is not None or report["matches"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
