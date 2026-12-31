# Cấu hình OpenAI phía backend

Sao chép `backend/.env.example` thành `backend/.env`. Điền khóa của API project vào tệp local hoặc secret manager của môi trường chạy.

```dotenv
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o
OPENAI_TIMEOUT_SECONDS=60
OPENAI_MAX_RETRIES=2
```

Khởi động lại backend. Workspace hiển thị trạng thái có cấu hình và tên model. Tạo hội thoại với bài thử, duyệt chữ, xác nhận rubric và bật tùy chọn gửi bản chép đã được ẩn thông tin định danh. Kết quả thành công phải ghi `provider=openai`, metadata model và trích dẫn đã được kiểm tra. Các mã `key_missing`, `sdk_missing`, `provider_http_…`, `timeout`, `invalid_criteria` và `ungrounded_evidence` phản ánh từng chặn cụ thể.

Adapter dùng SDK Python, `responses.parse`, `text_format` và `store=False`. Schema không có điểm số. Backend chặn ID ngoài rubric và trích dẫn không xuất hiện trong bản chép gửi đi. `gpt-4o` có Structured Outputs theo tài liệu và đang được đánh dấu deprecated. Thiết lập model được giữ theo yêu cầu. Kiểm tra quyền truy cập của API project trước khi sử dụng. [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) · [GPT‑4o](https://developers.openai.com/api/docs/models/gpt-4o)

Phiên local chưa có khóa OpenAI. Đường gọi thật đang chặn ở bước cấu hình. Kiểm thử schema và chống trích dẫn sai là kiểm thử local, không thay thế smoke test với project đã cấp quyền.
