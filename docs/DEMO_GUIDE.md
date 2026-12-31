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

1. Đăng nhập. Tạo hội thoại ở Trợ lý hoặc mở từ một bộ đề/bài nộp.
2. Chọn tệp và vai trò. Với bài đọc hiểu hay đoạn văn, gửi bài làm và đề gốc nếu có. Với vở làm bài riêng, thử chế độ tự động. Với phiếu trắc nghiệm có cùng mẫu, gán đề gốc và chọn chế độ trắc nghiệm.
3. Chọn **Nhận diện**, hoặc nhập yêu cầu nhận diện sau khi đính kèm. Xem ảnh sạch, lớp phủ, trang và vùng OCR. Sửa nội dung hoặc số câu, rồi xác nhận bản chép hoặc phương án đã chọn.
4. Xác nhận rubric từ bộ đề hoặc nhập mới. Có thể đọc tệp rubric đính kèm để đối chiếu. Sau đó chọn **Phân tích câu** và duyệt kết quả tham khảo.
5. Nhập đánh giá độc lập trong hội thoại. Để ghi điểm chính thức vào bảng lớp, vào **Chấm bài**, gán học viên và xác nhận điểm.

Khi OpenAI chưa cấu hình, đối chiếu cục bộ vẫn hoạt động và câu mở hiển thị nội dung để giáo viên tự đánh giá.
