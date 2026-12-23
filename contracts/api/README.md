# Điểm trao đổi dự kiến

Backend gửi tham chiếu ảnh và mã đề cho adapter Computer Vision, rồi nhận các vùng văn bản, câu trả lời và liên kết với câu hỏi. Giáo viên có thể sửa kết quả trước khi Backend chuyển câu trả lời, đáp án tham chiếu và rubric đến adapter NLP. Backend nhận điểm đề xuất, nhận xét và cảnh báo để hiển thị ở bước duyệt. Điểm chính thức được xác nhận ở Backend.

Chốt thứ tự cập nhật, cách xử lý job đang chạy, phân quyền, route, phiên bản và giao tiếp đồng bộ hay bất đồng bộ trước khi công bố OpenAPI nghiệp vụ. Route hiện có là `GET /health`, được mô tả trong README của Backend.
