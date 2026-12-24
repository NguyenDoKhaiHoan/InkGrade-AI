/**
 * Điểm vào duy nhất của lớp API cho mọi màn hình.
 *
 * - VITE_USE_MOCK khác "false" (mặc định): chạy trên dữ liệu giả lập trong services/mock.
 * - VITE_USE_MOCK=false: gọi Backend qua httpApi.ts, tại VITE_API_BASE_URL.
 *
 * Màn hình chỉ import từ file này, không import trực tiếp mock hay httpApi.
 */
import { USE_MOCK } from "../config";
import type { ApiClient } from "./client";
import { httpApi } from "./httpApi";

export type { AuthSession, Catalog, ClassroomInput, ExamInput, QuestionInput, QuestionPatch, UploadOptions } from "./client";
export { MAX_UPLOAD_BYTES } from "./client";

// Import động: USE_MOCK được thay bằng hằng số lúc build, nên khi VITE_USE_MOCK=false nhánh này
// bị bỏ hẳn và services/mock không có trong bản build. Import tĩnh thì vẫn bị gói vào, vì các
// module giả lập chạy code ngay khi nạp nên Rollup không dám bỏ.
const mock = USE_MOCK ? await import("./mock/mockApi") : null;

const client: ApiClient = mock ? mock.mockApi : httpApi;

export const {
  login,
  logout,
  getCatalog,
  getExamSummaries,
  listSubmissions,
  uploadSubmission,
  retryRecognition,
  requestGrading,
  updateQuestion,
  regradeQuestion,
  reassignAnswer,
  assignStudent,
  confirmSubmission,
  reopenSubmission,
  deleteSubmission,
  createExam,
  updateExam,
  deleteExam,
  createClassroom,
  updateClassroom,
  deleteClassroom,
  addStudents,
  renameStudent,
  deleteStudent,
  getClassResults,
} = client;

/** Tài khoản dùng thử cho trang đăng nhập. null khi gọi Backend thật. */
export const demoAccount: { email: string; password: string } | null = mock ? mock.MOCK_DEMO_ACCOUNT : null;
