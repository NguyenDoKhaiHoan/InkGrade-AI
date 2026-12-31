# Khoảng trống tích hợp

- Trước đây, OCR tải nhanh có job trong bộ nhớ và chấm nháp có payload riêng. Hội thoại lưu kết quả, ảnh xem trước và các lần duyệt trong SQLite/PostgreSQL.
- Câu trả lời theo bộ đề chỉ ghép khi có mã đáng tin cậy hoặc khi giáo viên chọn câu. Đoạn văn không có đề in vẫn cần duyệt chữ. Chất lượng nhận chữ biến thiên theo ảnh và kiểu chữ.
- LLM được dùng cho nhận xét theo tiêu chí có bằng chứng. Quy tắc cục bộ tiếp tục xử lý câu khớp đáp án và bỏ trống. Thiếu khóa API hoặc quyền model sẽ được báo trong kết quả phân tích.
- Hàng đợi local tái sử dụng một worker CV. Hủy có hiệu lực ở điểm kiểm tra tiếp theo. Phiên đang chạy có thể cần thử lại sau khi máy chủ khởi động lại.
- Tệp rubric JSON, TXT, DOCX và PDF có chữ dùng để đọc/nghiệm thu. PDF rubric scan chưa có luồng OCR rubric chuyên biệt. Đề và rubric hội thoại chưa có thư viện dùng chung liên đề.
- Bảng kết quả lớp, bộ đề và chấm điểm đã lưu vẫn dùng các màn nghiệp vụ hiện có. Không có staging hoặc cấu hình kiểm thử PostgreSQL trong phiên local này.
