/**
 * Cấu hình đọc từ biến môi trường của Vite (xem frontend/.env.example).
 * Giá trị được thay vào lúc build, nên đổi .env xong phải chạy lại `npm run dev` hoặc `npm run build`.
 */

/** Dùng API thật mặc định trong bản build. Bộ test giao diện bật mock tường minh. */
export const USE_MOCK = import.meta.env.VITE_USE_MOCK === "true"
  || (import.meta.env.DEV && import.meta.env.VITE_USE_MOCK !== "false");

/** Tiền tố của mọi lời gọi API, không có dấu "/" ở cuối. */
export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/+$/, "");
