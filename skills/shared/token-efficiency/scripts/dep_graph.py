#!/usr/bin/env python3
"""Đồ thị phụ thuộc liên tệp siêu nhẹ (Python/JS/TS, 100% stdlib, cache /tmp) tiết kiệm token."""

from __future__ import annotations

import argparse
import ast
import fnmatch
import hashlib
import json
import os
import re
import sys
import tempfile
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any

CACHE_VERSION = 1
MAX_FILE_BYTES = 1024 * 1024  # 1 MB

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
    "backups",
    "graphify-out",
}

CODE_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}
JS_TS_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")

JS_STATIC_IMPORT_RE = re.compile(
    r"""(?:^|[;\n])\s*(?:import|export)\s+(?:[^'"]*?\s+from\s+)?['"]([^'"]+)['"]""",
    re.MULTILINE,
)
JS_REQUIRE_RE = re.compile(r"""\brequire\s*\(\s*['"]([^'"]+)['"]\s*\)""")
JS_DYNAMIC_IMPORT_RE = re.compile(r"""\bimport\s*\(\s*['"]([^'"]+)['"]\s*\)""")
PY_FALLBACK_IMPORT_RE = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))", re.MULTILINE)


def load_gitignore(root: Path) -> list[tuple[str, bool]]:
    gi = root / ".gitignore"
    if not gi.is_file():
        return []
    patterns: list[tuple[str, bool]] = []
    try:
        for line in gi.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or s.startswith("!"):
                continue
            dir_only = s.endswith("/")
            pat = s.rstrip("/").lstrip("/")
            if pat.startswith("./"):
                pat = pat[2:]
            if pat:
                patterns.append((pat, dir_only))
    except OSError:
        return []
    return patterns


def is_ignored(rel_posix: str, name: str, is_dir: bool, patterns: list[tuple[str, bool]]) -> bool:
    if name in DEFAULT_IGNORES or (name.startswith(".") and name not in {".", ".."}):
        return True
    if not is_dir and (name.endswith(".min.js") or name.endswith(".min.css") or name.endswith(".d.ts")):
        return True
    for pat, dir_only in patterns:
        if dir_only and not is_dir:
            continue
        if "/" in pat:
            if fnmatch.fnmatch(rel_posix, pat) or rel_posix.startswith(pat + "/"):
                return True
        elif fnmatch.fnmatch(name, pat):
            return True
    return False


def scan_code_files(root: Path, use_gitignore: bool, extra_ignores: set[str] | None = None) -> list[tuple[str, Path, int, int]]:
    patterns = load_gitignore(root) if use_gitignore else []
    extra = extra_ignores or set()
    results: list[tuple[str, Path, int, int]] = []

    def walk(cur: Path, rel_base: str) -> None:
        try:
            entries = list(os.scandir(cur))
        except OSError:
            return
        for entry in entries:
            name = entry.name
            is_dir = entry.is_dir(follow_symlinks=False)
            rel = f"{rel_base}/{name}" if rel_base else name
            if name in extra or is_ignored(rel, name, is_dir, patterns):
                continue
            if is_dir:
                walk(Path(entry.path), rel)
            else:
                ext = Path(name).suffix.lower()
                if ext not in CODE_EXTS:
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if st.st_size <= MAX_FILE_BYTES:
                    results.append((rel, Path(entry.path), st.st_mtime_ns, st.st_size))

    walk(root, "")
    results.sort(key=lambda x: x[0])
    return results


def load_ts_aliases(root: Path) -> list[tuple[str, str]]:
    """Đọc compilerOptions.paths từ tsconfig.json hoặc jsconfig.json (chịu được comment JSONC)."""
    aliases: list[tuple[str, str]] = []
    for cfg_name in ("tsconfig.json", "jsconfig.json"):
        cfg_path = root / cfg_name
        if not cfg_path.is_file():
            continue
        try:
            raw = cfg_path.read_text(encoding="utf-8", errors="ignore")
            raw = re.sub(r"/\*.*?\*/", "", raw, flags=re.DOTALL)
            raw = re.sub(r"(?m)^\s*//.*$", "", raw)
            raw = re.sub(r",(\s*[}\]])", r"\1", raw)
            data = json.loads(raw)
        except (OSError, ValueError):
            continue
        opts = data.get("compilerOptions") or {}
        base_url = str(opts.get("baseUrl") or ".").strip().rstrip("/")
        paths = opts.get("paths") or {}
        if isinstance(paths, dict):
            for key, targets in paths.items():
                if not isinstance(key, str) or not isinstance(targets, list) or not targets:
                    continue
                prefix = key[:-1] if key.endswith("*") else key
                target = str(targets[0])
                t_prefix = target[:-1] if target.endswith("*") else target
                t_prefix = t_prefix.lstrip("./").rstrip("/")
                if base_url and base_url != ".":
                    t_prefix = f"{base_url}/{t_prefix}".strip("/")
                aliases.append((prefix, t_prefix))
        break
    return aliases


def extract_python_imports(text: str) -> list[tuple[str, int, list[str], str]]:
    """Trả về danh sách (module, level, imported_names, confidence)."""
    out: list[tuple[str, int, list[str], str]] = []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        for m in PY_FALLBACK_IMPORT_RE.finditer(text):
            mod = m.group(1) or m.group(2) or ""
            if mod:
                out.append((mod, 0, [], "INFERRED"))
        return out

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.append((alias.name, 0, [], "EXTRACTED"))
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            names = [a.name for a in node.names if a.name != "*"]
            out.append((mod, int(node.level or 0), names, "EXTRACTED"))
    return out


def extract_js_imports(text: str) -> list[tuple[str, str]]:
    """Trả về danh sách (specifier, confidence)."""
    out: list[tuple[str, str]] = []
    for rx, conf in (
        (JS_STATIC_IMPORT_RE, "EXTRACTED"),
        (JS_REQUIRE_RE, "EXTRACTED"),
        (JS_DYNAMIC_IMPORT_RE, "INFERRED"),
    ):
        for m in rx.finditer(text):
            spec = m.group(1).strip()
            if spec:
                out.append((spec, conf))
    return out


def resolve_python_target(
    src_rel: str,
    mod: str,
    level: int,
    names: list[str],
    base_conf: str,
    file_set: set[str],
    stem_index: dict[str, list[str]],
) -> list[tuple[str, str]]:
    resolved: list[tuple[str, str]] = []
    src_dir = Path(src_rel).parent

    def try_candidates(cands: list[str], conf: str) -> bool:
        hit = False
        for cand in cands:
            norm = cand.lstrip("./")
            if norm in file_set and norm != src_rel:
                resolved.append((norm, conf))
                hit = True
        return hit

    if level > 0:
        base = src_dir
        for _ in range(level - 1):
            base = base.parent
        mod_path = base / mod.replace(".", "/") if mod else base
        cands = [f"{mod_path.as_posix()}.py", f"{mod_path.as_posix()}/__init__.py"]
        if not try_candidates(cands, base_conf) and names:
            for nm in names:
                sub = mod_path / nm
                try_candidates([f"{sub.as_posix()}.py", f"{sub.as_posix()}/__init__.py"], base_conf)
        return resolved

    if not mod:
        return resolved

    mod_rel = mod.replace(".", "/")
    direct_cands = [
        f"{mod_rel}.py",
        f"{mod_rel}/__init__.py",
        f"src/{mod_rel}.py",
        f"src/{mod_rel}/__init__.py",
    ]
    if src_dir.as_posix() not in {".", ""}:
        direct_cands.extend(
            [
                f"{src_dir.as_posix()}/{mod_rel}.py",
                f"{src_dir.as_posix()}/{mod_rel}/__init__.py",
            ]
        )

    if try_candidates(direct_cands, base_conf):
        return resolved

    if names:
        for nm in names:
            sub_cands = [
                f"{mod_rel}/{nm}.py",
                f"{mod_rel}/{nm}/__init__.py",
                f"src/{mod_rel}/{nm}.py",
                f"src/{mod_rel}/{nm}/__init__.py",
            ]
            try_candidates(sub_cands, base_conf)
        if resolved:
            return resolved

    # Fallback INFERRED: khớp duy nhất theo tên tệp nếu là module nội bộ 1 tầng
    if "." not in mod:
        matches = [f for f in stem_index.get(mod, []) if f.endswith(".py") and f != src_rel]
        if len(matches) == 1:
            resolved.append((matches[0], "INFERRED"))
    return resolved


def resolve_js_target(
    src_rel: str,
    spec: str,
    base_conf: str,
    file_set: set[str],
    ts_aliases: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    cand_bases: list[tuple[str, str]] = []
    if spec.startswith("."):
        joined = Path(os.path.normpath((Path(src_rel).parent / spec).as_posix())).as_posix()
        cand_bases.append((joined, base_conf))
    else:
        matched_alias = False
        for prefix, target_prefix in ts_aliases:
            if spec.startswith(prefix):
                rest = spec[len(prefix) :].lstrip("/")
                joined = f"{target_prefix}/{rest}".strip("/") if target_prefix else rest
                cand_bases.append((joined, base_conf))
                matched_alias = True
        if not matched_alias and spec.startswith("@/"):
            rest = spec[2:]
            cand_bases.append((f"src/{rest}", "INFERRED"))
            cand_bases.append((rest, "INFERRED"))

    for base_path, conf in cand_bases:
        norm = Path(os.path.normpath(base_path)).as_posix().lstrip("./")
        if norm in file_set and norm != src_rel:
            return [(norm, conf)]
        # Hỗ trợ ESM TypeScript import './foo.js' trỏ tới 'foo.ts'/'foo.tsx'
        stem_variants = [norm]
        if norm.endswith(".js"):
            stem_variants.append(norm[:-3])
        elif norm.endswith(".jsx"):
            stem_variants.append(norm[:-4])
        for stem in stem_variants:
            for ext in JS_TS_EXTS:
                c = f"{stem}{ext}"
                if c in file_set and c != src_rel:
                    return [(c, conf)]
            for ext in JS_TS_EXTS:
                c = f"{stem}/index{ext}"
                if c in file_set and c != src_rel:
                    return [(c, conf)]
    return []


def cache_file_for(root: Path) -> Path:
    digest = hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / "token-efficiency-depcache" / f"{digest}.json"


def build_graph(
    root: Path, use_gitignore: bool, use_cache: bool, extra_ignores: set[str] | None = None
) -> dict[str, Any]:
    files = scan_code_files(root, use_gitignore=use_gitignore, extra_ignores=extra_ignores)
    file_set = {rel for rel, _, _, _ in files}
    stem_index: dict[str, list[str]] = defaultdict(list)
    for rel, _, _, _ in files:
        stem_index[Path(rel).stem].append(rel)

    ts_aliases = load_ts_aliases(root)
    alias_sig = json.dumps(ts_aliases, sort_keys=True)

    cpath = cache_file_for(root)
    cached_entries: dict[str, Any] = {}
    if use_cache and cpath.is_file():
        try:
            cdata = json.loads(cpath.read_text(encoding="utf-8"))
            if cdata.get("v") == CACHE_VERSION and cdata.get("aliases") == alias_sig:
                cached_entries = cdata.get("files") or {}
        except (OSError, ValueError):
            cached_entries = {}

    raw_imports_by_file: dict[str, dict[str, Any]] = {}
    cache_hits = 0
    for rel, fpath, mtime_ns, size in files:
        prev = cached_entries.get(rel)
        if prev and prev.get("m") == mtime_ns and prev.get("s") == size:
            raw_imports_by_file[rel] = prev
            cache_hits += 1
            continue

        try:
            text = fpath.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        ext = fpath.suffix.lower()
        if ext == ".py":
            parsed = extract_python_imports(text)
            raw_imports_by_file[rel] = {"m": mtime_ns, "s": size, "k": "py", "i": parsed}
        else:
            parsed_js = extract_js_imports(text)
            raw_imports_by_file[rel] = {"m": mtime_ns, "s": size, "k": "js", "i": parsed_js}

    if use_cache:
        try:
            cpath.parent.mkdir(parents=True, exist_ok=True)
            tmp = cpath.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps({"v": CACHE_VERSION, "aliases": alias_sig, "files": raw_imports_by_file}),
                encoding="utf-8",
            )
            os.replace(tmp, cpath)
        except OSError:
            pass

    # Phân giải cạnh nội bộ (luôn đối chiếu với file_set hiện tại)
    outgoing: dict[str, dict[str, str]] = defaultdict(dict)
    incoming: dict[str, dict[str, str]] = defaultdict(dict)

    for rel, meta in raw_imports_by_file.items():
        if meta["k"] == "py":
            for mod, level, names, conf in meta["i"]:
                for tgt, econf in resolve_python_target(rel, mod, level, names, conf, file_set, stem_index):
                    # Ưu tiên EXTRACTED nếu cạnh tồn tại ở cả 2 mức
                    if outgoing[rel].get(tgt) != "EXTRACTED":
                        outgoing[rel][tgt] = econf
                        incoming[tgt][rel] = econf
        else:
            for spec, conf in meta["i"]:
                for tgt, econf in resolve_js_target(rel, spec, conf, file_set, ts_aliases):
                    if outgoing[rel].get(tgt) != "EXTRACTED":
                        outgoing[rel][tgt] = econf
                        incoming[tgt][rel] = econf

    extracted_cnt = sum(1 for targets in outgoing.values() for c in targets.values() if c == "EXTRACTED")
    inferred_cnt = sum(1 for targets in outgoing.values() for c in targets.values() if c == "INFERRED")

    return {
        "files": [rel for rel, _, _, _ in files],
        "file_set": file_set,
        "outgoing": outgoing,
        "incoming": incoming,
        "extracted": extracted_cnt,
        "inferred": inferred_cnt,
        "cache_hits": cache_hits,
    }


def normalize_target_arg(root: Path, raw_arg: str, file_set: set[str]) -> str | None:
    p = Path(raw_arg)
    if p.is_absolute():
        try:
            rel = p.resolve().relative_to(root).as_posix()
        except ValueError:
            rel = raw_arg
    else:
        rel = raw_arg.lstrip("./").replace("\\", "/")

    if rel in file_set:
        return rel
    # Khớp hậu tố duy nhất (ví dụ truyền 'web_server.py' thay vì 'src/web_server.py')
    suffix_matches = [f for f in file_set if f.endswith("/" + rel) or f == rel]
    if len(suffix_matches) == 1:
        return suffix_matches[0]
    return None


def cmd_hubs(graph: dict[str, Any], top_n: int) -> int:
    files = graph["files"]
    incoming = graph["incoming"]
    outgoing = graph["outgoing"]
    print(
        f"# Dependency Hubs ({len(files)} tệp mã nguồn | "
        f"cạnh: {graph['extracted']} EXTRACTED, {graph['inferred']} INFERRED | "
        f"cache_hits={graph['cache_hits']}/{len(files)})"
    )
    ranked = sorted(
        files,
        key=lambda f: (len(incoming.get(f, {})), len(outgoing.get(f, {})), f),
        reverse=True,
    )
    non_zero = [f for f in ranked if incoming.get(f) or outgoing.get(f)]
    if not non_zero:
        print("(Chưa phát hiện cạnh phụ thuộc nội bộ nào)")
        return 0

    print(f"{'IN':>4} {'OUT':>4}  Tệp")
    for f in non_zero[:top_n]:
        print(f"{len(incoming.get(f, {})):>4} {len(outgoing.get(f, {})):>4}  {f}")
    return 0


def cmd_impact(root: Path, graph: dict[str, Any], target_arg: str, depth: int) -> int:
    target = normalize_target_arg(root, target_arg, graph["file_set"])
    if not target:
        print(f"Lỗi: không tìm thấy tệp nội bộ khớp '{target_arg}' trong đồ thị.", file=sys.stderr)
        return 1

    incoming = graph["incoming"]
    outgoing = graph["outgoing"]

    print(f"# Impact Analysis: {target}")
    ups = sorted(outgoing.get(target, {}).items())
    print(f"## Phụ thuộc vào ({len(ups)} tệp nội bộ):")
    if ups:
        for dst, conf in ups[:30]:
            print(f"  -> {dst} [{conf}]")
        if len(ups) > 30:
            print(f"  ... (+{len(ups) - 30} tệp khác)")
    else:
        print("  (Không import tệp nội bộ nào)")

    # BFS ngược theo incoming tới độ sâu `depth`
    visited = {target}
    frontier = [target]
    total_impacted = 0
    for hop in range(1, depth + 1):
        next_level: list[tuple[str, str, str]] = []
        next_nodes: list[str] = []
        for node in frontier:
            for caller, conf in sorted(incoming.get(node, {}).items()):
                if caller not in visited:
                    visited.add(caller)
                    next_level.append((caller, node, conf))
                    next_nodes.append(caller)
        if not next_level:
            break
        total_impacted += len(next_level)
        print(f"## Bị ảnh hưởng bậc {hop} ({len(next_level)} tệp):")
        for caller, via, conf in next_level[:30]:
            via_txt = f" (qua {via})" if hop > 1 else ""
            print(f"  <- {caller} [{conf}]{via_txt}")
        if len(next_level) > 30:
            print(f"  ... (+{len(next_level) - 30} tệp khác)")
        frontier = next_nodes

    if total_impacted == 0:
        print("## Bị ảnh hưởng: (0 tệp nội bộ import tệp này)")
    return 0


def cmd_path(root: Path, graph: dict[str, Any], src_arg: str, dst_arg: str) -> int:
    src = normalize_target_arg(root, src_arg, graph["file_set"])
    dst = normalize_target_arg(root, dst_arg, graph["file_set"])
    if not src or not dst:
        missing = src_arg if not src else dst_arg
        print(f"Lỗi: không tìm thấy tệp nội bộ '{missing}' trong đồ thị.", file=sys.stderr)
        return 1
    if src == dst:
        print(f"# Path: {src} (cùng một tệp)")
        return 0

    outgoing = graph["outgoing"]
    incoming = graph["incoming"]

    def bfs(directed: bool) -> list[tuple[str, str, str]] | None:
        q: deque[str] = deque([src])
        parent: dict[str, tuple[str, str, str] | None] = {src: None}
        while q:
            cur = q.popleft()
            neighbors: list[tuple[str, str, str]] = [
                (nxt, "->", conf) for nxt, conf in sorted(outgoing.get(cur, {}).items())
            ]
            if not directed:
                neighbors.extend(
                    (nxt, "<-", conf) for nxt, conf in sorted(incoming.get(cur, {}).items())
                )
            for nxt, arrow, conf in neighbors:
                if nxt not in parent:
                    parent[nxt] = (cur, arrow, conf)
                    if nxt == dst:
                        chain: list[tuple[str, str, str]] = []
                        node = dst
                        while parent[node] is not None:
                            prev, arr, c = parent[node]  # type: ignore[misc]
                            chain.append((prev, arr, f"{node} [{c}]"))
                            node = prev
                        chain.reverse()
                        return chain
                    q.append(nxt)
        return None

    chain = bfs(directed=True)
    mode = "có hướng (A import ... -> B)"
    if chain is None:
        chain = bfs(directed=False)
        mode = "vô hướng (qua trung gian chung)"

    if chain is None:
        print(f"# Path: không có đường nối nội bộ giữa '{src}' và '{dst}'")
        return 0

    print(f"# Path ({len(chain)} bước, {mode}):")
    for left, arrow, right in chain:
        print(f"  {left} {arrow} {right}")
    return 0


def cmd_symbol(
    root: Path, use_gitignore: bool, symbol: str, max_refs: int, extra_ignores: set[str] | None = None
) -> int:
    files = scan_code_files(root, use_gitignore=use_gitignore, extra_ignores=extra_ignores)
    escaped = re.escape(symbol)
    word_re = re.compile(rf"\b{escaped}\b")
    def_re = re.compile(
        rf"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?"
        rf"(?:def|class|function|interface|type|enum|(?:const|let|var)\s+(?={escaped}\s*=))\s+{escaped}\b"
    )

    defined: list[tuple[str, int, str]] = []
    used: list[tuple[str, int, str]] = []

    for rel, fpath, _, _ in files:
        try:
            text = fpath.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if symbol not in text:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            if not word_re.search(line):
                continue
            snippet = line.strip()
            if len(snippet) > 100:
                snippet = snippet[:97] + "..."
            if def_re.match(line):
                defined.append((rel, lineno, snippet))
            else:
                used.append((rel, lineno, snippet))

    print(f"# Symbol '{symbol}' (DEFINED={len(defined)}, USED={len(used)})")
    if defined:
        print("## DEFINED [EXTRACTED]:")
        for rel, ln, snip in defined[:max_refs]:
            print(f"  {rel}:{ln} | {snip}")
    else:
        print("## DEFINED: (không tìm thấy khai báo chuẩn)")

    if used:
        print(f"## USED ({min(len(used), max_refs)}/{len(used)} điểm tham chiếu):")
        for rel, ln, snip in used[:max_refs]:
            print(f"  {rel}:{ln} | {snip}")
        if len(used) > max_refs:
            by_file = Counter(rel for rel, _, _ in used)
            top_files = ", ".join(f"{f}({c})" for f, c in by_file.most_common(5))
            print(f"  ... (+{len(used) - max_refs} điểm khác; tập trung nhiều nhất tại: {top_files})")
    else:
        print("## USED: (0 điểm tham chiếu khác)")
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Đồ thị phụ thuộc liên tệp Python/JS/TS siêu nhẹ (0 phụ thuộc ngoài, cache /tmp)."
    )
    parser.add_argument("root", nargs="?", default=".", help="Thư mục gốc dự án (mặc định: .).")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--hubs", action="store_true", help="Liệt kê các tệp trung tâm (god files) của dự án.")
    mode.add_argument("--impact", metavar="FILE", help="Phân tích tệp bị ảnh hưởng khi sửa FILE.")
    mode.add_argument("--path", nargs=2, metavar=("FILE_A", "FILE_B"), help="Tìm đường phụ thuộc giữa 2 tệp.")
    mode.add_argument("--symbol", metavar="NAME", help="Tìm nơi định nghĩa (DEFINED) và gọi (USED) của 1 symbol.")
    parser.add_argument("--top", type=int, default=15, help="Số mục tối đa cho --hubs (mặc định: 15).")
    parser.add_argument("--depth", type=int, default=2, help="Độ sâu lan truyền cho --impact (mặc định: 2).")
    parser.add_argument("--max-refs", type=int, default=25, help="Số tham chiếu tối đa cho --symbol (mặc định: 25).")
    parser.add_argument("--no-gitignore", action="store_true", help="Không lọc theo .gitignore.")
    parser.add_argument("--no-cache", action="store_true", help="Bỏ qua cache /tmp và quét mới hoàn toàn.")
    parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        help="Tên tệp/thư mục bổ sung cần bỏ qua (có thể lặp lại nhiều lần).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.top < 1 or args.depth < 1 or args.max_refs < 1:
        print("Lỗi: --top, --depth và --max-refs phải >= 1.", file=sys.stderr)
        return 2

    root = Path(args.root).resolve()
    if not root.exists() or not root.is_dir():
        print(f"Lỗi: thư mục không hợp lệ: {args.root}", file=sys.stderr)
        return 1

    use_gitignore = not args.no_gitignore
    extra_ignores = set(args.ignore)
    if args.symbol:
        return cmd_symbol(
            root, use_gitignore=use_gitignore, symbol=args.symbol, max_refs=args.max_refs, extra_ignores=extra_ignores
        )

    graph = build_graph(
        root, use_gitignore=use_gitignore, use_cache=not args.no_cache, extra_ignores=extra_ignores
    )
    if args.impact:
        return cmd_impact(root, graph, args.impact, depth=args.depth)
    if args.path:
        return cmd_path(root, graph, args.path[0], args.path[1])
    return cmd_hubs(graph, top_n=args.top)


if __name__ == "__main__":
    raise SystemExit(main())
