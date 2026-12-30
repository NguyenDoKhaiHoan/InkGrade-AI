# Thiết kế adapter LLM

Pipeline chấm điểm nhận adapter qua dependency injection. Đề xuất giao diện `generate(request) -> response` với dữ liệu trung lập nhà cung cấp gồm chỉ dẫn tin cậy, dữ liệu bài làm, schema đầu ra và tham chiếu ảnh được phép dùng. Adapter chuyển dữ liệu thành yêu cầu của SDK, áp timeout theo cấu hình và trả kết quả hoặc trạng thái lỗi thống nhất. Pipeline kiểm tra schema, điểm theo rubric và cảnh báo trước khi tạo đề xuất.

Provider được chọn qua cấu hình lúc khởi động. API key đọc từ biến môi trường hoặc nơi quản lý bí mật. Giữ mã SDK và lỗi đặc thù nhà cung cấp trong adapter.

Đề xuất chỉ dùng dự phòng đa phương thức khi OCR không đủ tin cậy và nhóm đã duyệt quyền xử lý ảnh, ngưỡng kích hoạt, chi phí và chính sách lưu dữ liệu. Provider đa phương thức tuân theo cùng giao diện. Luồng chấm thông thường nhận văn bản từ kết quả nhận diện đã được kiểm tra.

Adapter chỉ nhận prompt text-only từ pipeline mặc định. Yêu cầu adapter không được tự thêm hoặc thay đổi ảnh;
`allow_images=false` và `image_refs=[]` là ràng buộc bắt buộc. Nội dung OCR luôn được đánh dấu không tin cậy.
