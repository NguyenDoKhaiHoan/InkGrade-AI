# Audit hệ thống InkGrade AI

Mốc Git trước refactor là `6736a80` trên `integration/cv-frontend`. Workspace sạch lúc bắt đầu. Nhánh triển khai là `feature/conversational-assessment`. Cấu hình CV đang chạy được lấy từ manifest local ở thư mục cha của repo. Trọng số nằm ngoài Git.

| Thành phần | Hiện trạng trước refactor | Phép kiểm |
| --- | --- | --- |
| React, TypeScript, Tailwind, Vite | Router bảo vệ các màn giáo viên, hai chế độ API thật và mock phát triển | Kiểm tra `AppRoutes`, `AppLayout`, `services/http` và test Playwright cũ |
| FastAPI, SQLAlchemy, Alembic | Phiên Bearer có hạn, danh mục theo giáo viên, bài nộp/điểm có lịch sử xác nhận | Backend baseline 43 test qua |
| SQLite và PostgreSQL | SQLite mặc định khi khởi động local. Docker Compose định nghĩa PostgreSQL theo cấu hình môi trường | Kiểm tra model, Alembic và `docker-compose.yml`. PostgreSQL chưa được chạy trong đợt này |
| CV Ink Annotator | `ReleaseService` chạy độc lập với Streamlit. Có YOLO, PaddleOCR, TrOCR, free-form, registration và direct-mark | Hai nhóm hồi quy trong repo cha. Lỗi import khi dùng `--import-mode=importlib` được tái hiện ở baseline. Lệnh chuẩn với `PYTHONPATH` của workspace cha thu thập và chạy 226 test |
| NLP | So khớp đáp án, normalize, rubric, phát hiện chỉ dẫn bất thường và bộ chấm cục bộ | 14 test NLP baseline qua |
| Hội thoại | Chưa có lưu lịch sử, context tài liệu, kho rubric hội thoại và provider OpenAI | Kiểm tra ORM, route và thư mục provider |

Các tài liệu nghiên cứu tìm thấy ở workspace cha gồm `BENCHMARK_V2.md`, `ORACLE_EVALUATION.md`, `MARK_MODEL_COMPARISON.md`, `ANSWER_MAPPING_V2_REPORT.md`, `EXPERIMENT_D_REPORT.md`, `LAYOUT_PARSER_V2_REPORT.md`, `CV_INTEGRATION_PLAN.md` và `CHECKPOINT_MANIFEST.json`. Chúng ghi các phép đo lịch sử với tập dữ liệu và điều kiện khác nhau. `BENCHMARK_V2.md` dùng 100 crop CVL cố định để so TrOCR base/small. Báo cáo layout và Oracle phân biệt thông tin có sẵn trong phép đo đối chứng với kết quả có thể thu được từ ảnh thật. Đợt refactor không tái huấn luyện CV, thay ngưỡng hoặc đưa Oracle vào inference.

Điểm vào thực tế là `app.main:app`, `frontend/src/main.tsx`, `ink_annotator.cv_release.ReleaseService` và adapter `backend/app/integrations/nlp/scoring.py`. Chế độ local có thể chạy đồng thời FastAPI và Vite qua `python -m scripts.dev`. [Hướng dẫn chạy](DEMO_GUIDE.md)
