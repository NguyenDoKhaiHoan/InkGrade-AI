# InkGrade AI

InkGrade AI là dự án hỗ trợ giáo viên chấm bài kiểm tra tiếng Anh viết tay. Hệ thống dự kiến quản lý bộ đề, nhận ảnh bài làm, phân biệt chữ in với chữ viết tay, trích xuất và đối chiếu câu trả lời. AI đề xuất điểm và nhận xét theo rubric. Giáo viên kiểm tra, điều chỉnh và xác nhận điểm cuối cùng.

## Cấu trúc dự án

| Thư mục | Trách nhiệm |
| --- | --- |
| [computer-vision/](computer-vision/README.md) | Xử lý ảnh, OCR, trích xuất và đối chiếu với đề gốc. |
| [nlp/](nlp/README.md) | Phân tích câu trả lời, đề xuất điểm và nhận xét theo rubric, tích hợp LLM. |
| [backend/](backend/README.md) | Một ứng dụng FastAPI cho toàn bộ luồng nghiệp vụ, dự kiến dùng chung PostgreSQL. |
| [frontend/](frontend/README.md) | Ứng dụng React dành cho giáo viên. |
| [testing/](testing/README.md) | Playwright, Pytest, kiểm thử tích hợp và đánh giá AI. |
| [contracts/](contracts/README.md) | Các mẫu JSON nháp để nhóm thống nhất cách trao đổi dữ liệu. |
| [datasets/](datasets/README.md), [models/](models/README.md) | Hướng dẫn quản lý dữ liệu và mô hình. |
| [docs/](docs/README.md) | Phạm vi, kiến trúc, quy trình, phân công và quyết định đang chờ. |
| [deployment/](deployment/README.md), scripts/ | Hạ tầng phát triển và vị trí dành cho script dùng chung. |

Cây thư mục đầy đủ và hướng dẫn kiểm kê nằm trong [bản mô tả bộ khung](docs/project-overview/repository-layout.md).

## Chạy bộ khung

**Backend** dùng Python 3.11. Chạy trong `backend/`, với môi trường ảo đã được kích hoạt theo [hướng dẫn backend](backend/README.md).

```sh
python -m pip install -r requirements-dev.txt
python -m pytest
python -m uvicorn app.main:app --reload
```

Mở `http://127.0.0.1:8000/health` để kiểm tra ứng dụng hoặc `http://127.0.0.1:8000/docs` để xem OpenAPI sinh từ các route đã có.

**Frontend** dùng Node.js 22.12+ trên nhánh 22 LTS. Chạy trong `frontend/`.

```sh
npm ci
npm run dev
```

Mở `http://localhost:5173` để xem trang khởi động. Xem [hướng dẫn kiểm thử](testing/README.md) để chạy smoke test Chromium trên bản build.

**PostgreSQL cục bộ** có thể chạy độc lập qua Docker Compose theo [hướng dẫn triển khai](deployment/README.md). Backend hiện chỉ có `GET /health`. Kết nối database, migration, đăng nhập, xử lý ảnh, chấm điểm, giao diện nghiệp vụ và tích hợp Ink Annotator đang chờ triển khai. Hai điểm khởi động chạy độc lập với dữ liệu bài làm và dịch vụ AI.

## Làm việc trong ba tuần

Xem [phân công 7 thành viên và kế hoạch ba tuần](docs/project-overview/team-plan.md), [các quyết định cần thống nhất](docs/decisions/README.md) và [quy trình branch, pull request](CONTRIBUTING.md).

Chỉ commit tài liệu, mã nguồn và mẫu tổng hợp đã duyệt. Đặt dữ liệu bài làm, checkpoint, log nhạy cảm và tệp cấu hình thực trong nơi lưu trữ được kiểm soát. Xem [quy tắc quản lý dữ liệu](datasets/README.md).
