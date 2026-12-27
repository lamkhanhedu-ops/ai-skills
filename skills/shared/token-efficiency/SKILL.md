---
name: token-efficiency
description: >-
  Tối ưu chi phí token cho các AI agent (Antigravity, Codex, Claude Code...) mà
  vẫn giữ vững hiệu năng, tốc độ và độ chính xác đầu ra. Kích hoạt khi người dùng
  yêu cầu tiết kiệm token, làm việc trên codebase lớn, tệp mã nguồn dài, log build/test
  dài hoặc phiên hội thoại nhiều lượt. Không dùng cho câu hỏi đơn giản 1 lượt,
  và tuyệt đối không dùng để cắt kiểm chứng hay bỏ qua ngữ cảnh bắt buộc.
---

# Token Efficiency (Bản Thực Chiến)

Token đắt nhất ở **số lượt gọi (turns)** và **nhiễu đầu ra công cụ**. Tiết kiệm thật đến từ **giảm lượt thừa, đọc đúng mục tiêu, lọc gọn log và sửa đúng ngay lần đầu**.

- **Khi nào KHÔNG mở thêm tài liệu/script của skill này:** Tác vụ nhỏ 1–2 lượt đã rõ đường dẫn tệp → xử lý trực tiếp để tránh overhead.

## 5 Trụ Cột Thực Thi

1. **Gộp lượt (Batch):** Gọi song song trong 1 lượt mọi thao tác đọc/tìm/sửa độc lập; trong terminal nối bước phụ thuộc bằng `&&` và kiểm tra độc lập bằng `;`.
2. **Bản đồ trước, đọc đoạn sau (Map → Graph → Slice):**
   - Khảo sát dự án lạ bằng [project_outline.py](./scripts/project_outline.py) (tự đọc `.gitignore`, đánh dấu tệp nặng `>= 20KB`).
   - Dò tệp trung tâm (`--hubs`), phạm vi ảnh hưởng trước khi sửa (`--impact`), đường nối 2 module (`--path`) hoặc điểm định nghĩa/gọi (`--symbol`) bằng [dep_graph.py](./scripts/dep_graph.py) (Python/JS/TS, gắn nhãn `EXTRACTED`/`INFERRED`, cache `/tmp`).
   - Trước khi mở tệp dài (`> 300` dòng hoặc gắn cờ nặng), trích mục lục hàm/class + số dòng bằng [file_outline.py](./scripts/file_outline.py), rồi chỉ đọc đúng dải dòng cần thiết.
   - Bỏ qua lockfile (`*.lock`, `package-lock.json`), `dist/`, `build/`, `node_modules/`, file minified trừ khi buộc phải xem.
3. **Chặn tràn log (Output Hygiene):**
   - Bọc lệnh build/test/lint nhiều output qua [compact_exec.py](./scripts/compact_exec.py) (tự bỏ mã màu ANSI, gom dòng lặp, giữ nguyên exit code, khóa tối đa số dòng).
   - Chi tiết mẫu lệnh tìm kiếm POSIX (`grep`/`rg`), Git và fail-fast xem tại [tool-and-shell-patterns.md](./references/tool-and-shell-patterns.md).
4. **Sửa cục bộ & Fail-Fast:**
   - Sửa bằng công cụ patch/chỉnh sửa cục bộ (gộp nhiều vị trí cùng tệp vào 1 lượt), không ghi đè toàn bộ tệp lớn; không refactor/format ngoài phạm vi.
   - Khi compiler/linter/test báo nhiều lỗi, sửa hết các lỗi đã thấy rồi mới chạy lại; chạy test hẹp dừng sớm (fail-fast) trước khi chạy full suite.
5. **Cô lập & Nén ngữ cảnh:**
   - Chỉ dùng subagent đọc-chỉ khi khảo sát diện rộng (`> 5` tệp), yêu cầu trả tóm tắt `file:line` + kết luận; không gọi subagent cho tra cứu 1–3 tệp.
   - Khi hội thoại đã dài qua nhiều pha độc lập, gợi ý nén ngữ cảnh (`/compact` nếu nền tảng hỗ trợ) hoặc bàn giao sang phiên mới.

## Ranh Giới Bảo Toàn Chất Lượng (Không Thương Lượng)

- **Không sửa mù:** Luôn đọc đủ chữ ký hàm, kiểu dữ liệu, cấu hình và điểm gọi liên quan (dùng `dep_graph.py --impact` / `--symbol` khi sửa interface chung) — đọc đúng rẻ hơn debug sai nhiều lần.
- **Không cắt kiểm chứng:** Giữ đủ kiểm thử tương ứng mức rủi ro và chỉ báo đạt khi có kết quả chạy thật.
- **Không nén mất bằng chứng:** Phản hồi ngắn gọn nhưng phải đủ: kết quả, tệp đã đổi, lệnh + kết quả kiểm chứng, giới hạn (nếu có); không dán lặp lại khối mã lớn vừa sửa trừ khi được hỏi.
- Xem chi tiết bẫy "tiết kiệm giả" và ma trận rủi ro tại [quality-guardrails.md](./references/quality-guardrails.md).
