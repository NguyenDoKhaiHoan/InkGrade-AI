# Ink Annotator

Ink Annotator xử lý ảnh và PDF bài làm. Luồng tích hợp gọi `ink_annotator.cv_release.ReleaseService` từ FastAPI và hiển thị kết quả trên trang **Nhận diện** của React. Gói Python bao gồm hợp đồng kết quả, CLI và giao diện Streamlit để kiểm tra pipeline cục bộ.

## Khởi động trên máy có mô hình

Từ `backend/`, dùng Python 3.11 và chạy trong môi trường ảo đã kích hoạt. Nếu dùng môi trường CV hiện có trên máy Etest, thay `python` bằng đường dẫn Python của môi trường đó. Chọn manifest phát hành cùng bộ checkpoint, chẳng hạn `../CV_RELEASE_MANIFEST.json` tính từ gốc repo khi repo được clone bên trong Etest. Backend đọc đường dẫn từ biến môi trường của tiến trình.

```powershell
python -m pip install -r requirements-cv.txt
$env:INKGRADE_CV_MANIFEST = 'C:/duong-dan/CV_RELEASE_MANIFEST.json'
$env:INKGRADE_CV_WORK_DIR = 'uploads/cv-work'
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Dùng đường dẫn tuyệt đối cho checkpoint, cấu hình mô hình và danh sách tệp trong manifest. Để cấu hình máy mới, sao chép [manifest mẫu](configs/cv-release-manifest.example.json) và [YAML mẫu](configs/exam-inference.example.yaml) ra thư mục cục bộ. Cập nhật các đường dẫn `C:/inkgrade-models` để trỏ đến bộ mô hình đã được cấp quyền và YAML của máy. Điền SHA-256 viết thường của YAML cuối cùng vào `written.config_sha256`. Pipeline kiểm tra SHA-256 của tệp mô hình theo manifest. Checkpoint và bài làm mẫu được cung cấp qua kho nội bộ có quyền truy cập.

Mở terminal thứ hai tại `frontend/` rồi chạy `npm ci` và `npm run dev -- --host 127.0.0.1`. Chọn **Dùng tài khoản thử**, đăng nhập, mở **Nhận diện**, tải tệp bài làm và thêm đề gốc nếu có. Bấm **Nhận diện** để gửi hai ô tệp tới FastAPI.

API này phục vụ kiểm tra cục bộ. Tài khoản thử trên React chạy ở chế độ demo. Giữ cả hai máy chủ trên `127.0.0.1` khi dùng luồng này. Kết quả OCR cần giáo viên đối chiếu và luôn có `grading_eligible: false`.

## Hợp đồng HTTP

Giao diện gửi `multipart/form-data` tới `POST /api/cv/jobs`. Backend trả HTTP 202 cùng `job_id` ngay sau khi tiếp nhận tệp. Gọi `GET /api/cv/jobs/{job_id}` để xem trạng thái `queued`, `processing`, `completed` hoặc `failed`, cùng `processed_pages` và `total_pages`. Trạng thái `completed` có `result` và `previews`. Lượt xử lý và kết quả được giữ tạm trong tiến trình Backend cục bộ. Endpoint `POST /api/cv/recognize` phục vụ các công cụ gọi đồng bộ với cùng định dạng tệp.

Luồng giáo viên gửi một hoặc nhiều trường `submission` theo thứ tự trang và tối đa một tệp `original` tùy chọn. Cả hai ô chấp nhận PDF, PNG và JPEG. Backend chọn cách nhận diện trên từng trang và thử hai phương pháp căn chỉnh trước khi chuyển sang đọc trực tiếp từ bài làm. Tọa độ từ đề gốc được sử dụng sau khi phép căn chỉnh vượt qua kiểm tra hình học và độ khớp nét in. Với bài viết tay, Backend đối chiếu số câu đọc được với số câu duy nhất trích từ đề gốc. Kết quả vẫn hiển thị chữ đọc được khi chưa khớp số câu. Tệp hỏng được đánh dấu riêng để người dùng xem các trang còn lại.

Khi nhận ra một đề viết đoạn trên giấy kẻ chấm, OCR tách từng dòng theo đường kẻ và trình bày chung trong một bản chép bài viết. Các dòng độ tin cậy thấp được đánh dấu để đối chiếu trên ảnh. Dòng mà mô hình đọc quá thiếu chắc chắn được giữ chỗ trong bản chép để giáo viên kiểm tra đúng vị trí.

Có thể đặt `INKGRADE_CV_WRITING_MODEL_DIR` thành đường dẫn thư mục mô hình PaddleOCR nhận dạng chữ đã giải nén, có `inference.yml` và các tệp inference đi kèm. Backend dùng mô hình này cho dòng chữ trong bản chép bài viết trên giấy kẻ chấm. `raw_prediction.ocr_model` ghi mô hình đã tạo bản chép để tiện đối chiếu. Nếu mô hình riêng gặp lỗi, OCR chạy tiếp với mô hình trong manifest.

Trên mẫu `ewcce-5.png`, `PP-OCRv6_medium_rec` cho bản chép gần ảnh hơn mô hình tiếng Anh mobile của release. Có thể tải gói inference, giải nén bên ngoài Git và đặt `INKGRADE_CV_WRITING_MODEL_DIR` trước khi khởi động Backend. [Mô hình nhận dạng chữ của PaddleX](https://paddlepaddle.github.io/PaddleX/latest/en/module_usage/tutorials/ocr_modules/text_recognition.html)

API cũng tiếp nhận dữ liệu bộ đề có cấu trúc qua trường văn bản `exam` (JSON, tối đa 1 MiB) gửi kèm `submission`. Trường `exam` chứa `id`, `title` và `questions`. Mỗi câu có `id`, `number` và `text`, trong đó `number` là số nguyên từ 1 đến 999. Mã câu và số thứ tự phải duy nhất trong bộ đề.

Các công cụ xử lý tài liệu theo mẫu có thể dùng cùng endpoint với các trường sau.

| Trường | Nội dung |
| --- | --- |
| `exam_id` | Mã đề, tối đa 120 ký tự. |
| `document_type` | `template_based_multiple_choice`, `template_based_written_answers`, `free_form_handwritten_answers` hoặc `template_free_multiple_choice`. |
| `submission` | Một hoặc nhiều trường cùng tên, mỗi trường là PDF, PNG hoặc JPEG theo thứ tự trang. Tổng cộng tối đa 8 trang. |
| `original` | Đề gốc PDF, PNG hoặc JPEG. Chế độ viết tự do chấp nhận thêm TXT khi tải cùng danh sách câu. |
| `metadata` | Tệp JSON định nghĩa mẫu hoặc danh sách câu, tối đa 1 MiB. |
| `reference` | Ảnh PNG hoặc JPEG tham chiếu cho bài viết theo mẫu. |

Mỗi tệp tài liệu tối đa 24 MiB và tổng multipart tối đa 96 MiB. Phản hồi gồm `result` theo [schema CV release](ink_annotator/contracts/cv-release-result.schema.json) cùng `previews` chứa số trang và bản xem trước JPEG dạng base64. `blocked` và `review_required` là trạng thái kết quả CV. HTTP 422 báo lỗi trường nhập, 413 báo vượt giới hạn dung lượng, 429 báo worker đang bận và 503 báo CV thiếu cấu hình hoặc phụ thuộc.

Chạy CLI trong `computer-vision/annotation-tool/` bằng `python -m scripts.run_cv_release --help`. Chạy demo Streamlit trong cùng thư mục bằng `python -m streamlit run cv_demo.py`.
