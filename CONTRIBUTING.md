# Đóng góp vào InkGrade AI

Ghi nhận phạm vi công việc bằng GitHub Issue. Người sở hữu module trao đổi với các nhóm liên quan khi thay đổi dữ liệu dùng chung. Tạo đề xuất trong [docs/decisions](docs/decisions/README.md) cho các thay đổi liên module đang cần thống nhất.

## Nhánh làm việc

| Nhánh đề xuất | Mục đích |
| --- | --- |
| `main` | Mốc tích hợp ổn định và bản demo. |
| `develop` | Tích hợp công việc của nhóm. |
| `feature/computer-vision` | Pipeline ảnh, OCR và tích hợp công cụ gán nhãn. |
| `feature/nlp` | Phân tích và chấm điểm. |
| `feature/backend-exam` | Danh mục, bộ đề và truy cập của giáo viên. |
| `feature/backend-grading` | Bài nộp, nhận diện, chấm và xác nhận kết quả. |
| `feature/frontend` | Luồng thao tác của giáo viên. |
| `test/e2e-automation` | Playwright, UI, E2E và hồi quy. |
| `test/api-ai-security` | API, tích hợp, AI, an toàn đầu vào và hiệu năng. |

Sau khi nhóm tạo `develop` từ `main`, tách nhánh công việc từ `develop`. Có thể đặt tên cụ thể theo issue, ví dụ `feature/backend-exam-rubrics`.

```sh
git fetch origin
git switch develop
git pull --ff-only
git switch -c feature/backend-exam-rubrics
```

## Pull request

1. Mở PR từ nhánh công việc vào `develop` và liên kết issue. PR từ `develop` vào `main` dùng cho mốc phát hành.
2. Mô tả tác động, cách kiểm tra và mục còn chờ. Mời người sở hữu module liên quan review khi sửa contract hoặc workflow dùng chung.
3. Chạy các kiểm tra áp dụng theo [README](README.md) và ghi kết quả trong PR. Với phần nghiên cứu, ghi rõ cấu hình và nguồn của kết quả thực tế.
4. Kiểm tra `git diff --cached` trước mỗi commit. Giữ bí mật, ảnh bài làm, cache, log nhạy cảm và checkpoint ở ngoài Git.
5. Merge sau khi các kiểm tra áp dụng đạt và phản hồi review đã được xử lý. Nhóm sẽ thống nhất quyền merge và bảo vệ nhánh trên GitHub.
