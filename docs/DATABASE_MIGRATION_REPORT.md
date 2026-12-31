# Migration cơ sở dữ liệu

Revision `5e217d51b7a0` nối sau `9372522535e6`. Migration nâng cấp bổ sung `conversations`, `conversation_messages` và `conversation_files`. Đề, bài nộp, giáo viên và lịch sử xác nhận đang dùng bảng hiện hành. Xóa hội thoại xóa tài liệu và tin nhắn thuộc hội thoại đó. Các điểm chính thức lưu ở bản ghi bài nộp.

```mermaid
erDiagram
  TEACHER ||--o{ CONVERSATION : owns
  EXAM o|--o{ CONVERSATION : supplies
  SUBMISSION o|--o{ CONVERSATION : contextualizes
  CONVERSATION ||--o{ CONVERSATION_MESSAGE : records
  CONVERSATION ||--o{ CONVERSATION_FILE : contains
  SUBMISSION ||--o{ CONFIRMATION : keeps
```

Trước khi nâng cấp SQLite local đã tạo bản backup bằng SQLite backup API và kiểm tra `PRAGMA integrity_check`. Sau migration backend báo revision mới và tài khoản đã có vẫn đăng nhập được. Khi ổ C thiếu dung lượng ghi, phiên demo chuyển sang bản sao có kiểm tra toàn vẹn ở `D:/InkAnnotator/conversation-evidence/inkgrade-local.db`. Cơ sở dữ liệu trên ổ C được giữ lại. Lệnh nâng cấp từ thư mục `backend` là `python -m alembic upgrade head`. Khi triển khai PostgreSQL, cần chạy migration và kiểm thử riêng cho môi trường đó.
