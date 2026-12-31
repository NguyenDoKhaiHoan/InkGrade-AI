# Kiểm thử

| Người phụ trách | Phạm vi |
| --- | --- |
| Testing Engineer 1 | `e2e/` có chỗ cho các luồng đăng nhập, quản lý đề, tải bài, duyệt OCR, duyệt chấm và xác nhận điểm. Dùng Playwright cho UI, E2E và hồi quy. |
| Testing Engineer 2 | `api/`, `integration/`, `ai/`, `security/` và `performance/` dành cho Pytest, kiểm thử an toàn đầu vào, đánh giá CV/NLP và đo hiệu năng. |
| Cả hai | `test-plans/`, `test-cases/`, `fixtures/` và `reports/` dành cho kế hoạch, ca kiểm thử đã thống nhất, fixture tổng hợp và đầu ra cục bộ. |

Các kiểm thử hiện có kiểm tra HTTP `GET /health` và trang khởi động. Khi triển khai tính năng, thêm tiêu chí xác nhận của giáo viên, kiểm tra lỗi theo contract đã duyệt và các fixture có quyền sử dụng. Đối với kiểm thử an toàn NLP, xác nhận dữ liệu bài làm không được coi là chỉ dẫn và cảnh báo chuyển đúng sang luồng duyệt.

## Chạy kiểm thử

Pytest chạy từ `backend/` theo [README backend](../backend/README.md). Với Playwright, chạy từ gốc repo sau khi cài Node.js.

```sh
npm ci --prefix frontend
VITE_USE_MOCK=true npm run build --prefix frontend
cd testing
npm ci
npx playwright install chromium
npm run test:e2e
```

Playwright khởi động Vite Preview trên cổng 4173. GitHub Actions cài Chromium và thư viện hệ thống trước khi chạy smoke test.

Trong PowerShell, đặt `$env:VITE_USE_MOCK='true'` trước lệnh build cho hồi quy mock. Để chạy với backend thật, đặt `INKGRADE_LIVE_BASE_URL` và cấu hình tệp theo [nhật ký kiểm thử tích hợp](../docs/E2E_TEST_REPORT.md).
