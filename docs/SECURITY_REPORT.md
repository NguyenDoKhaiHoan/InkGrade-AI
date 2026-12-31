# Bảo vệ dữ liệu và điểm chính thức

- Login hiện dùng Bearer token ngẫu nhiên được băm trong cơ sở dữ liệu, có hạn 12 giờ và thu hồi khi đăng xuất. Mỗi truy vấn nghiệp vụ hội thoại đối chiếu `teacher_id` từ phiên. Khi chọn bài nộp, API còn đối chiếu quyền với lớp và bộ đề.
- Tải tệp có giới hạn số lượng, kích thước, thành phần multipart, vai trò, định dạng thực, số trang hoặc kích thước pixel. Đường dẫn tệp lấy basename. Tệp và ảnh riêng tư dùng `no-store` và `nosniff`.
- Provider chỉ nhận bản chép đã duyệt và context của một câu. Quy tắc che email, số dài, dòng nhập tên và tên học viên đã biết giảm rủi ro lộ danh tính. Giáo viên chọn riêng trước khi dùng OpenAI. Các định danh tự do ở trong văn bản vẫn cần con người kiểm tra.
- Nội dung học sinh là dữ liệu không đáng tin cậy. Bộ kiểm tra cục bộ phát hiện một số mẫu chỉ dẫn bất thường. Schema cấm trường điểm do mô hình trả, kiểm bằng chứng nguyên văn và ID tiêu chí. Không cung cấp công cụ SQL, shell, duyệt web hay gọi API nội bộ cho model. Đây là nhiều lớp giảm rủi ro, không đảm bảo bắt được mọi chỉ dẫn đối nghịch.
- Luồng chat lưu lịch sử thay đổi OCR, phiên bản rubric và đánh giá riêng. Giáo viên nhập điểm của mình theo giới hạn rubric. Chỉ luồng Chấm bài có quyền ghi điểm chính thức đã gán học viên.
- Legacy CV và chấm nháp vẫn có API local không cần phiên. Chỉ bind loopback trong demo. Triển khai bên ngoài cần chính sách xác thực cho các endpoint này, giới hạn lưu lượng/chi phí, cấu hình TLS, nhật ký và chính sách lưu/xóa dữ liệu của đơn vị.
