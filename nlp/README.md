# NLP

Phụ trách phân tích câu trả lời tiếng Anh, đề xuất điểm theo rubric và tạo nhận xét để giáo viên duyệt.

- `question_answering`, `answer_matching`, `semantic_analysis`, `grammar_checking` xử lý ngữ cảnh câu hỏi, đối chiếu đáp án, độ tương đồng ngữ nghĩa, ngữ pháp và chính tả.
- `grading`, `feedback`, `pipelines` phối hợp chấm điểm và tạo nhận xét. `prompts`, `rubrics` lưu phiên bản chỉ dẫn và tiêu chí để truy vết.
- `security` xử lý cảnh báo khi văn bản OCR, câu trả lời hoặc tài liệu có nội dung giống chỉ dẫn. Pipeline tiếp nhận chúng như dữ liệu, ràng buộc đầu ra theo schema và chuyển trường hợp cần xác minh sang giáo viên.
- `providers` là nơi đặt adapter dịch vụ LLM và adapter dự phòng có thể nhận ảnh. Xem [thiết kế tích hợp dự kiến](src/providers/README.md).
- `schemas`, `configs`, `utils`, `evaluation`, `tests` dành cho kiểm tra cấu trúc đầu ra, cấu hình và đánh giá có đối chiếu với điểm do giáo viên xác nhận.

[Bản nháp contract](../contracts/README.md) minh họa dữ liệu vào và ra. Bộ khung chưa có model, SDK LLM hoặc API đang hoạt động.
