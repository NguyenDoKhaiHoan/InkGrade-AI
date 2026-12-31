# Kiến trúc hệ thống

Ứng dụng React dùng cùng dịch vụ phiên và HTTP client cho Trợ lý, Đề, Lớp, Nhận diện, Chấm bài và Kết quả. FastAPI điều phối thao tác có quyền sở hữu. SQLite hoặc PostgreSQL lưu nghiệp vụ và lịch sử. Hàng đợi OCR trong tiến trình tái sử dụng CV ReleaseService. Bộ chấm cục bộ tiếp tục xử lý đáp án đóng; OpenAI chỉ phân tích bằng chứng khi giáo viên bật cho bản chép đã duyệt.

```mermaid
flowchart LR
  T[Giáo viên] --> W[React và luồng chấm bài hiện có]
  W --> A[FastAPI và kiểm tra phiên]
  A --> DB[(Cơ sở dữ liệu)]
  A --> Q[Hàng đợi nhận diện]
  Q --> CV[CV ReleaseService]
  A --> N[NLP cục bộ]
  A --> O[OpenAI Responses API khi được chọn]
```

```mermaid
sequenceDiagram
  actor T as Giáo viên
  participant W as Workspace
  participant A as FastAPI
  participant C as CV Release
  participant D as Database
  participant N as NLP và OpenAI tùy chọn
  T->>W: Tải bài làm và đề gốc
  W->>A: Tạo hội thoại và gửi tệp
  A->>D: Lưu tài liệu có quyền sở hữu
  A-->>W: Chấp nhận lượt OCR
  A->>C: Chạy trong hàng đợi CV
  C->>D: Lưu kết quả qua adapter
  A-->>W: SSE phản ánh tiến độ thật
  T->>W: Xác nhận chữ, loại câu, rubric
  W->>A: Lưu bản duyệt và phiên bản
  A->>N: Chỉ gửi nội dung đã xác nhận
  N-->>A: Đối chiếu hoặc nhận xét tham khảo
  A->>D: Lưu phân tích, giữ riêng điểm chính thức
  T->>W: Ghi đánh giá độc lập
```

```mermaid
stateDiagram-v2
  [*] --> UPLOADED
  UPLOADED --> QUEUED
  QUEUED --> PROCESSING_CV
  PROCESSING_CV --> OCR_REVIEW_REQUIRED
  OCR_REVIEW_REQUIRED --> OCR_VERIFIED
  OCR_VERIFIED --> RUBRIC_REQUIRED
  RUBRIC_REQUIRED --> RUBRIC_VERIFIED
  RUBRIC_VERIFIED --> ANALYZING
  ANALYZING --> ASSESSMENT_READY
  ASSESSMENT_READY --> TEACHER_REVIEW_REQUIRED
  TEACHER_REVIEW_REQUIRED --> COMPLETED
  PROCESSING_CV --> FAILED
  PROCESSING_CV --> CANCELED
  ANALYZING --> FAILED
  ANALYZING --> CANCELED
  FAILED --> QUEUED
  CANCELED --> QUEUED
```

Khi phân tích đã được lưu, `ASSESSMENT_READY` chuyển sang `TEACHER_REVIEW_REQUIRED` trong cùng giao dịch. `COMPLETED` của hội thoại lưu đánh giá độc lập tại workspace. Điểm chính thức vẫn do luồng xác nhận bài nộp quản lý.

```mermaid
flowchart TD
  OCR[Đối chiếu ảnh và raw OCR] --> Verify[Xác nhận nội dung và số câu]
  Verify --> Rubric[Xác nhận phiên bản rubric]
  Rubric --> Evidence[Đọc nhận xét và bằng chứng]
  Evidence --> Teacher[Nhập đánh giá độc lập]
  Teacher --> Chat[Lưu đánh giá trong hội thoại]
  Teacher --> Official[Xác nhận điểm trong luồng Chấm bài nếu có bài nộp]
```
