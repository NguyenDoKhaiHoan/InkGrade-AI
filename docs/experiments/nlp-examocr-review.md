# Kiểm thử nhận diện và chấm bài trên 5 trang ExamOCRBench

## Mẫu và phương pháp

Mẫu lấy từ Task 1 của ExamOCRBench, gồm ảnh bài làm và chú giải chấm điểm công khai. Dùng seed `20261230` để xáo trộn 2.464 chỉ số và lấy 5 trang tiếng Anh đầu tiên có ít nhất 3 đơn vị kèm đáp án chuẩn và điểm đối chiếu. Các ảnh và chú giải đã dùng trong vòng sửa OCR trước bị loại khỏi danh sách lấy mẫu. Đây là ảnh chụp từng trang bài kiểm tra. [ExamOCRBench Task 1 và điều khoản dữ liệu](https://huggingface.co/datasets/jiangxuhao/ExamOCRBench)

1. Tải từng ảnh riêng vào API nhận diện qua cùng proxy mà frontend sử dụng. Đếm ứng viên đáp án hệ thống trả về.
2. Với đáp án có bản chép tham chiếu, ghép ứng viên OCR và đáp án chuẩn theo hộp tọa độ, hoặc theo số câu duy nhất và đúng dạng câu khi chú giải thiếu hộp. Mỗi ứng viên chỉ ghép một lần. Đo tỷ lệ ghép và tỷ lệ bản chép khớp sau chuẩn hóa.
3. Chấm các ứng viên ghép được bằng bản chép OCR và đáp án chuẩn của bộ dữ liệu. So sánh với điểm công bố. Bước ghép sử dụng chú giải để cố định đơn vị chấm trong phép đo.
4. Gửi bản chép đã đối chiếu của nhà phát hành vào cùng API để đo riêng phần chấm. Tính số câu có điểm đề xuất, số câu khớp điểm công bố và số câu cần giáo viên xem lại.

## Kết quả

| Chỉ số dữ liệu | Mã trang | Có bản chép tham chiếu | Ghép OCR | Chép khớp | Chấm từ OCR, khớp / đã chấm | Chấm từ bản chép đối chiếu, khớp / đã chấm |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2115 | `EOB_de2d31659fe481ab` | 0 | 0 | 0 | 0/0 | 0/0 |
| 1664 | `EOB_ab8671fad0586fed` | 13 | 0 | 0 | 0/0 | 12/12 |
| 804 | `EOB_524252e92c27f302` | 9 | 4 | 2 | 4/4 | 9/9 |
| 1326 | `EOB_89d6cdc9729614da` | 13 | 0 | 0 | 0/0 | 11/12 |
| 75 | `EOB_0831e2c64bfca7dd` | 28 | 0 | 0 | 0/0 | 28/28 |
| **Tổng** | | **63** | **4** | **2** | **4/4** | **60/61** |

Backend xử lý xong cả 5 ảnh và trả 8 ứng viên đáp án. Trong 63 đơn vị có bản chép, 4 đơn vị ghép được để chấm và 2 đơn vị có nội dung OCR khớp. Tỷ lệ ghép là 6,3%. Hai lựa chọn có chữ OCR khác nhãn tham chiếu vẫn tình cờ nhận cùng kết quả đúng hoặc sai, nên độ khớp điểm 4/4 chỉ mô tả bốn câu đã chấm.

Khi sử dụng bản chép đã đối chiếu, NLP đề xuất điểm cho 61/63 câu đủ dữ liệu và khớp 60/61 điểm đã đề xuất. Một câu điền từ có cách viết khác đáp án mẫu được bộ dữ liệu chấp nhận, trong khi chế độ điền từ đối chiếu theo danh sách đáp án đã nhập. Hai câu còn lại chuyển giáo viên duyệt. Sáu đơn vị nối hình trên trang 2115 có điểm công bố nhưng thiếu bản chép hoặc dạng câu mà luồng hiện tại hỗ trợ.

Kết quả này chỉ mô tả 5 trang lấy mẫu. Các câu cần suy luận ngữ nghĩa hoặc dùng rubric tự luận vẫn cần giáo viên duyệt khi chưa có dịch vụ chấm ngữ nghĩa. Bộ dữ liệu và bài làm lưu cục bộ.

## Luồng kiểm tra trên giao diện

1. Tải bài làm ở màn **Nhận diện**. Đề gốc vẫn là tệp tùy chọn.
2. Chọn **Qua chấm bài**. Chọn một bộ đề đã có đáp án và rubric, hoặc nhập đáp án trực tiếp. Ghép vùng OCR với từng câu, sửa bản chép và xác nhận đã đối chiếu. Có thể thêm câu bị sót và nhập bài làm từ ảnh.
3. Bấm **Chấm nháp**. Giao diện hiển thị số điểm đã đề xuất, mẫu số của phần đã chấm và số câu cần kiểm tra. Nhập điểm cho các câu cần duyệt hoặc điều chỉnh điểm đã đề xuất.
4. Bấm **Xác nhận điểm** và tải CSV. Việc xác nhận áp dụng cho bản duyệt đang mở, chưa lưu vào sổ điểm lớp.

Có thể chạy lại phần đối chiếu bằng các tệp `selection.json`, `<mã trang>.json` và `<mã trang>-ocr.json` lưu cục bộ:

```powershell
python -m nlp.evaluation.evaluate_examocr D:/InkAnnotator/nlp-integration-evaluation --api http://127.0.0.1:5174/api
```
