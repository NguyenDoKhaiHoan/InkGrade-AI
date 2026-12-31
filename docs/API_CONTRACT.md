# Hợp đồng API hội thoại

Mọi route bên dưới dùng Bearer. Tiền tố là `/api/conversations`. Các ID URL chỉ truy được trong phạm vi giáo viên đã đăng nhập.

| Phương thức và đường dẫn tương đối | Request | Kết quả |
| --- | --- | --- |
| `GET /`, `POST /` | Tìm theo `search`, phân trang `offset/limit`. Tạo bằng `title` và tùy chọn `exam_id`, `submission_id` | Tóm tắt hội thoại |
| `GET/PATCH/DELETE /{id}` | Xem, `title` mới hoặc xóa | Hội thoại, tài liệu, OCR, bản duyệt, rubric và lịch sử gần nhất |
| `GET /capabilities`, `GET /analytics` | Phiên giáo viên | Cấu hình dịch vụ và thống kê thật |
| `POST /{id}/files/{role}` | `multipart/form-data`, trường `file`. Vai trò `submission`, `original`, `answer_key`, `rubric` | Tệp đã xác thực định dạng |
| `GET/DELETE /{id}/files/{file_id}`, `GET .../notes` | ID tệp thuộc hội thoại | Tệp gốc, xóa hoặc phần chữ tài liệu tiêu chí |
| `POST /{id}/process` | `mode`, `request_id` | Trạng thái xếp hàng, khóa trùng lần gửi hiện hành |
| `GET /{id}/status`, `GET /{id}/events`, `POST /{id}/cancel` | Phiên và ID hội thoại | Tiến độ, SSE trạng thái, hoặc xác nhận hủy |
| `GET /{id}/pages/{number}`, `POST .../writing-region` | `overlay` hoặc tọa độ chuẩn hóa `left/top/right/bottom` | JPEG hoặc bản đọc riêng theo vùng |
| `POST /{id}/reviews` | `corrections` gồm vùng, dạng câu, trạng thái, bản chép, phương án, `question_id` hoặc `question_number` | Xác nhận nội dung và số câu, giữ riêng raw OCR |
| `POST /{id}/rubrics`, `POST .../rubrics/{candidate_id}/from-exam` | Tiêu chí, đáp án và hướng dẫn, hoặc mã câu của rubric đã lưu | Phiên bản rubric mới có ID cố định |
| `POST/GET /{id}/assessment` | `candidate_id`, `request_id`, `allow_openai` | Phân tích tham khảo và phiên bản rubric |
| `POST /{id}/assessment/review` | `assessment_id`, `points`, `feedback` của giáo viên | Đánh giá độc lập trong hội thoại |
| `POST /{id}/messages` | `content`, tùy chọn `candidate_id` | Trả lời dựa trên context đang có hoặc gửi yêu cầu OCR |

Lỗi nghiệp vụ có `error.code`, `error.message` và `error.retryable`. Payload đầy đủ và mã HTTP cung cấp trong `/docs` của backend local.
