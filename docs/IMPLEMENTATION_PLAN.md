# Kế hoạch triển khai

1. Chạy baseline backend, NLP và CV. Kiểm kê API, artifact, môi trường chạy và tài nguyên đã cấu hình.
2. Thêm migration hội thoại theo hướng bổ sung bảng, kiểm tra quyền sở hữu và lưu raw OCR riêng bản duyệt.
3. Dùng hàng đợi CV sẵn có, kiểm tra trạng thái, hủy và thử lại. Giữ cấu hình CV hiện hành.
4. Đối chiếu đáp án bằng NLP hiện hành. Kiểm tra cấu hình OpenAI, schema và trích dẫn đối với câu mở.
5. Tạo workspace hội thoại có lịch sử, tệp theo vai trò, ảnh/overlay, rubric có phiên bản và điểm giáo viên.
6. Kiểm tra từ giao diện thật, lưu ảnh màn hình, chạy hồi quy và ghi các chặn còn lại trong [báo cáo](FINAL_INTEGRATION_REPORT.md).
