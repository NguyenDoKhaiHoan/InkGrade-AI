# Tích hợp NLP và rubric

```mermaid
flowchart LR
  R[Bản OCR đã duyệt] --> V[Phiên bản rubric được xác nhận]
  V --> S[Kiểm tra dữ liệu bài làm]
  S --> D[Điền từ và trắc nghiệm bằng đối chiếu cục bộ]
  S --> E[Câu mở theo bằng chứng]
  E --> O[OpenAI khi cấu hình và giáo viên chọn]
  O --> G[Validate ID tiêu chí và quote nguyên văn]
  D --> T[Giáo viên đánh giá]
  G --> T
  E --> T
```

Giữ `nlp/src` và `grade_reviewed`. Điền từ normalize và đối chiếu các đáp án được chấp nhận. Trắc nghiệm chỉ đối chiếu khi giáo viên xác nhận phương án rõ ràng. Ô trống được xử lý sau xác nhận. Câu chưa xác định, mơ hồ hoặc nhiều lựa chọn cần người duyệt. Với câu mở, workflow giữ rubric, bản chép, bằng chứng và nhận xét mà không ủy quyền quyết định điểm cho mô hình.

Rubric được phiên bản hóa theo vùng bài làm và có tiêu chí, điểm tối đa, mức đạt, bằng chứng cần tìm, đáp án, hướng dẫn giáo viên. Giao diện nhập form, tham chiếu rubric từ đề, và hỗ trợ JSON. TXT, DOCX, PDF có lớp chữ được đưa vào khung đọc để giáo viên nhập và xác nhận tiêu chí.
