# Cấu hình OpenAI phía backend

Sao chép `backend/.env.example` thành `backend/.env`. Điền khóa của API project vào tệp local hoặc secret manager của môi trường chạy.

```dotenv
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o
OPENAI_TIMEOUT_SECONDS=60
OPENAI_MAX_RETRIES=2
```

Từ thư mục `backend`, chạy `python -m scripts.check_openai` để kiểm tra trực tiếp project, model và Structured Outputs. Lệnh gửi một câu thử tự tạo, không sử dụng dữ liệu học sinh và không in khóa. Mã thoát `0` xác nhận nhận xét và bằng chứng đúng với câu thử, `1` báo lỗi gọi API hoặc kết quả chưa đạt và `2` báo thiếu khóa. Kết quả này xác nhận kết nối và đường phân tích trên một câu thử.

Khởi động lại backend. Trợ lý hiển thị trạng thái cấu hình và tên model. Đính kèm một bài thử, chọn rubric và bật **Chấm tự luận bằng OpenAI** để gửi bản chép đã lọc thông tin định danh. Chọn **Nhận diện và chấm** để kiểm tra cả luồng. Kết quả thành công ghi `provider=openai`, metadata model và trích dẫn đã được kiểm tra. Các mã `key_missing`, `sdk_missing`, `provider_http_…`, `timeout`, `invalid_criteria` và `ungrounded_evidence` phản ánh từng chặn cụ thể.

Backend quy đổi kết quả mỗi tiêu chí thành 100%, 50% hoặc 0% điểm tối đa theo các mức có đủ căn cứ, có một phần căn cứ và thiếu căn cứ. Các điểm này được tổng hợp thành đề xuất. Giáo viên đối chiếu vùng OCR được đánh dấu và xác nhận trước khi lưu điểm.

Khi OpenAI báo dự án hết số dư, Trợ lý hiển thị thông báo hết hạn mức và giữ bản chép cùng rubric để chấm lại sau. API trả mã `quota_exhausted`.

Adapter dùng SDK Python, `responses.parse`, `text_format` và `store=False`. Schema không có điểm số. Mô hình dẫn mã dòng OCR và backend tra lại nguyên văn để hiển thị bằng chứng. Backend kiểm tra ID tiêu chí và từ chối bằng chứng không có trong bản chép gửi đi. `gpt-4o` có Structured Outputs theo tài liệu và đang được đánh dấu deprecated. Thiết lập model được giữ theo yêu cầu. Kiểm tra quyền truy cập của API project trước khi sử dụng. [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) · [GPT‑4o](https://developers.openai.com/api/docs/models/gpt-4o)

Ngày 31/12/2026, `scripts.check_openai` đã gọi thành công API thật và nhận model `gpt-4o-2024-08-06`. Bốn lượt thử tiếp theo dùng bản chép tự tạo đạt 12/12 kết quả tiêu chí dự kiến. Mức khớp trên mẫu tự tạo chỉ kiểm tra đường tích hợp và cách xử lý rubric trong các ca đó.
