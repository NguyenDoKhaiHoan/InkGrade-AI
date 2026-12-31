# InkGrade AI

InkGrade AI là trợ lý hội thoại hỗ trợ giáo viên đọc và đánh giá bài kiểm tra tiếng Anh. Giáo viên mở hội thoại, tải đề và bài làm, kiểm tra vùng OCR, xác nhận bản chép và phân tích theo rubric. Điểm chính thức được giáo viên xác nhận ở màn Chấm bài.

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

## Chạy ứng dụng

[Kiến trúc](docs/SYSTEM_ARCHITECTURE.md) · [Demo từng luồng](docs/DEMO_GUIDE.md) · [Cấu hình OpenAI](docs/OPENAI_INTEGRATION_GUIDE.md) · [Báo cáo bàn giao](docs/FINAL_INTEGRATION_REPORT.md)

[Kiểm thử OCR và chấm trên 10 trang có nhãn](docs/experiments/assessment-audit-20261231.md)

**Chạy với dữ liệu thật trên máy cá nhân**. Cài phụ thuộc bằng `npm ci` trong `frontend/` và `python -m pip install -r requirements-dev.txt` trong môi trường ảo ở `backend/`. Sau đó chạy `python -m scripts.dev` từ `backend/`. Lần đầu, đặt tài khoản giáo viên theo hướng dẫn. Lệnh này chạy cả FastAPI và Vite với SQLite. Xem [phạm vi và giới hạn](backend/README.md) về OCR và chấm điểm thủ công.

### Chạy tách riêng để thử giao diện với dữ liệu mẫu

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

Mở `http://localhost:5173`, chọn **Dùng tài khoản thử** rồi **Đăng nhập** để dùng giao diện giáo viên. Xem [hướng dẫn kiểm thử](testing/README.md) để chạy smoke test Chromium trên bản build.

## Nhận diện bài làm bằng CV

Trong mục **Nhận diện**, giáo viên tải bài làm dạng ảnh hoặc PDF và có thể tải thêm đề gốc. Giáo viên đối chiếu bản chép, khoanh vùng chữ cần đọc lại, chấm nháp và tải CSV. Trong mục **Chấm bài**, giáo viên nộp ảnh theo bộ đề, duyệt chữ, gán học viên và xác nhận điểm để lưu vào bảng kết quả. [Cài đặt OCR](computer-vision/annotation-tool/README.md), [luồng chấm và kết quả thử 5 trang](docs/experiments/nlp-examocr-review.md).


