#!/usr/bin/env python3
"""In bản đồ cấu trúc thư mục gọn nhẹ, tự đọc .gitignore và gắn cờ tệp nặng để tiết kiệm token."""

from __future__ import annotations

import argparse
import fnmatch
import os
import sys
from pathlib import Path

DEFAULT_IGNORES = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    ".next",
    ".nuxt",
    ".turbo",
    ".cache",
    "coverage",
    "target",
    "vendor",
    ".idea",
    ".vscode",
    ".DS_Store",
}


def load_gitignore_patterns(root: Path) -> list[tuple[str, bool]]:
    """Đọc các mẫu bỏ qua cơ bản từ .gitignore ở thư mục gốc.

    Trả về danh sách (pattern, dir_only). Bỏ qua comment và mẫu phủ định (!).
    """
    gitignore = root / ".gitignore"
    if not gitignore.is_file():
        return []

    patterns: list[tuple[str, bool]] = []
    try:
        raw_lines = gitignore.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return []

    for line in raw_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("!"):
            continue
        dir_only = stripped.endswith("/")
        pat = stripped.rstrip("/")
        if pat.startswith("./"):
            pat = pat[2:]
        pat = pat.lstrip("/")
        if pat:
            patterns.append((pat, dir_only))
    return patterns


def is_gitignored(rel_posix: str, name: str, is_dir: bool, patterns: list[tuple[str, bool]]) -> bool:
    for pat, dir_only in patterns:
        if dir_only and not is_dir:
            continue
        if "/" in pat:
            if fnmatch.fnmatch(rel_posix, pat) or rel_posix.startswith(pat + "/"):
                return True
        else:
            if fnmatch.fnmatch(name, pat):
                return True
    return False


def format_size(size_bytes: int) -> str:
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f}MB"
    return f"{max(1, (size_bytes + 1023) // 1024)}KB"


def build_outline(
    root: Path,
    max_depth: int,
    max_entries: int,
    max_lines: int,
    include_hidden: bool,
    extra_ignores: set[str],
    use_gitignore: bool,
    large_file_kb: int,
) -> tuple[list[str], bool]:
    """Tạo danh sách dòng cây thư mục có kiểm soát số dòng tối đa."""
    ignores = DEFAULT_IGNORES | extra_ignores
    gi_patterns = load_gitignore_patterns(root) if use_gitignore else []
    large_threshold = large_file_kb * 1024
    lines: list[str] = [f"{root.name or str(root)}/"]
    truncated_global = False

    def walk(current: Path, rel_base: str, prefix: str, depth: int) -> None:
        nonlocal truncated_global
        if depth > max_depth or truncated_global:
            return

        try:
            raw_entries = list(os.scandir(current))
        except PermissionError:
            if len(lines) < max_lines:
                lines.append(f"{prefix}└── [không có quyền đọc]")
            else:
                truncated_global = True
            return

        filtered = []
        for entry in raw_entries:
            name = entry.name
            if name in ignores:
                continue
            if not include_hidden and name.startswith("."):
                continue
            is_dir = entry.is_dir(follow_symlinks=False)
            rel_posix = f"{rel_base}/{name}" if rel_base else name
            if gi_patterns and is_gitignored(rel_posix, name, is_dir, gi_patterns):
                continue
            filtered.append((entry, is_dir, rel_posix))

        # Thư mục trước, tệp sau; sắp theo alphabet không phân biệt hoa thường.
        filtered.sort(key=lambda item: (not item[1], item[0].name.lower()))

        omitted = 0
        if len(filtered) > max_entries:
            omitted = len(filtered) - max_entries
            filtered = filtered[:max_entries]

        total_items = len(filtered) + (1 if omitted > 0 else 0)

        for idx, (entry, is_dir, rel_posix) in enumerate(filtered):
            if len(lines) >= max_lines:
                truncated_global = True
                return

            is_last = idx == total_items - 1
            connector = "└── " if is_last else "├── "
            if is_dir:
                label = f"{entry.name}/"
            else:
                label = entry.name
                if large_threshold > 0:
                    try:
                        sz = entry.stat(follow_symlinks=False).st_size
                        if sz >= large_threshold:
                            label = f"{entry.name} [{format_size(sz)}]"
                    except OSError:
                        pass

            lines.append(f"{prefix}{connector}{label}")

            if is_dir and depth < max_depth:
                child_prefix = prefix + ("    " if is_last else "│   ")
                walk(Path(entry.path), rel_posix, child_prefix, depth + 1)
                if truncated_global:
                    return

        if omitted > 0:
            if len(lines) >= max_lines:
                truncated_global = True
                return
            lines.append(f"{prefix}└── ... (+{omitted} mục khác)")

    walk(root, "", "", 1)
    return lines, truncated_global


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Hiển thị cây thư mục gọn nhẹ, đọc .gitignore và gắn cờ tệp lớn để tiết kiệm token."
    )
    parser.add_argument(
        "root",
        nargs="?",
        default=".",
        help="Thư mục gốc cần khảo sát (mặc định: thư mục hiện tại).",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=3,
        help="Độ sâu tối đa (mặc định: 3).",
    )
    parser.add_argument(
        "--max-entries",
        type=int,
        default=25,
        help="Số mục tối đa hiển thị trong mỗi thư mục (mặc định: 25).",
    )
    parser.add_argument(
        "--max-lines",
        type=int,
        default=120,
        help="Tổng số dòng tối đa xuất ra (mặc định: 120).",
    )
    parser.add_argument(
        "--large-file-kb",
        type=int,
        default=20,
        help="Gắn nhãn dung lượng [XXKB] cho tệp >= ngưỡng này; đặt 0 để tắt (mặc định: 20).",
    )
    parser.add_argument(
        "--include-hidden",
        action="store_true",
        help="Hiển thị thêm tệp/thư mục ẩn (vẫn bỏ qua .git và thư mục rác mặc định).",
    )
    parser.add_argument(
        "--no-gitignore",
        action="store_true",
        help="Không lọc theo .gitignore ở thư mục gốc.",
    )
    parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        help="Tên tệp/thư mục bổ sung cần bỏ qua (có thể lặp lại cờ nhiều lần).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    if args.max_depth < 1 or args.max_entries < 1 or args.max_lines < 2 or args.large_file_kb < 0:
        print(
            "Lỗi: --max-depth >= 1, --max-entries >= 1, --max-lines >= 2 và --large-file-kb >= 0.",
            file=sys.stderr,
        )
        return 2

    root = Path(args.root).resolve()
    if not root.exists():
        print(f"Lỗi: đường dẫn không tồn tại: {args.root}", file=sys.stderr)
        return 1
    if not root.is_dir():
        print(f"Lỗi: đường dẫn không phải thư mục: {args.root}", file=sys.stderr)
        return 1

    lines, truncated = build_outline(
        root=root,
        max_depth=args.max_depth,
        max_entries=args.max_entries,
        max_lines=args.max_lines,
        include_hidden=args.include_hidden,
        extra_ignores=set(args.ignore),
        use_gitignore=not args.no_gitignore,
        large_file_kb=args.large_file_kb,
    )

    print("\n".join(lines))
    if truncated:
        print(f"... (đã dừng ở giới hạn {args.max_lines} dòng; thu hẹp đường dẫn hoặc giảm --max-depth)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
