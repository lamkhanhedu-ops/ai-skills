#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Cach dung: bash scripts/sync_skills.sh [--target all|antigravity|codex|claude] [--apply] [--prune]

Che do mac dinh: DRY-RUN (chi kiem tra, KHONG tao hay sua lien ket nao).
  --target <ai>  Chon cong cu AI can dong bo (mac dinh: all).
  --apply        Thuc thi tao/cap nhat symlink an toan vao thu muc skill toan cuc cua AI.
                 KHONG BAO GIO ghi de thu muc vat ly co san (neu trung ten se bao [CONFLICT] va bo qua).
  --prune        Don cac symlink mo coi (khong con ton tai trong kho nay) ma dang tro vao kho nay.

Phan bo skill:
  - antigravity -> ~/.gemini/config/skills/ : skills/shared/* + skills/antigravity/*
  - codex       -> ~/.codex/skills/         : skills/shared/* + skills/codex/*
  - claude      -> ~/.claude/skills/        : skills/shared/* + skills/claude/*
EOF
}

target="all"
apply_mode=false
prune_mode=false

while (($#)); do
  case "$1" in
    --target)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      target="$2"
      shift 2
      ;;
    --apply) apply_mode=true; shift ;;
    --prune) prune_mode=true; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage; exit 2 ;;
  esac
done

case "$target" in
  all|antigravity|codex|claude) ;;
  *) printf '[FAIL] --target khong hop le: %s\n' "$target" >&2; usage; exit 2 ;;
esac

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
repo_root="$(cd "$script_dir/.." && pwd -P)"
skills_root="$repo_root/skills"

# Kiem dinh kho skill truoc khi dong bo
python3 -B "$script_dir/validate_skills.py" >/dev/null || {
  printf '[FAIL] Kho skill chua dat validate_skills.py; dung dong bo.\n' >&2
  exit 1
}

conflicts=0
planned=0
applied=0
pruned=0

sync_one_target() {
  local ai="$1"
  local dest_root="$2"
  local parent_dir
  parent_dir="$(dirname "$dest_root")"

  printf '\n=== %s -> %s ===\n' "$ai" "$dest_root"

  if [[ ! -d "$parent_dir" ]]; then
    printf '[SKIP] Thu muc goc cua %s chua ton tai: %s\n' "$ai" "$parent_dir"
    return 0
  fi

  if [[ ! -d "$dest_root" ]]; then
    if [[ "$apply_mode" == true ]]; then
      mkdir -p "$dest_root"
      printf '[MKDIR] Da tao thu muc: %s\n' "$dest_root"
    else
      printf '[PLAN] Se tao thu muc: %s\n' "$dest_root"
    fi
  fi

  # Thu thap danh sach skill hop le cho AI nay: shared + rieng cua AI
  local expected_names=()
  local bucket skill_dir skill_name dest_link cur_target
  for bucket in "shared" "$ai"; do
    [[ -d "$skills_root/$bucket" ]] || continue
    for skill_dir in "$skills_root/$bucket"/*; do
      [[ -d "$skill_dir" && -f "$skill_dir/SKILL.md" ]] || continue
      skill_name="$(basename "$skill_dir")"
      expected_names+=("$skill_name")
      dest_link="$dest_root/$skill_name"

      if [[ -L "$dest_link" ]]; then
        cur_target="$(readlink "$dest_link")"
        if [[ "$cur_target" == "$skill_dir" ]]; then
          printf '[OK]       %-22s (%s) -> da dong bo\n' "$skill_name" "$bucket"
        elif [[ "$cur_target" == "$skills_root/"* ]]; then
          planned=$((planned + 1))
          if [[ "$apply_mode" == true ]]; then
            ln -sfn "$skill_dir" "$dest_link"
            applied=$((applied + 1))
            printf '[UPDATE]   %-22s (%s) -> %s\n' "$skill_name" "$bucket" "$skill_dir"
          else
            printf '[PLAN]     %-22s (%s) cap nhat symlink -> %s\n' "$skill_name" "$bucket" "$skill_dir"
          fi
        else
          conflicts=$((conflicts + 1))
          printf '[CONFLICT] %-22s dang la symlink tro noi khac (%s); bo qua an toan\n' "$skill_name" "$cur_target"
        fi
      elif [[ -e "$dest_link" ]]; then
        conflicts=$((conflicts + 1))
        printf '[CONFLICT] %-22s dang ton tai thu muc/tep vat ly (%s); khong ghi de\n' "$skill_name" "$dest_link"
      else
        planned=$((planned + 1))
        if [[ "$apply_mode" == true ]]; then
          ln -s "$skill_dir" "$dest_link"
          applied=$((applied + 1))
          printf '[LINK]     %-22s (%s) -> %s\n' "$skill_name" "$bucket" "$skill_dir"
        else
          printf '[PLAN]     %-22s (%s) tao symlink -> %s\n' "$skill_name" "$bucket" "$skill_dir"
        fi
      fi
    done
  done

  # Don symlink mo coi chi khi tro vao kho nay va co --prune
  if [[ "$prune_mode" == true && -d "$dest_root" ]]; then
    local entry entry_name link_target found exp
    for entry in "$dest_root"/*; do
      [[ -L "$entry" ]] || continue
      link_target="$(readlink "$entry")"
      [[ "$link_target" == "$skills_root/"* ]] || continue
      entry_name="$(basename "$entry")"
      found=false
      for exp in "${expected_names[@]:-}"; do
        if [[ "$exp" == "$entry_name" ]]; then
          found=true
          break
        fi
      done
      if [[ "$found" == false ]]; then
        if [[ "$apply_mode" == true ]]; then
          rm "$entry"
          pruned=$((pruned + 1))
          printf '[PRUNE]    %-22s da go symlink mo coi\n' "$entry_name"
        else
          printf '[PLAN]     %-22s se go symlink mo coi (%s)\n' "$entry_name" "$link_target"
        fi
      fi
    done
  fi
}

case "$target" in
  all)
    sync_one_target "antigravity" "$HOME/.gemini/config/skills"
    sync_one_target "codex" "$HOME/.codex/skills"
    sync_one_target "claude" "$HOME/.claude/skills"
    ;;
  antigravity)
    sync_one_target "antigravity" "$HOME/.gemini/config/skills"
    ;;
  codex)
    sync_one_target "codex" "$HOME/.codex/skills"
    ;;
  claude)
    sync_one_target "claude" "$HOME/.claude/skills"
    ;;
esac

printf '\n=== TONG KET ===\n'
if [[ "$apply_mode" == false ]]; then
  printf 'CHE DO DRY-RUN (khong thay doi he thong). Du kien tac dong: %d | Xung dot bo qua: %d\n' "$planned" "$conflicts"
  printf 'Them --apply de thuc thi tao symlink.\n'
else
  printf 'HOAN TAT DONG BO. Da tao/cap nhat: %d | Da go mo coi: %d | Xung dot bo qua: %d\n' "$applied" "$pruned" "$conflicts"
fi
