# Cấu hình OpenAI phía backend

Sao chép `backend/.env.example` thành `backend/.env`. Điền khóa của API project vào tệp local hoặc secret manager của môi trường chạy.

```dotenv
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o
OPENAI_TIMEOUT_SECONDS=60
OPENAI_MAX_RETRIES=2
```

Từ thư mục `backend`, chạy `python -m scripts.check_openai` để kiểm tra trực tiếp project, model và Structured Outputs. Lệnh gửi một câu thử tự tạo, không sử dụng dữ liệu học sinh và không in khóa. Mã thoát `0` xác nhận nhận xét và bằng chứng đúng với câu thử, `1` báo lỗi gọi API hoặc kết quả chưa đạt và `2` báo thiếu khóa. Kết quả này xác nhận kết nối và đường phân tích trên một câu thử.

Khởi động lại backend. Workspace hiển thị trạng thái có cấu hình và tên model. Tạo hội thoại với bài thử, duyệt chữ, xác nhận rubric và bật tùy chọn gửi bản chép đã được ẩn thông tin định danh. Kết quả thành công phải ghi `provider=openai`, metadata model và trích dẫn đã được kiểm tra. Các mã `key_missing`, `sdk_missing`, `provider_http_…`, `timeout`, `invalid_criteria` và `ungrounded_evidence` phản ánh từng chặn cụ thể.

Adapter dùng SDK Python, `responses.parse`, `text_format` và `store=False`. Schema không có điểm số. Backend chặn ID ngoài rubric và trích dẫn không xuất hiện trong bản chép gửi đi. `gpt-4o` có Structured Outputs theo tài liệu và đang được đánh dấu deprecated. Thiết lập model được giữ theo yêu cầu. Kiểm tra quyền truy cập của API project trước khi sử dụng. [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) · [GPT‑4o](https://developers.openai.com/api/docs/models/gpt-4o)

Ngày 31/12/2026, `scripts.check_openai` đã gọi thành công API thật và nhận model `gpt-4o-2024-08-06`. Bốn lượt thử tiếp theo dùng bản chép tự tạo đạt 12/12 kết quả tiêu chí dự kiến. Mức khớp trên mẫu tự tạo chỉ kiểm tra đường tích hợp và cách xử lý rubric trong các ca đó.
