---
name: token-guard-hook
description: >-
  Cưỡng chế tiết kiệm token ở tầng Lifecycle Hook dành riêng cho Antigravity
  (PreToolUse và PreInvocation trong hooks.json). Tự động chặn đọc mù tệp lớn/lockfile,
  chặn lệnh find/ls -R/cat làm tràn ngữ cảnh, tự bọc lệnh build/test qua compact_exec.py
  và nhắc nén ngữ cảnh khi phiên kéo dài. Dùng riêng cho Antigravity; không áp dụng
  cho Codex hoặc Claude Code.
---

# Token Guard Hook (Dành Riêng Cho Antigravity)

Skill này bổ sung lớp **cưỡng chế cứng (hard enforcement)** bằng Lifecycle Hooks của Antigravity (`hooks.json`), khắc phục giới hạn "luật mềm" của `token-efficiency`.

## Cơ chế cưỡng chế 3 lớp

1. **`PreToolUse` trên `read_file` / `view_file` (Chặn đọc mù tệp lớn):**
   - **Chặn (`decision: "deny"`)** khi gọi đọc tệp **không truyền `StartLine`/`EndLine`** đối với lockfile (`package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `bun.lock`, `Cargo.lock`...), tệp minified (`*.min.js`, `*.min.css`, `*.map`), hoặc tệp văn bản lớn (`> 500` dòng hoặc `> 30 KB`).
   - Trả lý do kèm lệnh gợi ý trích mục lục bằng `file_outline.py` rồi đọc đúng dải dòng.
   - **Luôn cho qua:** Khi đã truyền `StartLine`/`EndLine`, hoặc tệp media/nhị phân (`.png`, `.pdf`, `.xlsx`, `.mp4`...).
2. **`PreToolUse` trên `run_command` (Chặn lệnh nổ stdout & tự nén build/test):**
   - **Chặn (`decision: "deny"`)** lệnh `find` không có `-maxdepth` và không có pipe lọc, lệnh `ls -R` không lọc, hoặc `cat` nguyên tệp lớn (`> 40 KB`) / lockfile.
   - **Tự động viết lại (`decision: "allow"` + `overwrite.CommandLine`)** các lệnh chạy test/build đơn lẻ (`pytest`, `python3 -m pytest`, `python3 -m unittest`, `npm test/build/lint`, `npx jest/vitest/tsc`, `go test`, `cargo test/build`...) để bọc qua `compact_exec.py` (giữ nguyên exit code, khử ANSI, nén log gọn tối đa 80 dòng). Không bao giờ bọc lệnh daemon (`IsDaemon: true`) hay chuỗi lệnh ghép phức tạp.
   - **Cửa thoát (Escape hatch):** Thêm tiền tố `TOKEN_GUARD_RAW=1 ` vào đầu lệnh khi thực sự cần xem raw stdout 100%.
3. **`PreInvocation` (Nhắc nén phiên dài có chống lặp):**
   - Chỉ kiểm tra ở đầu lượt (`invocationNum == 0`); khi `initialNumSteps` vượt ngưỡng `80` hoặc `140`, tiêm đúng 1 lời nhắc gọn (lưu trạng thái chống lặp trong `artifactDirectoryPath/scratch/.token_guard_state.json`).

## Cài đặt & Quản lý

Dùng script [install_hook.sh](./scripts/install_hook.sh) (mặc định chạy **DRY-RUN**, không sửa tệp khi chưa truyền `--apply`; tự sao lưu định danh duy nhất và **merge** vào `hooks.json` hiện có mà không ghi đè hook khác):

```bash
# 1. Xem trước kế hoạch cài đặt toàn cục (~/.gemini/config/hooks.json)
bash ./scripts/install_hook.sh

# 2. Áp dụng cài đặt toàn cục (sau khi anh xác nhận)
bash ./scripts/install_hook.sh --apply

# 3. Cài riêng cho 1 workspace (.agents/hooks.json)
bash ./scripts/install_hook.sh --workspace /duong/dan/du-an --apply

# 4. Tạm tắt hoặc gỡ bỏ an toàn
bash ./scripts/install_hook.sh --disable --apply
bash ./scripts/install_hook.sh --uninstall --apply
```

## Tệp thành phần

- [hooks.json](./hooks.json): Định nghĩa hook chuẩn Antigravity (`PreToolUse` + `PreInvocation`).
- [token_guard_hook.py](./scripts/token_guard_hook.py): Bộ xử lý JSON stdin/stdout tuân thủ nghiêm protojson camelCase của Antigravity.
- [install_hook.sh](./scripts/install_hook.sh): Trình cài đặt, tạm tắt và gỡ bỏ an toàn.

## Kiểm chứng

1. Chạy thử [token_guard_hook.py](./scripts/token_guard_hook.py) với payload JSON mẫu (thuận & nghịch) xác nhận đúng `decision` (`allow`, `deny`, `overwrite`) và không có khóa JSON thừa.
2. Chạy `bash ./scripts/install_hook.sh` (dry-run) xác nhận kế hoạch merge hợp lệ.
3. Sau khi cài `--apply`, mở **1 phiên Antigravity mới** để kiểm chứng hook thực sự kích hoạt (vì Antigravity nạp `hooks.json` khi khởi tạo phiên).
