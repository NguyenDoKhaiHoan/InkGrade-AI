# Kiến trúc

Monorepo dùng một ứng dụng FastAPI theo tính năng và một frontend React. Backend quản lý luồng nghiệp vụ và truy cập dữ liệu. Adapter Computer Vision và NLP chuyển đổi dữ liệu giữa Backend và pipeline chuyên trách. Nhóm dùng `contracts/` để duyệt giao diện trước khi ba phần triển khai phụ thuộc lẫn nhau.

Frontend gửi thao tác của giáo viên đến Backend. Module `recognition` lưu kết quả OCR khi chức năng được triển khai. Module `grading` lưu đề xuất từ NLP. Module `results` chịu trách nhiệm cho thao tác xác nhận và kết quả chính thức. Đưa xử lý chậm vào worker khi nhóm đã quyết định cơ chế chạy, retry và lưu trạng thái.
