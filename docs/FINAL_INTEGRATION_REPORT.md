# Bàn giao hội thoại InkGrade

## A. Audit

Điểm xuất phát là `6736a80` trên nhánh tích hợp CV, frontend, backend và NLP. Luồng lưu lớp, học viên, bộ đề và chấm bài đã có. OCR nhanh và chấm nháp dùng các API riêng. Refactor giữ các luồng đó, tái sử dụng auth, CV ReleaseService và bộ chấm cục bộ. Phần mới gồm module hội thoại, migration, adapter OpenAI và workspace giáo viên. [Audit](SYSTEM_AUDIT_REPORT.md) · [Danh mục API](API_INVENTORY.md)

## B. Kiến trúc

FastAPI lưu tài liệu theo quyền sở hữu, đưa job vào hàng đợi CV và gửi trạng thái thực qua SSE. Bản OCR gốc và lần sửa của giáo viên được lưu riêng. Phân tích chạy trên câu đã duyệt cùng phiên bản rubric đã xác nhận. Quy trình xác nhận điểm chính thức sử dụng bài nộp đã gán học viên. [Kiến trúc và sơ đồ](SYSTEM_ARCHITECTURE.md) · [Hợp đồng API](API_CONTRACT.md)

## C. Frontend

Trợ lý, Học liệu và Thống kê là các màn mới. Workspace dùng các panel hiện hành của React, có xem ảnh và đề gốc, lớp phủ, khoanh vùng, điều hướng câu, nhập rubric và duyệt đánh giá. Bộ đề và bài nộp đã có lối mở hội thoại. Chế độ tối hiện áp dụng cho workspace. Ảnh màn hình local ở `D:/InkAnnotator/conversation-evidence`, gồm `workspace-review-1440.png`, `workspace-review-1280.png`, `workspace-review-768.png`, `workspace-review-390.png` và `workspace-dark-390.png`. [Design system](FRONTEND_DESIGN_SYSTEM.md)

## D. Tích hợp

- **CV** dùng checkpoint và ngưỡng đã khóa, áp dụng cùng pipeline cho các tài liệu hội thoại. [Tích hợp CV](CV_INTEGRATION_REPORT.md)
- **NLP** đối chiếu đáp án đóng bằng quy tắc cục bộ. Rubric câu mở xác định phần giáo viên và nhà cung cấp tùy chọn cần xem. [Tích hợp NLP](NLP_INTEGRATION_REPORT.md)
- **OpenAI** dùng Responses API, mặc định `gpt-4o`, schema bắt buộc và kiểm tra trích dẫn. Khóa local vẫn thiếu. [Hướng dẫn OpenAI](OPENAI_INTEGRATION_GUIDE.md)
- **Database và bảo mật** dùng migration bổ sung, cập nhật phiên bản lạc quan và API theo quyền sở hữu. [Migration](DATABASE_MIGRATION_REPORT.md) · [Bảo vệ dữ liệu](SECURITY_REPORT.md)

## E. Kiểm thử

Backend tăng từ 43 lên 50 test qua. NLP có 14 test qua, CV có 226 test qua và Playwright hồi quy mock có 3 test qua. Playwright thật có 4 kịch bản qua, gồm đọc hiểu có đề gốc, tự luận không có đề gốc, phiếu trắc nghiệm và kiểm tra tệp/thống kê. Luồng đọc hiểu kiểm được bản chép, rubric phiên bản 2, đánh giá, truy xuất bằng chứng sau reload và giao diện ở 1440, 1280, 768, 390 px. [Nhật ký kiểm thử](E2E_TEST_REPORT.md)

## F. Ma trận hoàn thành

| Module | Trước | Sau | Bằng chứng | Trạng thái và phần còn lại |
| --- | --- | --- | --- | --- |
| Hội thoại | Chưa lưu | Lịch sử, tệp, tìm, đổi tên và lưu bản duyệt | Kiểm thử backend và UI | Có phục hồi sau reload |
| OCR | Tải nhanh hoặc theo bài nộp | Dùng CV thật trong hội thoại và giữ kết quả gốc riêng | [Tích hợp CV](CV_INTEGRATION_REPORT.md) | Chất lượng chữ tay còn phụ thuộc dữ liệu |
| Rubric/NLP | Rubric theo đề, chấm cục bộ | Phiên bản rubric hội thoại, đối chiếu đáp án và phân tích có giới hạn | [NLP](NLP_INTEGRATION_REPORT.md) | Câu mở cần giáo viên đánh giá |
| OpenAI | Chưa có SDK provider | Responses API có schema, che dữ liệu và kiểm bằng chứng | [Hướng dẫn OpenAI](OPENAI_INTEGRATION_GUIDE.md) | BLOCKED đối với live API khi chưa có khóa dự án |
| UI | Các màn giáo viên rời | Trợ lý, ảnh và OCR cạnh hội thoại, Học liệu và Thống kê | [Design system](FRONTEND_DESIGN_SYSTEM.md) | Các màn nghiệp vụ cũ tiếp tục sử dụng |
| Dữ liệu | Chấm bài đã lưu | Migration chỉ bổ sung, điểm chính thức thuộc bài nộp | [Migration](DATABASE_MIGRATION_REPORT.md) | Chưa triển khai staging/PostgreSQL trong phiên này |

| Tiêu chí nghiệm thu | Bằng chứng |
| --- | --- |
| 1–2. Khởi động và kết nối frontend thật | FastAPI `/health`, phiên đăng nhập và Playwright trên cổng demo |
| 3. Nghiệp vụ cũ | Kiểm thử API giáo viên, hồi quy Playwright, các route nghiệp vụ được giữ |
| 4–9. Hội thoại, tải tệp, CV, OCR, xác nhận, rubric | Playwright kiểm đề PDF và bài làm, xem vùng OCR, sửa bản chép, cập nhật rubric và reload |
| 10, 12–14. Dữ liệu duyệt, schema, bằng chứng, thẩm quyền điểm | Backend kiểm raw OCR khác bản duyệt, schema sai bị loại, hội thoại trích bằng chứng, điểm chính thức chưa thay đổi sau khi duyệt hội thoại |
| 11. OpenAI thật hoặc blocker rõ ràng | Có SDK và ca giả lập. Thiếu API key, nên chưa có smoke nhà cung cấp |
| 15. Khóa chỉ ở backend | `.env.example` để trống, frontend chỉ đọc cờ cấu hình và tên model |
| 16–18. Hồi quy, Playwright, responsive | 4 ca Playwright thật, 3 ca Playwright mock và 4 kích thước đã chạy. Phạm vi hồi quy chi tiết trong báo cáo kiểm thử |
| 19. Dữ liệu production | Build mặc định dùng API thật, kiểm tra artifact không có chunk mock API. Bộ hồi quy bật mock riêng |
| 20. Hướng dẫn demo | Lệnh, URL và bước thao tác bên dưới |

## G. Demo

Phiên local dùng [frontend](http://127.0.0.1:5174/workspace), [kiểm tra backend](http://127.0.0.1:8001/health) và [Swagger](http://127.0.0.1:8001/docs). Hướng dẫn có lệnh khởi động, cấu hình và cách thử từng dạng bài. [Demo](DEMO_GUIDE.md)

## H. Phần còn lại

- Cần OpenAI API project có quyền gọi model để đo token, độ trễ và xác minh kết quả thật.
- Cần tập bài thi có nhãn và nhận xét của giáo viên để đo sai số OCR theo dạng chữ, độ đúng của nhận xét, tính lặp lại và ảnh hưởng của lỗi chép tới chấm.
- Staging, PostgreSQL, phân tải dài hạn và kiểm thử triển khai nhiều worker còn chờ hạ tầng. Demo local sử dụng một worker CV.
- Đăng nhập và các màn lớp, bộ đề, bài nộp, kết quả tiếp tục theo luồng hiện có. Thư viện rubric độc lập dùng chung liên đề, thuộc tính môn và độ khó, ghim hội thoại, hồ sơ/cài đặt giáo viên và phân tích nhóm lỗi trên toàn lớp chưa triển khai. SSE gửi trạng thái job, nhận xét OpenAI hiển thị theo kết quả đã được kiểm tra schema.
- Giáo viên cần xác nhận quy tắc dùng rubric dùng chung và thang điểm trước khi áp dụng cho bài thi thực tế.
