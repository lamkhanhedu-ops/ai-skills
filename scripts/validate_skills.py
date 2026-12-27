#!/usr/bin/env python3
"""Kiểm định tự động toàn kho skill đa AI (chung & riêng)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

BUCKETS = ("shared", "antigravity", "codex", "claude")
KEBAB_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SECRET_RE = re.compile(
    r"(password\s*[:=]|api_key\s*[:=]|secret\s*[:=]|bearer\s+[a-z0-9._-]+|"
    r"sk-[a-z0-9]{20,}|ghp_[a-z0-9]{20,}|AIza[0-9A-Za-z_-]{20,}|"
    r"-----BEGIN (RSA|OPENSSH|EC|PRIVATE) KEY-----)",
    re.IGNORECASE,
)


def validate_skill(skill_dir: Path, errors: list[str]) -> str | None:
    folder_name = skill_dir.name
    if not KEBAB_RE.match(folder_name):
        errors.append(f"{skill_dir}: tên thư mục không phải kebab-case")

    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        errors.append(f"{skill_dir}: thiếu tệp bắt buộc SKILL.md")
        return None

    text = skill_md.read_text(encoding="utf-8")
    fm_match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not fm_match:
        errors.append(f"{skill_md}: thiếu hoặc sai định dạng YAML frontmatter")
        return None

    fm = fm_match.group(1)
    name_match = re.search(r"^name:\s*(\S+)\s*$", fm, re.MULTILINE)
    desc_match = re.search(r"^description:\s*(.+)$", fm, re.MULTILINE)

    if not name_match:
        errors.append(f"{skill_md}: thiếu trường 'name' trong frontmatter")
    elif name_match.group(1) != folder_name:
        errors.append(
            f"{skill_md}: name='{name_match.group(1)}' không khớp tên thư mục '{folder_name}'"
        )

    if not desc_match:
        errors.append(f"{skill_md}: thiếu trường 'description' trong frontmatter")

    # Kiểm tra toàn bộ liên kết tương đối trong SKILL.md và references/*.md
    md_files = [skill_md]
    refs_dir = skill_dir / "references"
    if refs_dir.is_dir():
        md_files.extend(sorted(refs_dir.glob("*.md")))

    for md in md_files:
        content = md.read_text(encoding="utf-8")
        if SECRET_RE.search(content):
            errors.append(f"{md}: phát hiện chuỗi nghi ngờ bí mật/token")
        for rel in re.findall(r"\[[^\]]+\]\((\.\.?/[^)]+)\)", content):
            target = (md.parent / rel).resolve()
            if not target.exists():
                errors.append(f"{md}: liên kết tương đối không tồn tại -> {rel}")

    # Kiểm tra cú pháp các script trong scripts/
    scripts_dir = skill_dir / "scripts"
    if scripts_dir.is_dir():
        for script_file in sorted(scripts_dir.iterdir()):
            if not script_file.is_file():
                continue
            src = script_file.read_text(encoding="utf-8", errors="replace")
            if SECRET_RE.search(src):
                errors.append(f"{script_file}: phát hiện chuỗi nghi ngờ bí mật/token")
            if script_file.suffix == ".py":
                try:
                    compile(src, str(script_file), "exec")
                except SyntaxError as exc:
                    errors.append(f"{script_file}: lỗi cú pháp Python ({exc})")
            elif script_file.suffix == ".sh":
                res = subprocess.run(
                    ["bash", "-n", str(script_file)], capture_output=True, text=True
                )
                if res.returncode != 0:
                    errors.append(f"{script_file}: lỗi cú pháp Bash ({res.stderr.strip()})")

    # Kiểm tra không có tệp rác __pycache__ / *.pyc
    junk = list(skill_dir.rglob("__pycache__")) + list(skill_dir.rglob("*.pyc"))
    if junk:
        errors.append(f"{skill_dir}: phát hiện tệp rác Python ({len(junk)} mục)")

    return folder_name


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    skills_root = repo_root / "skills"
    errors: list[str] = []

    if not skills_root.is_dir():
        print(f"[FAIL] Không tìm thấy thư mục: {skills_root}", file=sys.stderr)
        return 1

    # 1. Kiểm tra đủ 4 phân vùng chung/riêng và không có skill trôi nổi trực tiếp dưới skills/
    for bucket in BUCKETS:
        if not (skills_root / bucket).is_dir():
            errors.append(f"Thiếu thư mục phân vùng bắt buộc: skills/{bucket}/")

    for item in sorted(skills_root.iterdir()):
        if item.is_dir() and item.name not in BUCKETS:
            errors.append(
                f"Thư mục skill đặt sai chỗ: skills/{item.name}/ "
                f"(phải đặt trong skills/shared/ hoặc skills/<ai>/)"
            )

    # 2. Kiểm tra .agents/skills.json
    skills_json = repo_root / ".agents/skills.json"
    if not skills_json.is_file():
        errors.append("Thiếu tệp .agents/skills.json")
    else:
        try:
            cfg = json.loads(skills_json.read_text(encoding="utf-8"))
            entry_paths = [e.get("path") for e in cfg.get("entries", []) if isinstance(e, dict)]
            for req in ("skills/shared", "skills/antigravity"):
                if req not in entry_paths:
                    errors.append(f".agents/skills.json thiếu đường dẫn '{req}'")
            for forbidden in ("skills/codex", "skills/claude"):
                if forbidden in entry_paths:
                    errors.append(
                        f".agents/skills.json không nên nạp trực tiếp '{forbidden}' vào Antigravity"
                    )
        except json.JSONDecodeError as exc:
            errors.append(f".agents/skills.json lỗi cú pháp JSON: {exc}")

    # 3. Kiểm tra từng skill và chống trùng tên giữa shared/ và từng phân vùng riêng
    bucket_skills: dict[str, list[str]] = {b: [] for b in BUCKETS}
    for bucket in BUCKETS:
        bdir = skills_root / bucket
        if not bdir.is_dir():
            continue
        for child in sorted(bdir.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            name = validate_skill(child, errors)
            if name:
                bucket_skills[bucket].append(name)

    shared_set = set(bucket_skills["shared"])
    for ai in ("antigravity", "codex", "claude"):
        overlap = shared_set & set(bucket_skills[ai])
        for dup in sorted(overlap):
            errors.append(f"Trùng tên skill '{dup}' giữa skills/shared/ và skills/{ai}/")

    # 4. In kết quả
    total = sum(len(v) for v in bucket_skills.values())
    for bucket in BUCKETS:
        names = ", ".join(bucket_skills[bucket]) if bucket_skills[bucket] else "(trống)"
        print(f"[{bucket:11}] {len(bucket_skills[bucket])} skill: {names}")

    if errors:
        print("\n=== LỖI PHÁT HIỆN ===", file=sys.stderr)
        for err in errors:
            print(f"[FAIL] {err}", file=sys.stderr)
        print(f"\nTỔNG KẾT: FAIL ({len(errors)} lỗi)", file=sys.stderr)
        return 1

    print(f"\nTỔNG KẾT: PASS ({total} skill hợp lệ, 0 lỗi)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
