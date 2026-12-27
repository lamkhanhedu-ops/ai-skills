# Kho Skill Đa AI (Chung & Riêng)

Dự án chuyên dùng để thiết kế, xây dựng, kiểm thử và bảo trì các **skill** cho nhiều AI agent (Antigravity, Codex, Claude Code...), tách bạch rõ phần **dùng chung** và phần **dùng riêng từng AI**.

## Cấu trúc thư mục

```text
.
├── AGENTS.md                     # Quy tắc riêng của dự án
├── README.md                     # Tài liệu tổng quan và hướng dẫn vận hành
├── .agents/
│   └── skills.json               # Tự động nạp skills/shared + skills/antigravity trong Antigravity
├── scripts/
│   ├── validate_skills.py        # Kiểm định toàn kho skill (frontmatter, trùng tên, link, cú pháp)
│   └── sync_skills.sh            # Đồng bộ symlink an toàn theo từng AI (dry-run mặc định)
├── skills/
│   ├── shared/                   # Dùng chung cho tất cả AI (tool-agnostic)
│   ├── antigravity/              # Dùng riêng cho Antigravity
│   ├── codex/                    # Dùng riêng cho Codex
│   └── claude/                   # Dùng riêng cho Claude Code
└── templates/
    └── skill-template/
        └── SKILL.md              # Khung mẫu chuẩn để khởi tạo skill mới
```

## Quy tắc phân bổ khi đồng bộ

| Công cụ AI | Thư mục đích toàn cục | Nhóm skill được gắn |
| :--- | :--- | :--- |
| **Antigravity** | `~/.gemini/config/skills/` | `skills/shared/*` + `skills/antigravity/*` |
| **Codex** | `~/.codex/skills/` | `skills/shared/*` + `skills/codex/*` |
| **Claude Code** | `~/.claude/skills/` | `skills/shared/*` + `skills/claude/*` |

## Quy trình tạo và kiểm chứng skill mới

1. Chọn đúng phân vùng:
   - Quy trình dùng chung cho mọi AI → `skills/shared/<ten-skill>/` (viết trung lập tên công cụ).
   - Quy trình gắn tính năng đặc thù 1 AI → `skills/<antigravity|codex|claude>/<ten-skill>/`.
2. Sao chép mẫu từ `templates/skill-template/SKILL.md` và cập nhật `name`, `description` (đảm bảo `name` dạng `kebab-case` khớp tên thư mục).
3. Kiểm định toàn kho trước khi bàn giao:
   ```bash
   python3 -B scripts/validate_skills.py
   ```

## Đồng bộ ra toàn cục cho từng AI

Xem trước ánh xạ (không thay đổi tệp nào trên máy):
```bash
bash scripts/sync_skills.sh
```

Áp dụng đồng bộ bằng symlink (chỉ chạy khi Owner xác nhận; không bao giờ ghi đè thư mục vật lý có sẵn):
```bash
bash scripts/sync_skills.sh --apply
```

Tùy chọn giới hạn đúng 1 AI hoặc dọn symlink mồ côi trỏ về kho này:
```bash
bash scripts/sync_skills.sh --target antigravity --apply
bash scripts/sync_skills.sh --apply --prune
```
