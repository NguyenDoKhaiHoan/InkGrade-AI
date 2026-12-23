# Frontend

Trang khởi động dùng React, TypeScript, Vite và Tailwind CSS. Các tính năng tiếp theo đặt dưới `src/features/`.

| Thư mục | Luồng dự kiến |
| --- | --- |
| `auth`, `dashboard` | Đăng nhập và tổng quan giáo viên. |
| `exams`, `submissions` | Quản lý đề, rubric và tải bài làm. |
| `recognition` | Duyệt OCR, sửa nội dung trích xuất và đối chiếu câu trả lời. |
| `grading`, `results` | Duyệt đề xuất điểm, xác nhận và quản lý kết quả. |

Dùng `routes`, `pages` và `layouts` cho điều hướng, `components` cho UI dùng chung, `services` và `types` cho tích hợp API sau khi contract được chốt, `hooks`, `stores`, `utils` cho phần dùng lại có nhu cầu thực tế.

Chạy với Node.js 22.12+ trên nhánh 22 LTS trong `frontend/`.

```sh
npm ci
npm run dev
npm run build
```

Xem [testing](../testing/README.md) để chạy Playwright trên bản build.
