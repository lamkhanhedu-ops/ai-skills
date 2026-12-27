# Mẫu Tối Ưu Công Cụ & Terminal (Tool & Shell Patterns)

Tài liệu tham chiếu cho `token-efficiency` (tương thích mọi môi trường macOS/Linux mà không giả định đã cài công cụ ngoài như `rg`). Chỉ nạp khi cần tra cứu mẫu lệnh cụ thể.

## 1. Quy trình 4 công cụ chuẩn (Map → Graph → Slice → Compact Run)

Đặt `SKILL_SCRIPTS` là đường dẫn tới thư mục `scripts/` cạnh `SKILL.md`:

- **Bước 1 — Bản đồ dự án (tôn trọng `.gitignore`, tự gắn cờ tệp nặng `>= 20KB`):**
  ```bash
  python3 "$SKILL_SCRIPTS/project_outline.py" . --max-depth 3 --max-entries 20 --max-lines 100
  ```
- **Bước 2 — Đồ thị phụ thuộc liên tệp & điểm gọi (Python/JS/TS, nhãn `EXTRACTED`/`INFERRED`, cache `/tmp`):**
  ```bash
  # Tìm các tệp trung tâm (god files) của dự án:
  python3 "$SKILL_SCRIPTS/dep_graph.py" . --hubs --top 12
  # Kiểm tra phạm vi ảnh hưởng trước khi sửa 1 tệp:
  python3 "$SKILL_SCRIPTS/dep_graph.py" . --impact src/database.py --depth 2
  # Truy vết đường nối ngắn nhất giữa 2 module:
  python3 "$SKILL_SCRIPTS/dep_graph.py" . --path src/web_server.py src/database.py
  # Tìm nơi định nghĩa (DEFINED) và các điểm gọi (USED) của 1 hàm/class:
  python3 "$SKILL_SCRIPTS/dep_graph.py" . --symbol TenHamHoacClass
  ```
- **Bước 3 — Mục lục ký hiệu & dải dòng cho tệp lớn (tránh đọc trọn tệp > 300 dòng):**
  ```bash
  python3 "$SKILL_SCRIPTS/file_outline.py" path/to/large_file.py
  # Lọc thẳng theo từ khóa hàm/class:
  python3 "$SKILL_SCRIPTS/file_outline.py" path/to/large_file.ts --filter auth
  ```
- **Bước 4 — Chạy build/test/lint chống tràn log (khử ANSI, gom dòng lặp, giữ nguyên exit code):**
  ```bash
  python3 "$SKILL_SCRIPTS/compact_exec.py" --max-lines 80 -- pytest -x --tb=short tests/test_target.py
  ```

## 2. Tìm kiếm mã nguồn không bị lỗi thiếu `rg`

Luôn ưu tiên lệnh chạy chắc chắn ở lượt 1 (không thử `rg` mù nếu chưa biết máy có cài hay không):

- **Dùng `grep` chuẩn POSIX (chạy được trên mọi máy):**
  ```bash
  # Chỉ liệt kê tệp khớp mẫu:
  grep -rIl --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=dist --exclude-dir=build --exclude-dir=.venv --exclude="*.lock" --exclude="*.min.*" "TenSymbol" src/

  # Lấy số dòng + 2 dòng ngữ cảnh (giới hạn 30 dòng kết quả):
  grep -rnI -C 2 --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=dist --exclude-dir=build --exclude-dir=.venv "TenSymbol" src/ | head -n 30
  ```
- **Tự chọn `rg` nếu có, fallback `grep` trong cùng 1 lượt (0 lượt lỗi):**
  ```bash
  if command -v rg >/dev/null 2>&1; then
    rg -n --max-count 5 --glob '!{node_modules,dist,build,.git,*.lock,*.min.*}' "TenSymbol" src/
  else
    grep -rnI --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=dist --exclude-dir=build "TenSymbol" src/ | head -n 30
  fi
  ```

## 3. Giảm nhiễu lệnh Git

| Thay vì chạy (tốn token) | Ưu tiên chạy (gọn, đủ tín hiệu) |
| :--- | :--- |
| `git status` | `git status --short` |
| `git diff` (toàn repo lớn) | `git diff --stat` trước, rồi `git diff -- <đường-dẫn-cụ-thể>` |
| `git log` | `git log -n 10 --oneline` |

## 4. Test Fail-Fast (hẹp trước, rộng sau)

- **Python:** `pytest -x --tb=short path/to/test_file.py`
- **JS/TS:** `npx jest --bail path/to/test.spec.ts` hoặc `npx vitest run --bail=1 path/to/test.ts`
- **Go:** `go test -failfast -run TestTenHam ./pkg/...`
- **Rust:** `cargo test ten_test` (chỉ thêm `-- --nocapture` khi cần debug lỗi cụ thể)

## 5. Ngưỡng quyết định dùng Subagent (khi nền tảng hỗ trợ)

| Tình huống | Nên làm | Lý do |
| :--- | :--- | :--- |
| Tra cứu 1–3 tệp đã biết gần đúng vị trí | Làm trực tiếp | Nhanh hơn, tránh chi phí khởi tạo ngữ cảnh subagent |
| Khảo sát diện rộng (>5 tệp), đối chiếu nhiều module hoặc tìm kiếm mở | Dùng subagent đọc-chỉ | Cô lập nhiễu tìm kiếm khỏi ngữ cảnh chính |
| Yêu cầu đầu ra từ subagent | Chỉ định định dạng ngắn: `file:line` + phát hiện cốt lõi | Tránh subagent trả báo cáo dài làm phình lại phiên chính |
