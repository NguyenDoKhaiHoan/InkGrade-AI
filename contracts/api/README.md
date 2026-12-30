# Điểm trao đổi dự kiến

Backend gửi tham chiếu ảnh và mã đề cho adapter Computer Vision, rồi nhận các vùng văn bản, câu trả lời và liên kết với câu hỏi. Giáo viên có thể sửa kết quả trước khi Backend chuyển câu trả lời, đáp án tham chiếu và rubric đến adapter NLP. Backend nhận điểm đề xuất, nhận xét và cảnh báo để hiển thị ở bước duyệt. Điểm chính thức được xác nhận ở Backend.

Backend hiện phục vụ các route trong [httpApi.ts](../../frontend/src/services/httpApi.ts) với tiền tố `/api` và thêm `GET /api/submissions/{id}/image` để xem ảnh có xác thực. Xem `/docs` khi chạy FastAPI. Màn Chấm bài dùng các tác vụ nền và đọc lại danh sách bài để cập nhật trạng thái. Khi chưa cấu hình OCR, `recognition.manual_entry` là `true`. NLP đang chờ tích hợp. Xem [hướng dẫn backend](../../backend/README.md).
