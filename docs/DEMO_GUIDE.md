# Demo InkGrade

Từ `backend`, cài phụ thuộc, nâng cấp database và thêm giáo viên local nếu cần. Từ `frontend`, chạy `npm ci` trước lần chạy đầu tiên.

```powershell
python -m pip install -r requirements-dev.txt -r requirements-cv.txt
python -m alembic upgrade head
python -m scripts.create_teacher teacher@example.com "Giáo viên"
python -m scripts.dev
```

`scripts.dev` khởi chạy [frontend](http://127.0.0.1:5173), [backend](http://127.0.0.1:8000/health) và [Swagger](http://127.0.0.1:8000/docs). Đặt `INKGRADE_CV_MANIFEST` trong môi trường hoặc `.env` theo [README backend](../backend/README.md). Dùng manifest và checkpoint hiện có. [Cấu hình OpenAI](OPENAI_INTEGRATION_GUIDE.md).

Phiên demo hiện mở [Trợ lý](http://127.0.0.1:5174/workspace), [backend](http://127.0.0.1:8001/health) và [Swagger](http://127.0.0.1:8001/docs). Chạy lại từ hai terminal riêng khi hai cổng đang rảnh.

```powershell
& 'D:/InkAnnotator/conversation-evidence/start-local.ps1'
```

```powershell
# Trong frontend/
$env:VITE_USE_MOCK='false'
$env:VITE_API_PROXY_TARGET='http://127.0.0.1:8001'
& 'D:/node.exe' node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5174 --strictPort
```

1. Mở **Trợ lý chấm bài** rồi đính kèm ảnh hoặc PDF của một bài làm. Có thể thêm đề gốc. Để ghi điểm vào lớp, mở Trợ lý từ bài nộp đã có trong **Chấm bài**.
2. Với bài tự luận, bật **Chấm tự luận bằng OpenAI**. Trợ lý dùng rubric của bộ đề đã lưu. Với một bài viết tiếng Anh riêng, có thể dùng rubric 10 điểm mặc định hoặc đính kèm một tệp rubric JSON. Có thể nhập đề bài trong **Tùy chọn chấm** khi ảnh chỉ có bài làm.
3. Nhập `Nhận diện và chấm bài` hoặc bấm **Nhận diện và chấm**. Trợ lý đọc ảnh, đề xuất điểm từng câu và lưu căn cứ chấm. Có thể hỏi `Giải thích điểm câu 1` để xem căn cứ trong hội thoại.
4. Đối chiếu các vùng OCR được đánh dấu. Nếu cần sửa chữ hoặc ghép lại số câu, lưu bản chép đã sửa rồi bấm **Chấm bài** để cập nhật điểm đề xuất.
5. Bấm **Xác nhận điểm đề xuất** để lưu vào hội thoại, hoặc **Xác nhận và lưu điểm lớp** từ bài nộp đã liên kết. Chọn học viên nếu bài nộp chưa được gán.

Đối chiếu câu điền từ theo đáp án đã lưu chạy cục bộ. Câu tự luận cần OpenAI để tạo điểm đề xuất, cùng với đề bài và rubric phù hợp.

Với bài trắc nghiệm tải trực tiếp vào Trợ lý, mở **Bảng điểm đề xuất → Nhập đáp án trắc nghiệm**. Nhập đáp án theo mẫu `1:A 2:C 3:B/D` và điểm mỗi câu, rồi chọn **Dùng đáp án và chấm**. Bảng hiển thị điểm trên phần đã ghép đúng số câu và đọc được phương án.

Nút **Tải tệp đáp án** đọc sẵn đáp án của một mã đề từ TXT, CSV, JSON, Word hoặc PDF có lớp văn bản. CSV dùng hai cột **Câu** và **Đáp án**. Kiểm tra các đáp án đã đọc và điểm mỗi câu rồi bấm **Dùng đáp án và chấm**.

**Đề xuất đáp án bằng GPT-4o** đọc đề gốc đã đính kèm hoặc văn bản đề gốc được dán vào ô. Kiểm tra và bổ sung đáp án trước khi dùng. Với bài tự luận, mở **Chi tiết từng câu → Bản chép và căn cứ chấm** để xem nhận xét ngữ pháp và gợi ý sửa.
