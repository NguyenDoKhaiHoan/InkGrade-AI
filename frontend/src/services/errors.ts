import type { ApiErrorBody } from "../types";

/** Lỗi theo dạng contracts/examples/error-response.json. */
export class ApiError extends Error {
  readonly code: string;
  readonly retryable: boolean;
  /** Mã HTTP khi lỗi đến từ Backend. Không có với lỗi giả lập hoặc lỗi mạng. */
  readonly status?: number;

  constructor(body: ApiErrorBody, status?: number) {
    super(body.message);
    this.name = "ApiError";
    this.code = body.code;
    this.retryable = body.retryable;
    this.status = status;
  }
}

/**
 * Câu hiển thị cho giáo viên theo mã lỗi. Backend có thể trả `message` bằng tiếng Anh
 * (như ví dụ trong contract), nên mã đã biết được dịch tại đây. Mã lạ dùng `message` của Backend.
 */
const MESSAGES: Record<string, string> = {
  NETWORK_ERROR: "Không kết nối được máy chủ. Kiểm tra mạng rồi thử lại.",
  SERVER_ERROR: "Máy chủ đang gặp lỗi. Thử lại sau ít phút.",
  SESSION_EXPIRED: "Phiên đăng nhập đã hết hạn. Đăng nhập lại để tiếp tục.",
  FORBIDDEN: "Tài khoản của bạn không có quyền thực hiện thao tác này.",
  NOT_FOUND: "Không tìm thấy dữ liệu yêu cầu. Có thể đã bị xóa.",
  CONFLICT: "Dữ liệu vừa được thay đổi ở nơi khác. Tải lại rồi thử lần nữa.",
  RATE_LIMITED: "Bạn thao tác quá nhanh. Đợi một chút rồi thử lại.",
  VALIDATION_ERROR: "Dữ liệu gửi đi chưa hợp lệ.",
  INVALID_CREDENTIALS: "Email hoặc mật khẩu không đúng.",
  UNSUPPORTED_FILE: "Tệp này không phải ảnh JPG, PNG hoặc WebP.",
  FILE_TOO_LARGE: "Ảnh lớn hơn 15 MB. Chụp lại hoặc giảm dung lượng.",
  IMAGE_UNAVAILABLE: "Không đọc được ảnh đã tải lên. Tải lại ảnh.",
  IMAGE_UNREADABLE: "Ảnh quá mờ hoặc quá nhỏ, AI không đọc được chữ.",
  SUBMISSION_LOCKED: "Bài đã xác nhận. Mở lại bài trước khi sửa điểm.",
  NOT_READY: "Bài chưa nhận diện xong.",
  MISSING_POINTS: "Còn câu chưa có điểm.",
  EMPTY_ANSWER: "Chưa có chữ để chấm. Nhập câu trả lời trước.",
  NO_MATCHING_STUDENT: "Không ghép được ảnh với học viên nào trong lớp.",
  STUDENT_REQUIRED: "Bài chưa ghép với học viên. Chọn học viên trước khi xác nhận.",
  STUDENT_LOCKED: "Học viên này đã có bài được xác nhận. Mở lại bài đó trước khi đổi.",
  RECOGNITION_SERVICE_ERROR: "Dịch vụ nhận diện tạm thời lỗi. Bấm Nhận diện lại để thử với chính ảnh này.",
  NOT_GRADED: "Bài chưa được chấm. Yêu cầu AI chấm trước khi sửa điểm.",
  INVALID_STATE: "Bài vừa đổi trạng thái. Tải lại danh sách rồi thử lần nữa.",
  CLASSROOM_CODE_TAKEN: "Mã lớp này đã có. Chọn mã khác.",
  CLASSROOM_IN_USE: "Lớp đã có bộ đề nên không xóa được. Xóa các bộ đề của lớp trước.",
  STUDENT_IN_USE: "Học viên đã có bài nộp nên không xóa được.",
  EXAM_LOCKED: "Bộ đề đã có bài nộp nên không sửa hoặc xóa được. Nhân bản bộ đề để soạn bản mới.",
};

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    // Lỗi giả lập đã viết sẵn câu tiếng Việt cụ thể; lỗi từ HTTP ưu tiên câu dịch theo mã.
    if (error.status === undefined && error.message) return error.message;
    return MESSAGES[error.code] ?? (error.message || "Đã có lỗi không rõ. Thử lại sau.");
  }
  if (error instanceof Error && error.message) return error.message;
  return "Đã có lỗi không rõ. Thử lại sau.";
}

export function isRetryable(error: unknown): boolean {
  return error instanceof ApiError ? error.retryable : true;
}
