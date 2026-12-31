/**
 * HTTP client dùng chung cho Backend thật: ghép URL, gắn token, đọc JSON và đổi mọi lỗi
 * về ApiError (contracts/examples/error-response.json) để màn hình xử lý một kiểu lỗi duy nhất.
 */
import { API_BASE_URL } from "../config";
import type { ApiErrorBody } from "../types";
import { ApiError } from "./errors";

let authToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;

/** Token gắn vào header Authorization. Do store phiên đăng nhập quản lý. */
export function setAuthToken(token: string | null) {
  authToken = token;
}

/** Gọi khi Backend trả 401 cho một request đã có token, tức phiên đã hết hạn. */
export function onUnauthorized(handler: () => void): () => void {
  unauthorizedHandler = handler;
  return () => {
    if (unauthorizedHandler === handler) unauthorizedHandler = null;
  };
}

export type RequestOptions = {
  /** Thân JSON. */
  json?: unknown;
  /** Thân multipart, dùng khi tải ảnh. */
  form?: FormData;
  query?: Record<string, string | number | boolean | undefined>;
  signal?: AbortSignal;
  /** false với request không cần đăng nhập, như /auth/login. */
  auth?: boolean;
  /** "blob" để nhận tệp, như ảnh bài làm. Mặc định đọc JSON. */
  as?: "json" | "blob" | "stream";
};

function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const url = `${API_BASE_URL}${path.startsWith("/") ? path : `/${path}`}`;
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined) params.set(key, String(value));
  }
  const search = params.toString();
  return search ? `${url}?${search}` : url;
}

function fallbackError(status: number): ApiErrorBody {
  if (status === 401) return { code: "SESSION_EXPIRED", message: "", retryable: false };
  if (status === 403) return { code: "FORBIDDEN", message: "", retryable: false };
  if (status === 404) return { code: "NOT_FOUND", message: "", retryable: false };
  if (status === 409) return { code: "CONFLICT", message: "", retryable: true };
  if (status === 413) return { code: "FILE_TOO_LARGE", message: "", retryable: false };
  if (status === 415) return { code: "UNSUPPORTED_FILE", message: "", retryable: false };
  if (status === 422) return { code: "VALIDATION_ERROR", message: "", retryable: false };
  if (status === 429) return { code: "RATE_LIMITED", message: "", retryable: true };
  if (status >= 500) return { code: "SERVER_ERROR", message: "", retryable: true };
  return { code: `HTTP_${status}`, message: `Yêu cầu thất bại (HTTP ${status}).`, retryable: false };
}

function isErrorBody(value: unknown): value is ApiErrorBody {
  if (!value || typeof value !== "object") return false;
  const body = value as Record<string, unknown>;
  return typeof body.code === "string" && typeof body.message === "string";
}

/** Đọc lỗi theo contract `{ error: {...} }`, hoặc dạng mặc định của FastAPI `{ detail }`. */
async function toApiError(response: Response): Promise<ApiError> {
  const fallback = fallbackError(response.status);
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    return new ApiError(fallback, response.status);
  }
  const record = (payload ?? {}) as Record<string, unknown>;
  if (isErrorBody(record.error)) {
    return new ApiError(
      { ...record.error, retryable: Boolean(record.error.retryable ?? fallback.retryable) },
      response.status,
    );
  }
  if (typeof record.detail === "string") {
    return new ApiError({ ...fallback, message: record.detail }, response.status);
  }
  return new ApiError(fallback, response.status);
}

export async function request<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: options.as === "blob" ? "*/*" : options.as === "stream" ? "text/event-stream" : "application/json" };
  let body: BodyInit | undefined;
  if (options.form) {
    body = options.form;
  } else if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.json);
  }
  const useAuth = options.auth !== false;
  if (useAuth && authToken) headers.Authorization = `Bearer ${authToken}`;

  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.query), { method, headers, body, signal: options.signal });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError({ code: "NETWORK_ERROR", message: "", retryable: true });
  }

  if (!response.ok) {
    if (response.status === 401 && useAuth) unauthorizedHandler?.();
    throw await toApiError(response);
  }
  if (response.status === 204) return undefined as T;
  if (options.as === "blob") return (await response.blob()) as T;
  if (options.as === "stream") return response.body as T;
  const text = await response.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

/** Tải một tệp kèm token, ví dụ ảnh bài làm mà thẻ <img> không tự gửi header được. */
export function getBlob(path: string, signal?: AbortSignal): Promise<Blob> {
  return request<Blob>("GET", path, { as: "blob", signal });
}

export const http = {
  get: <T>(path: string, options?: RequestOptions) => request<T>("GET", path, options),
  post: <T>(path: string, options?: RequestOptions) => request<T>("POST", path, options),
  put: <T>(path: string, options?: RequestOptions) => request<T>("PUT", path, options),
  patch: <T>(path: string, options?: RequestOptions) => request<T>("PATCH", path, options),
  delete: <T>(path: string, options?: RequestOptions) => request<T>("DELETE", path, options),
};
