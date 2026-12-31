# Danh mục API

OpenAPI tại `/docs` và `/openapi.json` trên backend đang chạy cung cấp schema Pydantic chính xác. Route nghiệp vụ dùng Bearer của giáo viên và kiểm tra quyền sở hữu tại backend. Các route CV/draft cũ dành cho local và kiểm thử. Hội thoại dùng route riêng có xác thực, cùng gọi các service OCR/NLP hiện có.

| Phương thức và đường dẫn | Dữ liệu chính | Module/UI | Phép kiểm chính |
| --- | --- | --- | --- |
| `POST /api/auth/login`, `POST /api/auth/logout` | Email/mật khẩu → phiên, thu hồi phiên | auth, LoginPage | `test_teacher_api` |
| `GET/POST /api/classrooms`, `PUT/DELETE /api/classrooms/{id}` | Mã lớp và tên | classrooms, ClassesPage | `test_teacher_api` |
| `GET /api/students`, `POST /api/classrooms/{id}/students`, `PATCH/DELETE /api/students/{id}` | Danh sách, đổi tên, xóa học viên | classrooms, ClassesPage | `test_teacher_api` |
| `GET/POST /api/exams`, `PUT/DELETE /api/exams/{id}`, `GET /api/exams/summaries` | Đề, câu hỏi, đáp án, rubric, thống kê | exams, ExamsPage | `test_teacher_api` |
| `GET/POST /api/exams/{id}/submissions`, `GET /api/submissions/{id}/image` | Bài theo đề và ảnh riêng tư, multipart tải ảnh | submissions, Chấm bài | `test_teacher_api` |
| `POST /api/submissions/{id}/{recognize,grade,confirm,reopen}`, `DELETE /api/submissions/{id}` | Xử lý và trạng thái bài đã lưu | submissions, Chấm bài | `test_teacher_api` |
| `PATCH /api/submissions/{id}/questions/{qid}`, `POST .../{regrade,reassign}`, `PUT /api/submissions/{id}/student` | Sửa OCR, chấm lại, gán câu và học viên | submissions, Chấm bài | `test_teacher_api` |
| `GET /api/classrooms/{id}/results` | Điểm đã xác nhận | submissions, ResultsPage | `test_teacher_api` |
| `POST /api/cv/{recognize,jobs}`, `GET /api/cv/jobs/{id}`, các route nguồn ảnh và khoanh vùng | Multipart và kết quả CV review-only | CV, RecognitionPage | `test_cv_recognition` |
| `POST /api/grading/drafts` | Đáp án đã duyệt → đề xuất điểm cục bộ | grading, DraftGradingPanel | `test_grading_drafts` |
| `GET/POST /api/conversations`, `GET/PATCH/DELETE /api/conversations/{id}` | Tìm, lưu, truy xuất hội thoại | conversations, WorkspacePage | `test_conversations` |
| Các route tài liệu, OCR, rubric, đánh giá dưới `/api/conversations/{id}` | Xem [hợp đồng](API_CONTRACT.md) | conversations, WorkspacePage | `test_conversations` và smoke local |
