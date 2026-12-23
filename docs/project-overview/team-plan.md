# Phân công và kế hoạch ba tuần

| Vai trò | Điểm bắt đầu | Đầu ra bàn giao |
| --- | --- | --- |
| Computer Vision Engineer | `computer-vision/` | Kết quả OCR có vùng văn bản, loại chữ, câu trả lời, tham chiếu câu hỏi và độ tin cậy. Tài liệu đánh giá và kế hoạch tích hợp Annotator. |
| NLP Engineer | `nlp/` | Đề xuất điểm theo rubric, nhận xét, kiểm tra đầu ra có cấu trúc và cảnh báo. Giao diện adapter và điều kiện dự phòng đa phương thức. |
| Backend Developer 1 | `backend/app/modules/` | Luồng truy cập giáo viên, học viên, lớp, đề, câu hỏi, đáp án và rubric. Cùng Backend Developer 2 chốt mô hình dữ liệu và migration. |
| Backend Developer 2 | `backend/app/modules/`, `backend/app/integrations/` | Bài nộp, tải ảnh, điều phối nhận diện và chấm, duyệt và xác nhận điểm trong cùng dịch vụ FastAPI. |
| Frontend Developer | `frontend/` | Luồng giáo viên từ đăng nhập đến xác nhận kết quả, gồm trạng thái đang xử lý, lỗi và sửa OCR. |
| Testing Engineer 1 | `testing/e2e/` | Playwright, kiểm thử UI, E2E và hồi quy theo luồng giáo viên. |
| Testing Engineer 2 | `testing/{api,integration,ai,security,performance}/` | Pytest cho API và tích hợp, đánh giá AI, kiểm thử an toàn và kế hoạch đo hiệu năng. |

## Mốc dự kiến

1. **Tuần 1**. Chốt phạm vi, luồng giáo viên, rubric, contract tối thiểu, mẫu tổng hợp và tiêu chí nghiệm thu. Cả hai Backend Developers thống nhất quyền truy cập và mô hình dữ liệu.
2. **Tuần 2**. Nối một luồng hoàn chỉnh trên một đề mẫu. Giáo viên tải bài, duyệt OCR, nhận đề xuất điểm và xác nhận kết quả. Ghi sai lệch và tình huống cần duyệt.
3. **Tuần 3**. Kiểm thử tích hợp và hồi quy, đối chiếu kết quả với giáo viên, xử lý lỗi ưu tiên và chuẩn bị demo.

Trước mỗi lần tích hợp, người sở hữu module cùng nhóm phụ thuộc kiểm tra mẫu payload và cập nhật tài liệu cho những quyết định đã duyệt.
