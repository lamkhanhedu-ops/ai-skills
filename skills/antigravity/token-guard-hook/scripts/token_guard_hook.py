#!/usr/bin/env python3
"""Antigravity Lifecycle Hook (PreToolUse & PreInvocation) cưỡng chế tiết kiệm token an toàn."""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path
from typing import Any

# Ngưỡng bảo vệ đọc tệp không có StartLine/EndLine
MAX_FULL_READ_BYTES = 30 * 1024  # 30 KB
MAX_FULL_READ_LINES = 500
MAX_CAT_BYTES = 40 * 1024  # 40 KB

# Ngưỡng nhắc nén ngữ cảnh trong PreInvocation
STEP_THRESHOLDS = (80, 140)

LOCKFILE_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "bun.lock",
    "bun.lockb",
    "cargo.lock",
    "poetry.lock",
    "composer.lock",
    "gemfile.lock",
    "pipfile.lock",
    "podfile.lock",
    "go.sum",
}

MINIFIED_SUFFIXES = (".min.js", ".min.css", ".js.map", ".css.map")

MEDIA_OR_BINARY_EXTS = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".heif", ".ico", ".bmp",
    ".pdf", ".docx", ".doc", ".pptx", ".ppt", ".odt", ".odp",
    ".xlsx", ".xls", ".ods",
    ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".flac",
    ".mp4", ".webm", ".mov", ".avi",
    ".zip", ".tar", ".gz", ".7z", ".rar", ".sqlite", ".db", ".pyc",
}

SHELL_META_RE = re.compile(r"(\|\||&&|[|;><`$\n])")
PIPE_FILTER_RE = re.compile(r"\|\s*(head|tail|wc|grep|rg|awk|sed|cut|sort|uniq)\b")
LS_RECURSIVE_RE = re.compile(r"^ls(?:\s+-[A-Za-z]*R[A-Za-z]*|\s+--recursive)\b")

# Đường dẫn tới bộ script dùng chung trong cùng kho skill (không hardcode đường dẫn cá nhân)
SKILLS_ROOT = Path(__file__).resolve().parents[3]
SHARED_SCRIPTS = SKILLS_ROOT / "shared" / "token-efficiency" / "scripts"
COMPACT_EXEC = SHARED_SCRIPTS / "compact_exec.py"
FILE_OUTLINE = SHARED_SCRIPTS / "file_outline.py"
PROJECT_OUTLINE = SHARED_SCRIPTS / "project_outline.py"


def emit(payload: dict[str, Any]) -> int:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return 0


def is_lock_or_minified(path: Path) -> bool:
    low = path.name.lower()
    if low in LOCKFILE_NAMES:
        return True
    return any(low.endswith(sfx) for sfx in MINIFIED_SUFFIXES)


def resolve_path(raw_path: str, cwd: str) -> Path:
    p = Path(raw_path).expanduser()
    if not p.is_absolute() and cwd:
        p = Path(cwd) / p
    return p


def handle_read_file(args: dict[str, Any], cwd: str) -> dict[str, Any]:
    raw_path = args.get("Path") or args.get("AbsolutePath") or ""
    if not isinstance(raw_path, str) or not raw_path.strip():
        return {"decision": "allow"}

    # Nếu đã chủ động giới hạn dải dòng hoặc đọc theo offset -> luôn cho phép
    if any(args.get(k) is not None for k in ("StartLine", "EndLine", "ByteOffset")):
        return {"decision": "allow"}

    target = resolve_path(raw_path, cwd)
    ext = target.suffix.lower()
    if ext in MEDIA_OR_BINARY_EXTS:
        return {"decision": "allow"}

    if is_lock_or_minified(target):
        return {
            "decision": "deny",
            "reason": (
                f"[Token Guard] Đã chặn đọc trọn tệp lockfile/minified '{target.name}' không có StartLine/EndLine. "
                "Nếu thực sự cần kiểm tra một đoạn cụ thể, hãy truyền StartLine/EndLine hoặc lọc bằng grep."
            ),
        }

    try:
        st = target.stat()
    except OSError:
        return {"decision": "allow"}

    if not target.is_file():
        return {"decision": "allow"}

    size_bytes = st.st_size
    if size_bytes > MAX_FULL_READ_BYTES:
        kb = max(1, (size_bytes + 1023) // 1024)
        outline_hint = f"python3 -B {shlex.quote(str(FILE_OUTLINE))} {shlex.quote(str(target))}"
        return {
            "decision": "deny",
            "reason": (
                f"[Token Guard] Đã chặn đọc trọn tệp lớn '{target.name}' ({kb}KB > 30KB) không có StartLine/EndLine. "
                f"Hãy trích mục lục trước bằng: `{outline_hint}` rồi đọc đúng StartLine/EndLine cần thiết."
            ),
        }

    # Kiểm tra thêm số dòng cho tệp <= 30KB (nhanh, chỉ đọc <= 30KB)
    try:
        line_count = target.read_bytes().count(b"\n") + 1
    except OSError:
        return {"decision": "allow"}

    if line_count > MAX_FULL_READ_LINES:
        outline_hint = f"python3 -B {shlex.quote(str(FILE_OUTLINE))} {shlex.quote(str(target))}"
        return {
            "decision": "deny",
            "reason": (
                f"[Token Guard] Đã chặn đọc trọn tệp dài '{target.name}' ({line_count} dòng > {MAX_FULL_READ_LINES} dòng) "
                f"không có StartLine/EndLine. Hãy trích mục lục bằng: `{outline_hint}` rồi đọc đúng đoạn cần thiết."
            ),
        }

    return {"decision": "allow"}


def is_wrappable_test_or_build(tokens: list[str]) -> bool:
    if not tokens:
        return False
    first = Path(tokens[0]).name
    if first in {"pytest", "py.test"}:
        return True
    if first in {"python", "python3"} and len(tokens) >= 3:
        # Cho phép cờ đơn như -B trước -m pytest / -m unittest
        for i in range(1, min(len(tokens) - 1, 4)):
            if tokens[i] == "-m" and tokens[i + 1] in {"pytest", "unittest"}:
                return True
        return False
    if first in {"npm", "pnpm", "yarn"} and len(tokens) >= 2:
        sub = tokens[1]
        if sub in {"test", "ci", "install", "build", "lint", "typecheck"}:
            return True
        if sub == "run" and len(tokens) >= 3 and tokens[2] in {"test", "build", "lint", "typecheck", "check"}:
            return True
        return False
    if first == "npx" and len(tokens) >= 2 and tokens[1] in {"jest", "vitest", "tsc", "eslint", "playwright"}:
        return True
    if first == "go" and len(tokens) >= 2 and tokens[1] in {"test", "build", "vet"}:
        return True
    if first == "cargo" and len(tokens) >= 2 and tokens[1] in {"test", "build", "check", "clippy"}:
        return True
    return False


def handle_run_command(args: dict[str, Any], cwd: str) -> dict[str, Any]:
    cmd = args.get("CommandLine")
    if not isinstance(cmd, str) or not cmd.strip():
        return {"decision": "allow"}

    stripped = cmd.strip()

    # Cửa thoát tường minh khi người dùng/agent thực sự cần raw stdout
    if stripped.startswith("TOKEN_GUARD_RAW=1 ") or "compact_exec.py" in stripped:
        return {"decision": "allow"}

    # Tuyệt đối không can thiệp tiến trình daemon chạy nền vô hạn
    if args.get("IsDaemon") is True:
        return {"decision": "allow"}

    has_filter_pipe = bool(PIPE_FILTER_RE.search(stripped))

    # 1. Chặn `find` không có -maxdepth và không lọc đầu ra
    if re.match(r"^find\b", stripped) and "-maxdepth" not in stripped and not has_filter_pipe and ">" not in stripped:
        hint = f"python3 -B {shlex.quote(str(PROJECT_OUTLINE))} . --max-depth 3"
        return {
            "decision": "deny",
            "reason": (
                "[Token Guard] Đã chặn lệnh `find` không có `-maxdepth` và không giới hạn đầu ra (nguy cơ tràn ngữ cảnh). "
                f"Hãy dùng `{hint}` hoặc thêm `-maxdepth` / `| head -n 50` (hoặc thêm tiền tố `TOKEN_GUARD_RAW=1 ` nếu buộc phải chạy)."
            ),
        }

    # 2. Chặn `ls -R` không lọc đầu ra
    if LS_RECURSIVE_RE.match(stripped) and not has_filter_pipe and ">" not in stripped:
        hint = f"python3 -B {shlex.quote(str(PROJECT_OUTLINE))} . --max-depth 3"
        return {
            "decision": "deny",
            "reason": (
                "[Token Guard] Đã chặn lệnh `ls -R` không giới hạn đầu ra. "
                f"Hãy dùng `{hint}` hoặc thêm `| head -n 50`."
            ),
        }

    # 3. Chặn `cat` đơn lẻ đọc tệp lớn / lockfile vào stdout
    if not SHELL_META_RE.search(stripped):
        try:
            tokens = shlex.split(stripped)
        except ValueError:
            return {"decision": "allow"}

        if tokens and Path(tokens[0]).name == "cat":
            file_args = [t for t in tokens[1:] if not t.startswith("-")]
            for fa in file_args:
                target = resolve_path(fa, cwd)
                if is_lock_or_minified(target):
                    return {
                        "decision": "deny",
                        "reason": (
                            f"[Token Guard] Đã chặn `cat` lockfile/minified '{target.name}'. "
                            "Hãy dùng `grep` hoặc `read_file` theo StartLine/EndLine."
                        ),
                    }
                try:
                    if target.is_file() and target.stat().st_size > MAX_CAT_BYTES:
                        kb = max(1, (target.stat().st_size + 1023) // 1024)
                        hint = f"python3 -B {shlex.quote(str(FILE_OUTLINE))} {shlex.quote(str(target))}"
                        return {
                            "decision": "deny",
                            "reason": (
                                f"[Token Guard] Đã chặn `cat` tệp lớn '{target.name}' ({kb}KB > 40KB) vào stdout. "
                                f"Hãy trích mục lục bằng `{hint}` rồi đọc đúng đoạn cần thiết."
                            ),
                        }
                except OSError:
                    pass

        # 4. Tự động bọc lệnh build/test đơn lẻ qua compact_exec.py bằng overwrite
        if COMPACT_EXEC.is_file() and is_wrappable_test_or_build(tokens):
            wrapped = (
                f"python3 -B {shlex.quote(str(COMPACT_EXEC))} "
                f"--max-lines 80 --tail 25 -- {stripped}"
            )
            return {
                "decision": "allow",
                "overwrite": {
                    "CommandLine": wrapped,
                },
            }

    return {"decision": "allow"}


def handle_pre_tool_use(payload: dict[str, Any]) -> dict[str, Any]:
    tool_call = payload.get("toolCall") or {}
    tool_name = str(tool_call.get("name") or "").lower()
    args = tool_call.get("args") or {}
    cwd = str(payload.get("cwd") or "")

    if tool_name in {"read_file", "view_file"}:
        return handle_read_file(args, cwd)
    if tool_name == "run_command":
        return handle_run_command(args, cwd)
    return {"decision": "allow"}


def handle_pre_invocation(payload: dict[str, Any]) -> dict[str, Any]:
    # Chỉ kiểm tra ở đầu lượt người dùng (invocationNum == 0) để không lặp giữa các tool call
    if payload.get("invocationNum", 0) != 0:
        return {}

    steps = int(payload.get("initialNumSteps") or 0)
    bucket = 0
    for threshold in STEP_THRESHOLDS:
        if steps >= threshold:
            bucket = threshold
    if bucket == 0:
        return {}

    conv_id = str(payload.get("conversationId") or "default")
    art_dir = str(payload.get("artifactDirectoryPath") or "")
    state_file: Path | None = None
    state: dict[str, int] = {}

    if art_dir:
        state_file = Path(art_dir) / "scratch" / ".token_guard_state.json"
        try:
            if state_file.is_file():
                loaded = json.loads(state_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    state = {str(k): int(v) for k, v in loaded.items() if isinstance(v, int)}
        except (OSError, ValueError):
            state = {}

        if state.get(conv_id, 0) >= bucket:
            return {}

        try:
            state_file.parent.mkdir(parents=True, exist_ok=True)
            state[conv_id] = bucket
            tmp = state_file.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, state_file)
        except OSError:
            pass

    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": (
                        f"[Token Guard] Phiên hiện tại đã đạt {steps} bước. "
                        "Khi hoàn tất pha công việc hiện tại, hãy chủ động gợi ý anh chạy `/compact` "
                        "(và cập nhật `EXECUTIVE SNAPSHOT` trong `HANDOFF.md` nếu đang làm dự án có hồ sơ trí nhớ)."
                    )
                }
            }
        ]
    }


def main() -> int:
    raw = sys.stdin.read()
    if not raw.strip():
        return emit({})

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return emit({})

    if not isinstance(payload, dict):
        return emit({})

    event = str(payload.get("hookEventName") or "")
    if event == "PreToolUse":
        return emit(handle_pre_tool_use(payload))
    if event == "PreInvocation":
        return emit(handle_pre_invocation(payload))
    return emit({})


if __name__ == "__main__":
    raise SystemExit(main())
