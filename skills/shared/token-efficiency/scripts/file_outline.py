#!/usr/bin/env python3
"""Trích mục lục ký hiệu (class, hàm, interface, heading) kèm số dòng của tệp lớn để đọc đúng đoạn."""

from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

JS_TS_PATTERNS = [
    ("class", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)")),
    ("interface", re.compile(r"^\s*(?:export\s+)?interface\s+([A-Za-z_$][\w$]*)")),
    ("type", re.compile(r"^\s*(?:export\s+)?type\s+([A-Za-z_$][\w$]*)\s*=")),
    ("enum", re.compile(r"^\s*(?:export\s+)?enum\s+([A-Za-z_$][\w$]*)")),
    ("func", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)")),
    (
        "const-fn",
        re.compile(
            r"^\s*(?:export\s+)?(?:const|let)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>"
        ),
    ),
]

GO_PATTERNS = [
    ("type", re.compile(r"^\s*type\s+([A-Za-z_]\w*)\s+(?:struct|interface)\b")),
    ("func", re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)\s*\(")),
]

RUST_PATTERNS = [
    ("struct", re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?struct\s+([A-Za-z_]\w*)")),
    ("enum", re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?enum\s+([A-Za-z_]\w*)")),
    ("trait", re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?trait\s+([A-Za-z_]\w*)")),
    ("impl", re.compile(r"^\s*impl(?:<[^>]*>)?\s+([A-Za-z0-9_:<>,\s]+?)\s*\{")),
    ("fn", re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_]\w*)")),
]

SHELL_PATTERNS = [
    ("func", re.compile(r"^\s*(?:function\s+)?([A-Za-z_][\w-]*)\s*\(\s*\)\s*\{?")),
]

PYTHON_FALLBACK_PATTERNS = [
    ("class", re.compile(r"^(\s*)class\s+([A-Za-z_]\w*)")),
    ("def", re.compile(r"^(\s*)(?:async\s+)?def\s+([A-Za-z_]\w*)")),
]


def _format_py_args(args: ast.arguments) -> str:
    names = [a.arg for a in args.posonlyargs] + [a.arg for a in args.args]
    if args.vararg:
        names.append(f"*{args.vararg.arg}")
    names.extend(a.arg for a in args.kwonlyargs)
    if args.kwarg:
        names.append(f"**{args.kwarg.arg}")
    if len(names) > 6:
        return ", ".join(names[:6]) + ", ..."
    return ", ".join(names)


def outline_python(text: str) -> tuple[list[tuple[int, int | None, str, str]], str]:
    """Trích cấu trúc Python bằng AST (có phạm vi dòng start-end); fallback regex khi lỗi cú pháp."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        items: list[tuple[int, int | None, str, str]] = []
        for lineno, line in enumerate(text.splitlines(), start=1):
            for kind, rx in PYTHON_FALLBACK_PATTERNS:
                m = rx.match(line)
                if m:
                    indent = "  " if m.group(1) else ""
                    items.append((lineno, None, kind, f"{indent}{m.group(2)}"))
                    break
        return items, "python-regex-fallback"

    items = []

    def visit(body: list[ast.stmt], prefix: str) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                end = getattr(node, "end_lineno", None)
                items.append((node.lineno, end, "class", f"{prefix}{node.name}"))
                visit(node.body, f"{prefix}{node.name}.")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                end = getattr(node, "end_lineno", None)
                kind = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                sig = _format_py_args(node.args)
                items.append((node.lineno, end, kind, f"{prefix}{node.name}({sig})"))

    visit(tree.body, "")
    return items, "python-ast"


def outline_markdown(text: str) -> tuple[list[tuple[int, int | None, str, str]], str]:
    items: list[tuple[int, int | None, str, str]] = []
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r"^(#{1,4})\s+(.+?)\s*#*$", line)
        if m:
            level = len(m.group(1))
            items.append((lineno, None, f"H{level}", m.group(2)))
    return items, "markdown"


def outline_regex(
    text: str, patterns: list[tuple[str, re.Pattern[str]]], mode: str
) -> tuple[list[tuple[int, int | None, str, str]], str]:
    items: list[tuple[int, int | None, str, str]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for kind, rx in patterns:
            m = rx.match(line)
            if m:
                items.append((lineno, None, kind, m.group(1).strip()))
                break
    return items, mode


def extract_outline(path: Path, text: str) -> tuple[list[tuple[int, int | None, str, str]], str]:
    ext = path.suffix.lower()
    if ext == ".py":
        return outline_python(text)
    if ext in {".md", ".markdown"}:
        return outline_markdown(text)
    if ext in {".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs"}:
        return outline_regex(text, JS_TS_PATTERNS, "js/ts")
    if ext == ".go":
        return outline_regex(text, GO_PATTERNS, "go")
    if ext == ".rs":
        return outline_regex(text, RUST_PATTERNS, "rust")
    if ext in {".sh", ".bash", ".zsh"}:
        return outline_regex(text, SHELL_PATTERNS, "shell")
    # Fallback nhẹ cho ngôn ngữ khác: tìm dòng khai báo phổ biến hoặc heading
    generic = JS_TS_PATTERNS[:5] + GO_PATTERNS
    return outline_regex(text, generic, "generic")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Trích mục lục hàm/class/heading kèm số dòng của tệp lớn để đọc đúng đoạn."
    )
    parser.add_argument("file", help="Đường dẫn tệp cần trích mục lục.")
    parser.add_argument(
        "--filter",
        default="",
        help="Chỉ hiện các mục chứa chuỗi này (không phân biệt hoa thường).",
    )
    parser.add_argument(
        "--max-items",
        type=int,
        default=80,
        help="Số mục tối đa in ra (mặc định: 80).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.max_items < 1:
        print("Lỗi: --max-items phải >= 1.", file=sys.stderr)
        return 2

    target = Path(args.file)
    if not target.exists():
        print(f"Lỗi: tệp không tồn tại: {args.file}", file=sys.stderr)
        return 1
    if not target.is_file():
        print(f"Lỗi: đường dẫn không phải tệp: {args.file}", file=sys.stderr)
        return 1

    raw = target.read_bytes()
    if b"\x00" in raw[:4096]:
        print(f"Lỗi: tệp nhị phân, không hỗ trợ trích mục lục: {args.file}", file=sys.stderr)
        return 1

    text = raw.decode("utf-8", errors="replace")
    total_lines = len(text.splitlines())
    kb = max(1, (len(raw) + 1023) // 1024)

    items, mode = extract_outline(target, text)
    if args.filter:
        needle = args.filter.lower()
        items = [it for it in items if needle in it[3].lower() or needle in it[2].lower()]

    print(f"# {target.name} ({total_lines} dòng, {kb}KB, parser={mode}, mục={len(items)})")
    if not items:
        print("(Không tìm thấy ký hiệu phù hợp)")
        return 0

    shown = items[: args.max_items]
    for start, end, kind, label in shown:
        loc = f"L{start}-L{end}" if end is not None else f"L{start}"
        print(f"{loc:11} [{kind:9}] {label}")

    if len(items) > args.max_items:
        print(f"... (+{len(items) - args.max_items} mục khác; dùng --filter để thu hẹp)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
