# Tích hợp Computer Vision

```mermaid
flowchart TD
  Upload[PDF hoặc ảnh từ giáo viên] --> Validate[Giới hạn và kiểm tra tài liệu]
  Validate --> Stage[Raster trang và chuẩn hóa ảnh]
  Stage --> Layout[Nhận dạng bố cục và chữ]
  Layout --> Writing[Tự luận khung, tự do, vở kẻ]
  Layout --> MCQ[Layout V2, crop R0, MobileNetV3, resolver V2]
  Writing --> Raw[JSON cùng raw OCR và vùng ảnh]
  MCQ --> Raw
  Raw --> Review[Duyệt bản chép và phương án]
```

Adapter hội thoại gọi `app.integrations.computer_vision.routes.recognize` rồi lưu raw JSON và ảnh xem trước. Workspace đọc ảnh bằng request có Bearer, xem vùng trả lời bất định, chọn lớp chữ in hoặc ảnh sạch, và hỗ trợ khoanh vùng viết tay trước khi duyệt. Câu đã duyệt có phiên bản sửa riêng.

Chế độ `auto` dùng cùng nhận diện đã tích hợp ở bản trước. `free_form` dùng pipeline bài viết tự do. Chế độ trắc nghiệm có đề gốc điều phối qua nhánh đăng ký raster hiện có. Luồng template dữ liệu kỹ thuật vẫn nằm ở `/api/cv/recognize` khi có metadata do nhóm CV cấp. Các đánh giá Oracle và số liệu benchmark đã công bố được ghi nhận như dữ liệu lịch sử. Không thay checkpoint, crop policy hoặc ngưỡng.

Phiên local dùng `inkgrade-cv-20261228-rc1`. Với bộ kiểm soát đọc hiểu, CV trả ba vùng gồm một vùng có chữ và hai vùng trống. Ảnh vở kẻ không có đề gốc trả một vùng viết gồm 16 dòng. Bộ kiểm soát trắc nghiệm có đề gốc trả tám vùng, gồm năm vùng có lựa chọn rõ, một vùng chọn nhiều, một vùng mơ hồ và một vùng trống. Đây là phép thử đường đi qua backend và workspace trên mẫu được phép dùng. Độ chính xác nhận dạng cần đối chiếu với tập có nhãn riêng. [Nhật ký kiểm thử](E2E_TEST_REPORT.md)
