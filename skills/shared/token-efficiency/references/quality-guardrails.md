# Ranh Giới Bảo Toàn Hiệu Năng & Chất Lượng (Quality Guardrails)

Tài liệu tham chiếu cho `token-efficiency`. Xác định rõ những phần **không bao giờ được cắt giảm** để tránh rơi vào bẫy "tiết kiệm giả" (false economy).

## 1. Bốn bẫy "tiết kiệm giả" thường gặp

1. **Sửa mù để đỡ đọc tệp**
   - *Hệ quả:* Bỏ sót ràng buộc kiểu dữ liệu, side-effect hoặc caller khác → sinh lỗi biên dịch/runtime → phải debug thêm 3–5 lượt, tốn gấp 3–5 lần token so với đọc kỹ ngay từ đầu.
   - *Quy tắc:* Luôn đọc đủ định nghĩa hàm, kiểu dữ liệu, cấu hình liên quan và ít nhất các điểm gọi trực tiếp bị ảnh hưởng.

2. **Cắt bớt kiểm chứng để giảm lượt chạy**
   - *Hệ quả:* Lỗi lọt ra ngoài hoặc chức năng chưa thực sự chạy đúng → người dùng phát hiện và yêu cầu sửa lại từ đầu trong ngữ cảnh đã phình lớn.
   - *Quy tắc:* Tối ưu *cách chạy* kiểm chứng (chạy test mục tiêu fail-fast trước, lọc log gọn), tuyệt đối không bỏ qua kiểm chứng.

3. **Rút gọn phản hồi đến mức thiếu bằng chứng**
   - *Hệ quả:* Người dùng phải hỏi lại "đã sửa những file nào?", "test chạy kết quả ra sao?" → tốn thêm lượt hội thoại.
   - *Quy tắc:* Ngắn gọn nhưng luôn đủ 4 ý khi bàn giao: kết quả, tệp thay đổi, bằng chứng kiểm chứng thực tế, giới hạn/rủi ro (nếu có).

4. **Gộp quá tay khi thay đổi phức tạp, rủi ro cao**
   - *Hệ quả:* Nhiều thay đổi chồng chéo cùng lỗi khiến không biết thay đổi nào gây hỏng, mất nhiều lượt để cô lập.
   - *Quy tắc:* Chỉ gộp song song các phần *độc lập*. Với thay đổi kiến trúc/migration/dữ liệu, vẫn tách điểm kiểm tra trung gian theo từng mốc an toàn.

## 2. Ma trận phân bổ ngân sách token theo rủi ro

| Mức độ tác vụ | Ví dụ | Cách tối ưu token | Ranh giới không được bỏ |
| :--- | :--- | :--- | :--- |
| **Thấp** | Trả lời câu hỏi ngắn, sửa bug cục bộ 1 tệp | 1–2 lượt; đọc đúng dải dòng; kiểm chứng mục tiêu | Đọc đúng đoạn code thật, không đoán |
| **Trung bình** | Thêm tính năng nhỏ, sửa bug liên tệp | Gộp song song pha đọc → pha sửa → pha kiểm chứng; test mục tiêu rồi regression | Kiểm tra toàn bộ caller/interface bị ảnh hưởng |
| **Cao / Rủi ro** | Migration DB, bảo mật, thao tác dữ liệu thực, kiến trúc lõi | Lọc nhiễu log, dùng `project_outline.py`, cô lập nghiên cứu bằng subagent | Đọc đầy đủ hợp đồng dữ liệu, sao lưu/an toàn, kiểm chứng thực tế đầy đủ |

## 3. Tiêu chí hiệu năng đầu ra bắt buộc giữ nguyên

Một lượt thực thi chỉ được xem là **tối ưu token thành công** khi đồng thời thỏa mãn:
- **Đúng yêu cầu 100%:** Giải quyết tận gốc vấn đề, không bỏ sót edge case trọng yếu.
- **Đúng phạm vi:** Không phát sinh thay đổi ngoài yêu cầu.
- **Độ tin cậy không suy giảm:** Mọi tuyên bố "hoàn thành/đạt" đều có bằng chứng kiểm chứng thực tế đi kèm.
- **Tốc độ xử lý tốt:** Giảm số lượt trao đổi và thời gian chờ công cụ nhờ gom nhóm hợp lý và fail-fast.
