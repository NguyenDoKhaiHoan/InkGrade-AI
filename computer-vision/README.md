# Computer Vision

Phụ trách biến ảnh bài kiểm tra thành các vùng văn bản và câu trả lời có thể đối chiếu với đề gốc.

| Vị trí | Phạm vi |
| --- | --- |
| `src/preprocessing`, `src/layout_analysis`, `src/detection` | Chuẩn hóa ảnh, phân tích bố cục và định vị vùng văn bản. |
| `src/classification`, `src/recognition/{printed,handwritten}` | Phân biệt chữ in với chữ viết tay và nhận diện theo từng loại. |
| `src/extraction`, `src/matching` | Tách câu hỏi, câu trả lời và liên kết với bộ đề gốc. |
| `src/pipelines`, `src/utils`, `configs` | Điều phối các bước, tiện ích dùng chung và cấu hình chạy. |
| `training`, `evaluation`, `experiments`, `notebooks` | Nghiên cứu Transformer, huấn luyện, đánh giá và benchmark có thể tái lập. |
| [annotation-tool](annotation-tool/README.md) | Gói Python Ink Annotator, pipeline OCR và tích hợp FastAPI. |

Thống nhất kiểu vùng, hệ tọa độ, chỉ số confidence và định dạng nhập/xuất gán nhãn qua [bản nháp contract](../contracts/README.md). Ghi lại dữ liệu được phép sử dụng, cách chia tập, phiên bản mô hình và cách tính CER/WER khi có benchmark thật. Chỉ thêm phụ thuộc vào `requirements.txt` sau khi chọn pipeline. Khởi tạo thư mục không tải dữ liệu, checkpoint hoặc chạy huấn luyện.
