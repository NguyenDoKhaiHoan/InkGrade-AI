# Quan hệ module

```mermaid
flowchart LR
  UI[React và HTTP client] --> Auth[FastAPI và kiểm tra phiên]
  Auth --> Catalog[Đề, lớp, bài nộp]
  Auth --> Conversations[Điều phối hội thoại]
  Conversations --> Catalog
  Conversations --> Queue[Hàng đợi OCR dùng chung]
  Queue --> CV[Ink Annotator ReleaseService]
  Conversations --> NLP[Đối chiếu cục bộ và rubric]
  Conversations --> Evidence[Adapter OpenAI có điều kiện]
  Evidence --> Outputs[Validation và kiểm tra trích dẫn]
  Catalog --> DB[(SQLite hoặc PostgreSQL)]
  Conversations --> DB
```

React gửi yêu cầu qua `services/http.ts`. Backend giữ quyền sở hữu theo `teacher_id`. CV trả dữ liệu quan sát. Chat lưu bản chép đã xác nhận riêng và đưa dữ liệu tối thiểu vào adapter phân tích. Service lớp/bài nộp tiếp tục quản lý điểm chính thức.
