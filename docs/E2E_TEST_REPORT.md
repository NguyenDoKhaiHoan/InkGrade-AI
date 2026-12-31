# Nhật ký kiểm thử tích hợp

Baseline backend là **43 test** và NLP **14 test**. Bộ CV bên ngoài repo có **226 test** qua với `PYTHONPATH` trỏ workspace cha. Lần chạy với `--import-mode=importlib` tạo 10 lỗi thu thập do các import ngang và import script nghiên cứu. Lệnh chuẩn giữ các test và không cần sửa assertion.

```powershell
# Trong backend
python -m pytest -q
# Trong computer-vision/annotation-tool
$env:PYTHONPATH=(Resolve-Path '../../../').Path
python -m pytest -c pyproject.toml ../../../tests -q
# Trong testing, khi backend và frontend thật đang chạy
$env:INKGRADE_LIVE_BASE_URL='http://127.0.0.1:5174'
npx playwright test workspace.live.spec.ts --workers 1
```

`workspace.live.spec.ts` dùng `INKGRADE_LIVE_CREDENTIALS` trỏ tệp local hai dòng gồm email và mật khẩu. `INKGRADE_LIVE_SAMPLE` là ảnh của bài đọc hiểu và `INKGRADE_LIVE_ORIGINAL` là đề gốc tương ứng. `INKGRADE_LIVE_NOTEBOOK` trỏ ảnh viết tay tự do. `INKGRADE_LIVE_MCQ` và `INKGRADE_LIVE_MCQ_ORIGINAL` trỏ bộ kiểm soát trắc nghiệm tám câu. Chỉ dùng mẫu có quyền sử dụng. Đặt `INKGRADE_LIVE_EVIDENCE` để lưu screenshot. Playwright giữ ảnh và trace khi test lỗi, dùng local vì trace đăng nhập có thể chứa dữ liệu phiên.

| Bộ kiểm thử | Thiết lập | Qua | Lỗi | Bỏ qua |
| --- | --- | ---: | ---: | ---: |
| Backend trước refactor | SQLite test | 43 | 0 | 0 |
| Backend sau refactor | SQLite, CV fixture và SDK mock | 50 | 0 | 0 |
| NLP | Bộ quy tắc và rubric hiện hành | 14 | 0 | 0 |
| CV | Tests workspace với `PYTHONPATH` đúng | 226 | 0 | 0 |
| Hồi quy giao diện cũ | Playwright và backend giả lập | 3 | 0 | 0 |
| Trợ lý | Playwright, Vite, FastAPI, SQLite và OCR thật | 4 | 0 | 0 |

Test backend hội thoại kiểm phạm vi dữ liệu và thống kê, upload lỗi, rubric lỗi, retry OCR, giữ raw OCR, giới hạn điểm, phản hồi SDK sai schema và timeout. Test khói OpenAI thật đang chặn vì thiếu API key. Chưa có số đo latency, token hoặc đánh giá chất lượng nhận xét từ OpenAI thật.

Lần chạy thật cuối của Playwright hoàn thành trong khoảng 2 phút. Các ảnh ở `D:/InkAnnotator/conversation-evidence`.

| Kịch bản | Kết quả quan sát | Ảnh |
| --- | --- | --- |
| Bài đọc hiểu có PDF gốc | Đọc ba vùng, sửa một bản chép, duyệt hai phiên bản rubric, lưu đánh giá, reload, hỏi bằng chứng và đăng xuất | `workspace-review-1440.png`, `workspace-review-390.png`, `workspace-dark-390.png` |
| Bài viết tay không có đề gốc | Đọc một vùng 16 dòng, lưu số câu giáo viên nhập và truy xuất bằng chứng theo số câu | `workspace-notebook.png` |
| Phiếu trắc nghiệm tám câu | Hiển thị câu rõ, mơ hồ, chọn nhiều và bỏ trống. Lưu dấu gạch đã duyệt và đối chiếu một lựa chọn với đáp án do test nhập | `workspace-mcq.png` |
| Đầu vào và thống kê | Báo tệp CSV sai định dạng, bỏ tệp chưa gửi và đọc dữ liệu thống kê từ backend | Playwright xác minh trạng thái trên giao diện |

Phiên chạy trước đó ghi nhận ổ C hết dung lượng và locator Playwright không khớp với combobox. SQLite được sao lưu sang ổ D. Test chọn combobox bằng vai trò truy cập và chạy lại thành công. Ảnh và trace của ca locator được lưu local ở `mcq-initial-test-failure.png` và `mcq-initial-test-trace.zip`. Đây là kiểm thử tích hợp trên các mẫu kiểm soát, chưa phải phép đo độ chính xác OCR hoặc độ phù hợp của điểm trên một tập chấm độc lập.
