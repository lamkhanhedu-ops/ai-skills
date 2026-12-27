#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Cach dung: bash scripts/install_hook.sh [--workspace /duong/dan/repo] [--apply] [--disable | --uninstall]

Che do mac dinh: DRY-RUN (chi hien ke hoach, KHONG sua tep hooks.json).
  --workspace <dir>  Cai vao <dir>/.agents/hooks.json thay vi toan cuc (~/.gemini/config/hooks.json).
  --apply            Thuc thi ghi (tu dong tao ban sao luu dinh danh duy nhat neu hooks.json da ton tai,
                     va merge khoa "token-guard" khong ghi de hook khac).
  --disable          Dat "enabled": false cho "token-guard" (dung cung --apply).
  --uninstall        Go bo khoa "token-guard" khoi hooks.json (dung cung --apply).
EOF
}

workspace_dir=""
apply_mode=false
action="install"

while (($#)); do
  case "$1" in
    --workspace)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      workspace_dir="$2"
      shift 2
      ;;
    --apply) apply_mode=true; shift ;;
    --disable) action="disable"; shift ;;
    --uninstall) action="uninstall"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage; exit 2 ;;
  esac
done

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
hook_script="$script_dir/token_guard_hook.py"
[[ -f "$hook_script" ]] || { printf '[FAIL] Khong tim thay: %s\n' "$hook_script" >&2; exit 1; }

if [[ -n "$workspace_dir" ]]; then
  [[ -d "$workspace_dir" ]] || { printf '[FAIL] Khong tim thay workspace: %s\n' "$workspace_dir" >&2; exit 2; }
  target_file="$(cd "$workspace_dir" && pwd -P)/.agents/hooks.json"
  backup_dir="$(cd "$workspace_dir" && pwd -P)/.agents/backups"
else
  target_file="$HOME/.gemini/config/hooks.json"
  backup_dir="$HOME/.gemini/backups"
fi

python3 -B - "$hook_script" "$target_file" "$backup_dir" "$action" "$apply_mode" <<'PY'
import json
import os
import secrets
import shutil
import sys
from datetime import datetime
from pathlib import Path

hook_script = Path(sys.argv[1]).resolve()
target_file = Path(sys.argv[2])
backup_dir = Path(sys.argv[3])
action = sys.argv[4]
apply_mode = sys.argv[5] == "true"

hook_cmd = f"python3 -B {hook_script}"
token_guard_entry = {
    "enabled": action != "disable",
    "PreToolUse": [
        {
            "matcher": "run_command|read_file|view_file",
            "hooks": [
                {
                    "type": "command",
                    "command": hook_cmd,
                    "timeout": 5,
                }
            ],
        }
    ],
    "PreInvocation": [
        {
            "type": "command",
            "command": hook_cmd,
            "timeout": 5,
        }
    ],
}

existing = {}
if target_file.exists():
    try:
        loaded = json.loads(target_file.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            print(f"[FAIL] {target_file} khong phai JSON object hop le.", file=sys.stderr)
            sys.exit(1)
        existing = loaded
    except json.JSONDecodeError as exc:
        print(f"[FAIL] {target_file} loi cu phap JSON: {exc}", file=sys.stderr)
        sys.exit(1)

new_data = dict(existing)
if action == "uninstall":
    if "token-guard" not in new_data:
        print(f"[OK] Khoa 'token-guard' khong ton tai trong {target_file}; khong can thay doi.")
        sys.exit(0)
    del new_data["token-guard"]
elif action == "disable":
    if "token-guard" in new_data and isinstance(new_data["token-guard"], dict):
        updated = dict(new_data["token-guard"])
        updated["enabled"] = False
        new_data["token-guard"] = updated
    else:
        new_data["token-guard"] = token_guard_entry
else:
    new_data["token-guard"] = token_guard_entry

if existing == new_data and target_file.exists():
    print(f"[OK] {target_file} da o trang thai mong muon ({action}); khong can ghi lai.")
    sys.exit(0)

print(f"Tep dich : {target_file}")
print(f"Hanh dong: {action} (hook command: {hook_cmd})")
other_keys = [k for k in new_data.keys() if k != "token-guard"]
print(f"Hook khac duoc bao toan: {other_keys if other_keys else '(khong co)'}")

if not apply_mode:
    print("\nCHE DO DRY-RUN (khong thay doi tep). Them --apply de thuc thi.")
    sys.exit(0)

target_file.parent.mkdir(parents=True, exist_ok=True)
if target_file.exists():
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    rand = secrets.token_hex(4)
    backup_path = backup_dir / f"hooks.json.backup-{ts}-{rand}"
    shutil.copy2(target_file, backup_path)
    print(f"[BKUP] Da sao luu ban cu: {backup_path}")

tmp_file = target_file.with_name(f".hooks.json.tmp.{os.getpid()}")
tmp_file.write_text(json.dumps(new_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
os.replace(tmp_file, target_file)

# Xac minh lai JSON sau ghi
verified = json.loads(target_file.read_text(encoding="utf-8"))
assert verified == new_data, "Xac minh sau ghi khong khop"
print(f"[SYNC] Da cap nhat & xac minh JSON hop le: {target_file}")
PY
