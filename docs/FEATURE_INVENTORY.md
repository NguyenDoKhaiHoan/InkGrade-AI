# Danh mục tính năng

| Nghiệp vụ | Trước refactor | Giao diện hiện tại |
| --- | --- | --- |
| Đăng nhập, đăng xuất | VERIFIED_WORKING | Màn đăng nhập và tài khoản trên thanh điều hướng |
| Lớp, học viên, đề, đáp án, rubric theo câu | VERIFIED_WORKING | Các màn Lớp học, Bộ đề và editor hiện có. Bộ đề có lối mở hội thoại |
| Upload ảnh và PDF, OCR nhiều trang | VERIFIED_WORKING | Nhận diện cũ và Trợ lý. Luồng lưu bài theo lớp vẫn nhận từng ảnh |
| Sửa OCR/ghép câu và duyệt | VERIFIED_WORKING ở màn chấm, PARTIALLY_IMPLEMENTED cho dữ liệu không lưu | Trợ lý có ảnh, vùng, raw OCR và bản chép đã duyệt lưu cùng audit |
| Nhận xét NLP và điểm | VERIFIED_WORKING với đối chiếu cục bộ | Trợ lý cho đối chiếu theo rubric và lưu đánh giá độc lập. Màn Chấm bài lưu điểm chính thức |
| Hội thoại và tài liệu đính kèm | MISSING | Trợ lý, danh sách hội thoại, tìm, đổi tên, lịch sử và ngữ cảnh ảnh |
| OpenAI và bằng chứng | MISSING | Adapter Structured Outputs đã triển khai. BLOCKED khi thiếu key để xác minh API thật |
| Thư viện rubric độc lập, ngân hàng câu hỏi độc lập | MISSING | Rubric phiên bản có trong hội thoại và theo câu trong đề. Danh mục dùng chung liên đề là phần còn lại |
| Kết quả lớp và thống kê bộ đề | VERIFIED_WORKING | Giữ các màn Kết quả và thống kê đề hiện có |
| Khôi phục mật khẩu, đăng ký công khai | MISSING | Tạo tài khoản local bằng script hiện có |
