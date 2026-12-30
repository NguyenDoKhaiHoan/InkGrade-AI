# Thiết kế cơ sở dữ liệu

Xem [mô hình SQLAlchemy](../../backend/app/database/models.py) và [migration Alembic](../../backend/migrations/versions/). Khi chạy tại máy cá nhân, SQLite lưu dữ liệu trong `backend/inkgrade.db`. Với PostgreSQL, cấu hình `DATABASE_URL` theo [hướng dẫn](../../backend/README.md).

Giáo viên sở hữu lớp qua `classrooms.teacher_id`. Học viên và bộ đề cùng tham chiếu lớp. Bộ đề chứa một danh sách JSON gồm câu hỏi, đáp án và phiên bản rubric hiện hành. Khi có bài nộp, đề bị khóa. Mỗi học viên có tối đa một bài cho mỗi đề. Bài chưa ghép học viên có `student_id` rỗng. Ảnh và kết quả nhận diện, chấm, sửa được lưu trong `submissions`. Bảng `confirmations` ghi lại các lần xác nhận và mở lại khi bài còn tồn tại.
