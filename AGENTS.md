# Quy tắc dự án: Kho Skill Đa AI (Chung & Riêng)

## 1. Mục đích và phạm vi

- Dự án này **chỉ** dùng để thiết kế, xây dựng, kiểm thử và bảo trì các **skill** phục vụ nâng cấp năng lực cho các AI agent của Owner (Antigravity, Codex, Claude Code...), theo nguyên tắc **tách bạch rạch ròi giữa dùng chung và dùng riêng từng AI**.
- Không bổ sung mã ứng dụng, thư viện hay công cụ không liên quan đến việc phát triển và quản trị skill.
- Không tự ý chạy đồng bộ cài đặt ra phạm vi toàn cục (`~/.gemini/config/skills/`, `~/.codex/skills/`, `~/.claude/skills/`) khi chưa có xác nhận rõ ràng của Owner.

## 2. Cấu trúc thư mục chuẩn (Tách bạch Chung vs Riêng)

```text
.
├── AGENTS.md                       # Quy tắc riêng của dự án (tự động nạp trong workspace)
├── README.md                       # Hướng dẫn cấu trúc, phân loại và đồng bộ skill
├── .agents/
│   └── skills.json                 # Đăng ký skills/shared và skills/antigravity cho Antigravity trong workspace
├── scripts/
│   ├── validate_skills.py          # Kiểm định tự động toàn kho (frontmatter, trùng tên, liên kết, cú pháp)
│   └── sync_skills.sh              # Đồng bộ an toàn theo từng AI (mặc định dry-run, --apply tạo symlink)
├── skills/
│   ├── shared/                     # Skill DÙNG CHUNG cho tất cả AI (viết trung lập tên công cụ)
│   │   └── <skill-name>/
│   │       ├── SKILL.md            # Bắt buộc: hướng dẫn chính kèm YAML frontmatter
│   │       ├── scripts/            # Tùy chọn: script thực thi (Python/Shell thuần)
│   │       ├── references/         # Tùy chọn: tài liệu chi tiết (nạp theo nhu cầu)
│   │       ├── examples/           # Tùy chọn: ví dụ mẫu
│   │       └── resources/          # Tùy chọn: template hoặc tài nguyên đi kèm
│   ├── antigravity/                # Skill DÙNG RIÊNG cho Antigravity (/swarm, run_workflow, MCP app...)
│   ├── codex/                      # Skill DÙNG RIÊNG cho Codex (tính năng/cơ chế đặc thù Codex)
│   └── claude/                     # Skill DÙNG RIÊNG cho Claude Code (tính năng/cơ chế đặc thù Claude)
└── templates/
    └── skill-template/             # Khung mẫu chuẩn để khởi tạo skill mới
        └── SKILL.md
```

## 3. Quy tắc phân loại: `shared/` vs `<ai>/`

- **Đặt vào `skills/shared/` khi:**
  - Skill mô tả quy trình kỹ thuật, tư duy, tối ưu token, kiểm thử, review mã, quản trị Git/dữ liệu... có thể áp dụng trên **mọi AI**.
  - **Yêu cầu bắt buộc với `shared/`:** Viết theo hành vi **trung lập tên công cụ (tool-agnostic)**; không gắn cứng tên tool hay slash command chỉ tồn tại ở 1 AI duy nhất (nếu nêu ví dụ, phải ghi rõ là ví dụ hoặc ghi "nếu nền tảng hỗ trợ"). Script trong `scripts/` dùng Python 3 stdlib hoặc POSIX shell thuần.
- **Đặt vào `skills/antigravity/`, `skills/codex/`, hoặc `skills/claude/` khi:**
  - Skill phụ thuộc trực tiếp vào tính năng, lệnh slash, cấu trúc cấu hình hoặc công cụ đặc thù của riêng nền tảng đó.
- **Cấm trùng tên (`name`)** giữa `skills/shared/` và bất kỳ thư mục `skills/<ai>/` nào để tránh xung đột ưu tiên khi đồng bộ.

## 4. Quy chuẩn viết `SKILL.md`

1. **Định danh (`name`)**:
   - Dùng chữ thường, phân tách bằng dấu gạch ngang (`kebab-case`), ví dụ: `token-efficiency`.
   - Giá trị `name` trong YAML frontmatter **bắt buộc trùng khớp** với tên thư mục `<skill-name>/`.
2. **Mô tả (`description`)**:
   - Viết rõ **skill làm gì**, **khi nào kích hoạt** và (khi cần) **khi nào không dùng**.
   - Cô đọng nhưng đủ từ khóa nhận diện tình huống vì đây là phần luôn nạp sẵn vào ngữ cảnh.
3. **Công bố lũy tiến (Progressive Disclosure)**:
   - Giữ `SKILL.md` ngắn gọn, đưa bảng tra cứu/tài liệu dài vào `references/` và dẫn bằng liên kết tương đối (`./references/...`).
4. **Tính thực thi và kiểm chứng**:
   - Đóng gói chuỗi lệnh lặp lại vào `scripts/` và dẫn bằng liên kết tương đối.
   - Mọi skill có thao tác tạo/sửa phải có mục **Kiểm chứng** rõ ràng.
5. **Tránh dư thừa**:
   - Không lặp lại kiến thức lập trình phổ thông; chỉ viết quy trình chuyên biệt, ràng buộc và cạm bẫy cần tránh.

## 5. Ràng buộc an toàn

- Không hardcode mật khẩu, API key, token hoặc đường dẫn cá nhân đặc thù của máy trong nội dung skill.
- Khi đồng bộ bằng `scripts/sync_skills.sh --apply`, **tuyệt đối không ghi đè thư mục vật lý có sẵn** ở `~/.gemini/config/skills/`, `~/.codex/skills/`, `~/.claude/skills/`; chỉ tạo/cập nhật symlink trỏ về kho này.
- Các tệp mới dùng mã hóa UTF-8.

## 6. Checklist nghiệm thu trước khi bàn giao skill

- [ ] Đặt đúng phân vùng (`skills/shared/` hoặc `skills/<ai>/`), không trùng tên giữa chung và riêng.
- [ ] Chạy `python3 -B scripts/validate_skills.py` đạt `0` lỗi (`PASS`).
- [ ] Nếu có script trong `scripts/` của skill, đã chạy thử thực tế các kịch bản thuận và nghịch.
- [ ] Chạy `bash scripts/sync_skills.sh` (chế độ dry-run) xác nhận đúng danh sách ánh xạ cho từng AI.
- [ ] Không phát sinh `__pycache__` hay tệp tạm ngoài ý muốn.
