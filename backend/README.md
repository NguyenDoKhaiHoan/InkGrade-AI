# Backend

Một ứng dụng FastAPI dùng chung cho hai Backend Developers. Mỗi tính năng đặt dưới `app/modules/`. Khi có nghiệp vụ, dùng `router.py` cho HTTP, `schemas.py` cho DTO, `service.py` cho quy tắc nghiệp vụ, `repository.py` cho truy vấn, `models.py` cho ORM và `dependencies.py` cho dependency injection. Tạo các lớp và tệp theo nhu cầu thực tế.

| Người phụ trách | Module |
| --- | --- |
| Backend Developer 1 | `auth`, `users`, `students`, `classrooms`, `exams`, `questions`, `answer_keys`, `rubrics`. |
| Backend Developer 2 | `submissions` và tải ảnh, `recognition`, `grading`, `results`, cùng adapter `integrations/computer_vision` và `integrations/nlp`. |

`core`, `common`, `database`, `migrations` và `workers` là các vị trí phát triển dùng chung. Định hướng dùng Pydantic cho DTO, SQLAlchemy cho ORM và PostgreSQL cho lưu trữ. Nhóm cần chốt schema và trạng thái nghiệp vụ trước khi thêm SQLAlchemy, driver và migration. Các dòng trong `.env.example` dành cho bước tích hợp sau.

## Khởi động

Vào `backend/` từ gốc repo và tạo môi trường ảo với `python -m venv .venv`. Trên PowerShell, chạy `./.venv/Scripts/Activate.ps1`. Trên Linux hoặc macOS, chạy `source .venv/bin/activate`.

```sh
python -m pip install -r requirements-dev.txt
python -m pytest
python -m uvicorn app.main:app --reload
```

`GET /health` trả về `{"status":"ok"}` khi ứng dụng phục vụ HTTP. Kiểm thử không cần kết nối database.

Trang **Nhận diện** gửi tệp đến `POST /api/cv/jobs` và theo dõi tiến độ qua `GET /api/cv/jobs/{job_id}`. `POST /api/cv/recognize` dùng cho công cụ cần chạy đồng bộ. Cấu hình `INKGRADE_CV_MANIFEST` và cài phụ thuộc từ `requirements-cv.txt` để bật OCR. [Khởi động CV và thông số endpoint](../computer-vision/annotation-tool/README.md)
