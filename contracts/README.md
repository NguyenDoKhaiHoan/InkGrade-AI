# Bản nháp contract

Các JSON trong `examples/` dùng dữ liệu tổng hợp để nhóm CV, NLP, Backend và Frontend trao đổi. Tất cả ví dụ được đánh dấu `"_status": "draft"`. Trường này là chú thích của ví dụ. Cấu trúc mẫu, kiểu dữ liệu, route và quy ước lỗi còn chờ duyệt.

| Đối tượng trong bản nháp | Vị trí minh họa |
| --- | --- |
| Recognition Request | [recognition-request.json](examples/recognition-request.json) |
| Recognition Response | [recognition-response.json](examples/recognition-response.json) |
| Text Region | `regions[]` trong Recognition Response |
| Printed Text, Handwritten Text | `regions[].recognized_text` có `kind` là `printed` hoặc `handwritten` trong Recognition Response |
| Extracted Answer | `extracted_answers[]` trong Recognition Response |
| Question Matching | `question_matches[]` trong Recognition Response |
| Grading Request | [grading-request.json](examples/grading-request.json) |
| Grading Response, Security Warning | [grading-response.json](examples/grading-response.json), cảnh báo trong `security_warnings[]` |
| Error Response | [error-response.json](examples/error-response.json) |

[API](api/README.md) mô tả điểm trao đổi dự kiến. [Schemas](schemas/README.md) ghi các câu hỏi cần chốt trước khi khai báo schema chính thức.
