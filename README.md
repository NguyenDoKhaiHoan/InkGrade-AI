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

## Chạy ứng dụng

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

Trong mục **Nhận diện**, giáo viên tải bài làm dưới dạng ảnh hoặc PDF và có thể tải thêm đề gốc. FastAPI trả ảnh đánh dấu vùng, văn bản OCR và ứng viên đáp án để đối chiếu. Chọn **Qua chấm bài** để ghép với bộ đề hoặc nhập đáp án trực tiếp, đối chiếu bản chép và yêu cầu NLP chấm nháp. Giáo viên có thể duyệt điểm và tải CSV. Danh mục lớp và bộ đề hiện dùng dữ liệu demo. [Cài đặt OCR](computer-vision/annotation-tool/README.md), [luồng chấm và kết quả thử 5 trang](docs/experiments/nlp-examocr-review.md).


