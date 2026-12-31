# Kiểm tra nhận diện và chấm bài ngày 31/12/2026

## Mẫu và cách đọc kết quả

Chọn 10 ảnh trang kiểm tra tiếng Anh mới trong ExamOCRBench Task 1 bằng seed `4022026`. Mỗi trang có ít nhất ba đơn vị đủ bản chép và điểm đối chứng. Loại các trang đã dùng trong hai đợt kiểm thử trước. Đối chiếu SHA-256 từng ảnh với manifest của nhà phát hành. Đây là ảnh của từng trang, không phải 10 đề hoàn chỉnh. Ảnh, nhãn và kết quả theo vùng chỉ lưu trên máy. [Dữ liệu ExamOCRBench](https://huggingface.co/datasets/jiangxuhao/ExamOCRBench) · [Bài báo ExamOCRBench](https://appen-website.oss-cn-shanghai.aliyuncs.com/prod/uploads/Exam_OCR_Bench_A_Multi_Task_Benchmark_for_Real_World_Exam_Document_Understanding_and_Automated_Grading_a212fe8cdc.pdf)

- Gửi ảnh bài làm vào API nhận diện thông thường, không gửi nhãn hay đề gốc. Sau khi OCR chạy xong, dùng hộp tọa độ hoặc số câu đủ tin cậy để ghép với nhãn tham chiếu. Đếm riêng câu ghép được, bản chép khớp sau chuẩn hóa và điểm khớp khi dùng nguyên kết quả OCR.
- Gửi bản chép và đáp án do bộ dữ liệu cung cấp vào API chấm nháp để đo riêng phần chấm cục bộ. Điểm đối chứng ở dạng đúng/sai của từng đơn vị, không đo tổng điểm của một bài thi.
- OpenAI chỉ nhận các bản chép tự tạo cho đợt thử rubric. Các bài làm từ bộ dữ liệu được xử lý cục bộ.

## Nhận diện và chấm trực tiếp từ ảnh

Tất cả 10 lượt nhận diện trả kết quả. Tám lượt dùng ảnh gốc, hai lượt dùng ảnh thu nhỏ với cạnh dài 1.700 px và tọa độ nhãn được đổi theo tỷ lệ. Khi một ảnh được thử ở hai kích thước, bảng ưu tiên ảnh gốc. Đây là phép đo theo trang với đề gốc vắng mặt.

| Chỉ số trang | Ảnh | Có bản chép chuẩn | Ghép được OCR | Bản chép khớp | Điểm từ OCR khớp / câu đủ đối chứng |
| ---: | --- | ---: | ---: | ---: | ---: |
| 790 | Gốc | 12 | 1 | 0 | 0/10 |
| 1767 | Gốc | 7 | 0 | 0 | 0/7 |
| 366 | Gốc | 4 | 0 | 0 | 0/5 |
| 880 | Gốc | 6 | 1 | 0 | 0/6 |
| 2099 | Gốc | 16 | 0 | 0 | 0/13 |
| 216 | Gốc | 9 | 0 | 0 | 0/5 |
| 420 | 1.700 px | 8 | 0 | 0 | 0/3 |
| 144 | 1.700 px | 11 | 1 | 0 | 0/9 |
| 2425 | Gốc | 7 | 0 | 0 | 0/7 |
| 641 | Gốc | 7 | 1 | 0 | 1/7 |
| **Tổng** | | **87** | **4** | **0** | **1/72** |

API trả 172 dòng OCR thô nhưng chỉ tạo được 15 vùng ứng viên đáp án. Bốn vùng ghép được với 87 đáp án có bản chép. Không bản chép nào trong bốn vùng đó khớp sau chuẩn hóa. Trong 72 câu đủ dữ liệu đối chứng, hệ thống đề xuất điểm từ OCR cho hai câu. Một câu trùng điểm nhãn dù bản chép khác. Kết quả cho thấy các bố cục trong mẫu này chưa đủ tin cậy để chấm tự động từ ảnh. Bước tách vùng và ghép câu làm mất phần lớn cơ hội chấm trước khi bộ chấm nhận đầu vào.

## Chấm cục bộ sau khi bản chép đã được đối chiếu

| Dạng câu | Đủ đối chứng | Có điểm | Khớp điểm nhãn |
| --- | ---: | ---: | ---: |
| Trắc nghiệm | 25 | 25 | 25 |
| Điền từ | 31 | 31 | 30 |
| Câu trả lời viết | 16 | 15 | 15 |
| **Tổng** | **72** | **71** | **70** |

Ở câu điền từ lệch nhãn, bản chép ghi giờ 8:35 còn đáp án và mô tả chấm của bộ dữ liệu ghi 8:30. Nhãn vẫn cho trọn điểm. Quy tắc chấm cục bộ trả 0, nên ca này cần xác minh lại nhãn trước khi đổi cách chấm. Một câu viết có lỗi chính tả được bộ dữ liệu chấp nhận và hệ thống chuyển giáo viên duyệt. Tập này gồm câu viết ngắn và chưa đo độ đúng khi cho điểm một bài luận dài.

## Phân tích rubric với OpenAI thật

Lệnh `python -m scripts.check_openai` đã xác nhận model trả về là `gpt-4o-2024-08-06`. Chạy bốn lượt với ba tiêu chí mỗi lượt, gồm đủ ý, thiếu giải thích, lạc đề và lặp lại ca đủ ý. Cả 12 kết luận tiêu chí khớp đáp án tự đặt. Tám trích dẫn có mặt nguyên văn trong bản chép. Lượt lặp lại cho cùng kết luận tiêu chí. Thời gian mỗi lượt từ 3,23 đến 11,17 giây trong đợt này. Kết quả chỉ đo nhận xét theo rubric trên các ca tự tạo. Giáo viên vẫn nhập và xác nhận điểm.

Sau khi khởi động lại backend, Playwright xác nhận Trợ lý hiển thị trạng thái OpenAI đã cấu hình. Hội thoại kiểm tra đọc hiểu chạy OCR trên mẫu đối chứng, xác nhận bản chép tự tạo rồi gửi phân tích qua API thật. Backend lưu bằng chứng đã kiểm tra và chuyển hội thoại sang `TEACHER_REVIEW_REQUIRED`. Điểm chính thức vẫn trống.

## Tệp kết quả local

`D:/InkAnnotator/assessment-audit-20261231` chứa CSV từng trang, JSON tổng hợp, kết quả rubric và tập `replay` đã ghép theo các phiên OCR nói trên. Từ gốc repo, chạy lại phần đối chiếu bằng backend đang hoạt động.

```powershell
python -m nlp.evaluation.evaluate_examocr D:/InkAnnotator/assessment-audit-20261231/replay --api http://127.0.0.1:5174/api
```

## Sau khi bổ sung nhận diện chữ trên dòng kẻ

Luồng nhận diện ảnh không có đề gốc bổ sung bước phát hiện dòng điền, tách nét bút khỏi đường kẻ và dùng lại model OCR chữ viết tay. Vùng mới giữ khung ảnh gốc, chưa ghép mã câu và cần giáo viên duyệt. Bộ checkpoint CV và quy tắc tính điểm vẫn dùng cấu hình của vòng trước.

| Chỉ số trên cùng 10 ảnh | Trước | Sau bổ sung vùng dòng kẻ |
| --- | ---: | ---: |
| Ghép được với đáp án có bản chép chuẩn | 4/87 | 14/87 |
| Bản chép khớp sau chuẩn hóa | 0/87 | 9/87 |
| Có điểm khi dùng bản chép OCR | 2/72 | 11/72 |
| Điểm khớp khi dùng bản chép OCR | 1/72 | 10/72 |
| Điểm khớp khi dùng bản chép chuẩn | 70/72 | 70/72 |

Đây là phép chạy lại bước nhận diện dòng kẻ trên cùng ảnh và kết quả CV ban đầu, sau đó gọi API chấm nháp thật với ứng viên đã ghép bằng nhãn đối chứng. Mười ảnh đã dùng để tìm lỗi nên bảng chưa đo khả năng tổng quát trên bộ đề độc lập. OCR vẫn nhận thiếu nhiều vùng, đặc biệt với phương án khoanh hoặc viết chữ trong ngoặc. Điểm trùng nhãn có thể xuất hiện dù OCR chép khác khi cả hai bản chép đều nhận cùng mức điểm.

Trên năm trang từ đợt kiểm thử trước, chưa dùng để kiểm tra thuật toán dòng kẻ trong lần sửa này, phép chạy lại tăng từ 4 lên 5 vùng ghép được, từ 2 lên 3 bản chép khớp và từ 4 lên 5 câu trùng điểm đối chứng trên 63 câu đủ dữ liệu. Các thay đổi đến từ một trang có dòng điền. [Số liệu năm trang trước khi sửa](nlp-examocr-review.md)

Chạy lại từ tệp ảnh qua backend thật trên hai trang 1767 và 641. API nhận diện trả 10 vùng dòng kẻ mới, 8/14 bản chép khớp và 10/14 câu trùng điểm khi đối chiếu qua chính ID vùng OCR của lượt đó. Cả hai lượt đều trả vùng cần duyệt. Bộ hồi quy qua 51 test backend và 226 test CV. Build frontend thành công.

Ảnh đầu vào của phép so sánh được đóng gói local ở `D:/InkAnnotator/assessment-audit-20261231/10-anh-kiem-thu-inkgrade.zip`. Tệp kết quả sau bổ sung nằm ở `worksheet-guides-replay/report.json` trong cùng thư mục.
