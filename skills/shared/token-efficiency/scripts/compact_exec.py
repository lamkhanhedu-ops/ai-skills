#!/usr/bin/env python3
"""Chạy lệnh terminal và nén đầu ra an toàn (khử ANSI, gom dòng lặp, lọc lỗi, giữ nguyên exit code)."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")
ERROR_RE = re.compile(
    r"(error|exception|failed|failure|traceback|assertionerror|syntaxerror|"
    r"typeerror|valueerror|importerror|panic|fatal|\bFAIL\b)",
    re.IGNORECASE,
)


def clean_and_dedupe(raw_text: str) -> list[str]:
    """Bỏ mã màu ANSI, chuẩn hóa xuống dòng và gom các dòng lặp liên tiếp."""
    text = ANSI_RE.sub("", raw_text).replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = text.splitlines()
    if not raw_lines:
        return []

    compacted: list[str] = []
    prev = raw_lines[0]
    count = 1
    for line in raw_lines[1:]:
        if line == prev:
            count += 1
        else:
            compacted.append(prev if count == 1 else f"{prev}  [lặp {count} lần]")
            prev = line
            count = 1
    compacted.append(prev if count == 1 else f"{prev}  [lặp {count} lần]")
    return compacted


def format_output(lines: list[str], rc: int, max_lines: int, tail_lines: int) -> list[str]:
    total = len(lines)
    if total == 0:
        return [f"EXIT={rc} | 0 dòng đầu ra"]
    if total <= max_lines:
        return [f"EXIT={rc} | {total} dòng"] + lines

    if rc == 0:
        keep = min(tail_lines, max_lines - 2)
        return [
            f"EXIT=0 | {total} dòng (đã nén, hiện {keep} dòng cuối)",
            "...",
            *lines[-keep:],
        ]

    # Khi lệnh thất bại: giữ dòng lỗi + ngữ cảnh và phần tóm tắt cuối, tổng <= max_lines
    tail_budget = min(tail_lines, max(10, max_lines // 3))
    err_budget = max(5, max_lines - tail_budget - 4)
    tail_start = max(0, total - tail_budget)

    error_indices: set[int] = set()
    for idx in range(0, tail_start):
        if ERROR_RE.search(lines[idx]):
            for ctx in range(max(0, idx - 1), min(tail_start, idx + 2)):
                error_indices.add(ctx)
        if len(error_indices) >= err_budget:
            break

    sorted_err = sorted(error_indices)[:err_budget]
    out: list[str] = [f"EXIT={rc} | {total} dòng (đã lọc điểm lỗi + {tail_budget} dòng cuối)"]
    if sorted_err:
        out.append("--- Điểm lỗi chính ---")
        last_i = -2
        for i in sorted_err:
            if last_i >= 0 and i > last_i + 1:
                out.append("...")
            out.append(f"L{i + 1}: {lines[i]}")
            last_i = i
    out.append("--- Phần cuối (summary) ---")
    out.extend(lines[tail_start:])
    return out[: max_lines + 4]


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Chạy lệnh và nén đầu ra để tiết kiệm token, giữ nguyên mã thoát."
    )
    parser.add_argument(
        "--max-lines",
        type=int,
        default=80,
        help="Số dòng tối đa hiển thị (mặc định: 80).",
    )
    parser.add_argument(
        "--tail",
        type=int,
        default=25,
        help="Số dòng cuối giữ lại khi nén (mặc định: 25).",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=180,
        help="Giới hạn thời gian chạy tính bằng giây (mặc định: 180).",
    )
    parser.add_argument(
        "--save-log",
        default="",
        help="Tùy chọn lưu toàn bộ log gốc ra đường dẫn tệp này.",
    )
    parser.add_argument(
        "cmd",
        nargs=argparse.REMAINDER,
        help="Lệnh cần chạy (khuyến nghị đặt sau dấu --).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    cmd = list(args.cmd)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]

    if not cmd:
        print("Lỗi: thiếu lệnh cần chạy. Ví dụ: compact_exec.py -- pytest -q", file=sys.stderr)
        return 2
    if args.max_lines < 10 or args.tail < 1 or args.timeout < 1:
        print("Lỗi: --max-lines >= 10, --tail >= 1 và --timeout >= 1.", file=sys.stderr)
        return 2

    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=args.timeout,
        )
        rc = proc.returncode
        raw = proc.stdout or ""
    except FileNotFoundError:
        print(f"Lỗi: không tìm thấy lệnh: {cmd[0]}", file=sys.stderr)
        return 127
    except subprocess.TimeoutExpired as exc:
        partial = exc.output if isinstance(exc.output, str) else (exc.output or b"").decode("utf-8", errors="replace")
        lines = clean_and_dedupe(partial)
        print(f"EXIT=124 | TIMEOUT sau {args.timeout}s ({len(lines)} dòng đã thu)")
        for line in lines[-min(args.tail, len(lines)) :]:
            print(line)
        return 124

    if args.save_log:
        log_path = Path(args.save_log)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(raw, encoding="utf-8")

    lines = clean_and_dedupe(raw)
    rendered = format_output(lines, rc=rc, max_lines=args.max_lines, tail_lines=args.tail)
    print("\n".join(rendered))
    if args.save_log:
        print(f"[Log đầy đủ đã lưu tại: {args.save_log}]")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
