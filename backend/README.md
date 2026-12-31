# Backend

Một ứng dụng FastAPI dùng chung cho hai Backend Developers. Mỗi tính năng đặt dưới `app/modules/`. Khi có nghiệp vụ, dùng `router.py` cho HTTP, `schemas.py` cho DTO, `service.py` cho quy tắc nghiệp vụ, `repository.py` cho truy vấn, `models.py` cho ORM và `dependencies.py` cho dependency injection. Tạo các lớp và tệp theo nhu cầu thực tế.

| Người phụ trách | Module |
| --- | --- |
| Backend Developer 1 | `auth`, `users`, `students`, `classrooms`, `exams`, `questions`, `answer_keys`, `rubrics`. |
| Backend Developer 2 | `submissions` và tải ảnh, `recognition`, `grading`, `results`, cùng adapter `integrations/computer_vision` và `integrations/nlp`. |

Backend dùng SQLAlchemy và Alembic. Cấu hình ở `backend/.env`. Khi để trống `DATABASE_URL`, dữ liệu nằm trong `backend/inkgrade.db` (SQLite). Tệp này có ảnh bài làm, không đưa lên Git. Để dùng PostgreSQL, điền mật khẩu trong `.env` ở gốc repo, chạy `docker compose up -d postgres`, đặt `DATABASE_URL` trong `backend/.env` theo mẫu và chạy migration trên database mới. Mỗi database có tài khoản riêng.

## Khởi động

Trên Windows, sau khi đã cài `requirements-dev.txt` và chạy `npm ci` trong `frontend`, có thể dùng một lệnh trong thư mục `backend` để chạy cả hai dịch vụ với SQLite.

```powershell
.\.venv\Scripts\python.exe -m scripts.dev
```

Lần đầu nhập email, tên và đặt mật khẩu giáo viên. Mở [giao diện](http://127.0.0.1:5173) để đăng nhập. Dùng Ctrl+C để dừng cả hai dịch vụ. Lệnh này tự chạy migration và bật API thật của frontend.

### Cài đặt hoặc chạy từng dịch vụ

Vào `backend/` từ gốc repo và tạo môi trường ảo với `python -m venv .venv`. Trên PowerShell, chạy `./.venv/Scripts/Activate.ps1`. Trên Linux hoặc macOS, chạy `source .venv/bin/activate`.

```sh
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m scripts.create_teacher teacher@example.com "Giáo viên"
python -m pytest
python -m uvicorn app.main:app --reload
```

Lệnh tạo giáo viên hỏi mật khẩu hai lần và chỉ cần chạy một lần cho mỗi tài khoản. Mở [Swagger UI](http://127.0.0.1:8000/docs) để thử API. Dùng token trả về từ `POST /api/auth/login` để xác thực Bearer. Phiên có hạn 12 giờ và được thu hồi khi đăng xuất. Test nghiệp vụ tạo database SQLite tạm.

Trong `frontend/.env.local`, đặt `VITE_USE_MOCK=false`, `VITE_API_BASE_URL=/api` và `VITE_API_PROXY_TARGET=http://127.0.0.1:8000`. Chạy `npm ci` rồi `npm run dev` trong `frontend/`. Đăng nhập, tạo lớp, thêm học viên, tạo đề có đáp án và tiêu chí, sau đó tải ảnh trong màn Chấm bài.

## Phạm vi bản chạy cục bộ

Để chạy thêm các test CV với dữ liệu mẫu, dùng `python -m pip install -r requirements-test-cv.txt` rồi `python -m pytest`. Bộ test này không cần tải trọng số nhận diện.

- Mỗi giáo viên có danh mục riêng. Câu hỏi, đáp án và phiên bản rubric nằm trong JSON của bộ đề. Không sửa hoặc xóa đề đã có bài nộp. Danh sách API dựa trên [httpApi.ts](../frontend/src/services/httpApi.ts) và [dto.ts](../frontend/src/types/dto.ts).
- Mỗi bài nhận một ảnh JPEG, PNG hoặc WebP tối đa 15 MiB và 25 triệu điểm ảnh. Ảnh được xoay theo EXIF, chuẩn hóa và lưu trong database. Tải ảnh bằng `GET /api/submissions/{id}/image` có Bearer token. Giáo viên chọn học viên thủ công.
- Khi có `INKGRADE_CV_MANIFEST`, backend chạy OCR với danh mục câu hỏi của bộ đề. Giáo viên duyệt các vùng được ghép với câu hỏi và có thể nhập trực tiếp từ ảnh khi cần. Tác vụ chạy trong tiến trình FastAPI. Dừng server giữa lúc xử lý có thể làm bài kẹt ở trạng thái đang xử lý. Khi đó xóa bài chưa xác nhận và tải lại.
- Bài nộp đã lưu dùng cùng bộ chấm NLP với màn Nhận diện. Hệ thống đề xuất điểm theo đáp án và rubric khi giáo viên đã duyệt bản chép. Câu tự luận cần nhận xét nội dung do giáo viên chấm theo tiêu chí. `auto_grade=false` dừng ở bước duyệt chữ. Giáo viên gán học viên và xác nhận đủ điểm trước khi kết quả được lưu. Mở lại bài sẽ gỡ điểm khỏi bảng kết quả. Xóa bài cũng xóa ảnh và lịch sử xác nhận.
- Chỉ dùng cục bộ. Các route thử nghiệm `/api/cv/*` có sẵn chạy độc lập, chưa kiểm tra phiên giáo viên. Chưa triển khai hàng đợi bền vững hoặc tự khôi phục sau khi khởi động lại.

Trang **Nhận diện** gửi tệp đến `POST /api/cv/jobs` và theo dõi tiến độ qua `GET /api/cv/jobs/{job_id}`. `POST /api/cv/recognize` dùng cho công cụ cần chạy đồng bộ. Để bật OCR đầy đủ, dùng môi trường Python 3.11 theo yêu cầu của Ink Annotator, cài thêm `requirements-cv.txt` và cấu hình `INKGRADE_CV_MANIFEST`. [Khởi động CV và thông số endpoint](../computer-vision/annotation-tool/README.md)

### Bật bộ OCR inkgrade-cv-20261228-rc1

Lấy bộ model do nhóm CV cấp quyền. Bản [manifest mẫu](../computer-vision/annotation-tool/configs/cv-release-manifest.example.json) liệt kê 17 tệp, tổng cộng khoảng 2,69 GB. Đặt năm thư mục `handwritten_detection`, `handwritten_ocr`, `printed_detection`, `printed_ocr` và `mcq_classifier` vào `models/inkgrade-cv/` ở gốc repo. Không đưa các tệp này vào Git.

Chạy từ `backend/` trên Windows. Bỏ qua hai lệnh đầu nếu đã cài môi trường CV.

```powershell
py -3.11 -m venv .venv-cv
.\.venv-cv\Scripts\python.exe -m pip install -r requirements-cv.txt -r requirements-dev.txt
.\.venv-cv\Scripts\python.exe -m scripts.prepare_cv --check
.\.venv-cv\Scripts\python.exe -m scripts.prepare_cv
```

Có thể thêm đường dẫn thư mục chứa năm thư mục model vào sau `scripts.prepare_cv`. Lệnh kiểm tra đối chiếu kích thước và SHA-256 với bản phát hành trong Git. Khi đủ tệp hợp lệ, lệnh không có `--check` tạo cấu hình cục bộ ở `models/cv-local/` rồi ghi `INKGRADE_CV_MANIFEST` vào `backend/.env`. Nếu biến cùng tên đã được đặt trong terminal, biến đó có ưu tiên cao hơn. Với phiên bản model khác, dùng manifest tương ứng do nhóm cung cấp.

Sau khi cấu hình xong, khởi động lại backend với `.\.venv-cv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`. Nếu cả frontend và backend đều đang tắt, có thể chạy `.\.venv-cv\Scripts\python.exe -m scripts.dev`. Kiểm tra bằng một ảnh thử ở trang Nhận diện và đợi kết quả OCR.
