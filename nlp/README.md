# NLP

Phụ trách phân tích câu trả lời tiếng Anh, đề xuất điểm theo rubric và tạo nhận xét để giáo viên duyệt.

- `question_answering`, `answer_matching`, `semantic_analysis`, `grammar_checking` xử lý ngữ cảnh câu hỏi, đối chiếu đáp án, độ tương đồng ngữ nghĩa, ngữ pháp và chính tả.
- `grading`, `feedback`, `pipelines` phối hợp chấm điểm và tạo nhận xét. `prompts`, `rubrics` lưu phiên bản chỉ dẫn và tiêu chí để truy vết.
- `security` xử lý cảnh báo khi văn bản OCR, câu trả lời hoặc tài liệu có nội dung giống chỉ dẫn. Pipeline tiếp nhận chúng như dữ liệu, ràng buộc đầu ra theo schema và chuyển trường hợp cần xác minh sang giáo viên.
- `providers` là nơi đặt adapter dịch vụ LLM và adapter dự phòng có thể nhận ảnh. Xem [thiết kế tích hợp dự kiến](src/providers/README.md).
- `schemas`, `configs`, `utils`, `evaluation`, `tests` dành cho kiểm tra cấu trúc đầu ra, cấu hình và đánh giá có đối chiếu với điểm do giáo viên xác nhận.

[Bản nháp contract](../contracts/README.md) minh họa dữ liệu vào và ra. Backend cung cấp `POST /api/grading/drafts` cho màn Nhận diện và chấm bài. Luồng cục bộ đề xuất điểm theo đáp án và chuyển câu tự luận khác đáp án mẫu sang giáo viên duyệt. [Kết quả thử 5 trang](../docs/experiments/nlp-examocr-review.md).

## Answer matching implementation

`nlp/src/answer_matching.py` chuẩn hóa Unicode, so khớp exact, loại stop phrase chỉ khi rubric cho phép,
và dùng embedding/LLM fallback có ngưỡng. `nlp/src/answer_grouping.py` ghép OCR theo `question_id` và vị trí trang.
`nlp/src/pipelines.py` cung cấp `grade_recognition(...)` để tạo kết quả draft cho người duyệt.

## Rubric và an toàn

- Rubric phiên bản lưu trong `nlp/rubrics/` phải qua `nlp/src/rubrics.py::validate_rubric`.
- `nlp/src/prompts.py` tách `TRUSTED RULES` và `UNTRUSTED DATA`; OCR/bài làm không thể thay rubric.
- `nlp/src/security.py` phát hiện prompt injection, yêu cầu đổi điểm/lộ prompt và câu trả lời không liên quan.
- Mọi kết quả LLM đều là draft; điểm phải nằm trong giới hạn rubric và chuyển sang review khi không chắc chắn.
- Luồng mặc định chỉ gửi text. Không gửi ảnh trừ khi chính sách đa phương thức được duyệt; prompt luôn đặt `allow_images=false`.

## Chạy NLP độc lập

Từ thư mục gốc repository:

```powershell
python -m pytest nlp/tests -q
python nlp/evaluation/evaluate_synthetic_grading.py
```

`nlp/src/grading.py::grade_answer(...)` là lõi chấm độc lập, không cần chạy FastAPI hay Frontend.
Đáp án exact được chấm theo tổng rubric; MCQ được chấm 0/đủ điểm khi lựa chọn nhận diện được.
Đáp án tự luận khác đáp án mẫu sẽ được trả `needs_review` nếu chưa có provider đã cấu hình,
không bị mặc định cho 0. Các trường hợp injection cũng bị chặn và chuyển giáo viên duyệt.

Bộ synthetic hiện có 4 ví dụ; kết quả script báo riêng:

- `agreement_rate_on_scored`: độ khớp với điểm giáo viên trên các câu NLP đã tự chấm.
- `coverage`: tỷ lệ câu được chấm tự động, không tính câu chuyển review.
- `review_count`: số câu được abstain/chuyển duyệt.

Đây chỉ là smoke test dữ liệu giả định, chưa chứng nhận chất lượng mô hình. Để đo chất lượng thật,
cần bổ sung tập đáp án đã được giáo viên chấm độc lập, bao gồm biến thể đúng, một phần đúng và sai,
rồi xem đồng thời agreement, coverage và tỷ lệ false-accept.
