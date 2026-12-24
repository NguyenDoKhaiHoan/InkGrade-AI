/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** "false" để gọi Backend thật. Mặc định dùng dữ liệu giả lập trong services/mock. */
  readonly VITE_USE_MOCK?: string;
  /** Tiền tố URL của API, ví dụ "/api" (qua proxy Vite) hoặc "http://127.0.0.1:8000/api". */
  readonly VITE_API_BASE_URL?: string;
  /** Chỉ dùng trong vite.config.ts: địa chỉ Backend mà proxy "/api" chuyển tới. */
  readonly VITE_API_PROXY_TARGET?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
