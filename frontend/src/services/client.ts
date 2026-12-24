/**
 * Giao diện chung của lớp API. Bản giả lập (mock/mockApi.ts) và bản HTTP (httpApi.ts)
 * cùng thực hiện kiểu này, nên màn hình không biết mình đang chạy trên dữ liệu nào.
 */
import type { Classroom, ClassResult, Exam, ExamSummary, Question, Student, Submission, Teacher } from "../types";
import { ApiError } from "./errors";
import type { QuestionPatch } from "./mappers";

export type { QuestionPatch };

/** Một tiêu chí rubric giáo viên soạn. Không có `id` nghĩa là tiêu chí mới. */
export type CriterionInput = {
  id?: string;
  description: string;
  max_points: number;
};

/**
 * Một câu hỏi giáo viên soạn. Không có `id` nghĩa là câu mới. Số câu lấy theo thứ tự trong
 * `ExamInput.questions`. `rubric: null` là câu chưa có rubric (bộ đề lưu được nhưng chưa chấm được).
 */
export type QuestionInput = {
  id?: string;
  kind: Question["kind"];
  prompt: string;
  hint?: string;
  reference_answer: string;
  max_points: number;
  rubric: { criteria: CriterionInput[] } | null;
};

/** Toàn bộ nội dung bộ đề khi tạo hoặc lưu. Câu không còn trong danh sách là câu bị xóa. */
export type ExamInput = {
  classroomId: string;
  title: string;
  questions: QuestionInput[];
};

/** Mã và tên lớp khi tạo hoặc sửa lớp. */
export type ClassroomInput = {
  code: string;
  name: string;
};

export type UploadOptions = {
  /**
   * true: AI chấm ngay khi đọc xong. false: dừng ở trạng thái `recognized` để giáo viên duyệt chữ
   * rồi yêu cầu chấm. Backend không hỗ trợ tùy chọn này thì bài vẫn đi thẳng sang chấm.
   */
  autoGrade: boolean;
};

export type AuthSession = {
  teacher: Teacher;
  accessToken: string;
};

export type Catalog = {
  classrooms: Classroom[];
  exams: Exam[];
  students: Student[];
};

export type ApiClient = {
  login(email: string, password: string): Promise<AuthSession>;
  logout(): Promise<void>;
  getCatalog(): Promise<Catalog>;
  getExamSummaries(): Promise<ExamSummary[]>;
  listSubmissions(examId: string): Promise<Submission[]>;
  /** Tải một ảnh bài làm. Mỗi ảnh là bài của một học viên. */
  uploadSubmission(examId: string, file: File, options?: UploadOptions): Promise<Submission>;
  /** Nhận diện lại chính ảnh của một bài `recognition_failed`. Trả về bài ở trạng thái `recognizing`. */
  retryRecognition(submissionId: string): Promise<Submission>;
  /** Yêu cầu AI chấm một bài `recognized` theo chữ giáo viên đã duyệt. Trả về bài ở trạng thái `grading`. */
  requestGrading(submissionId: string): Promise<Submission>;
  updateQuestion(submissionId: string, questionId: string, patch: QuestionPatch): Promise<Submission>;
  regradeQuestion(submissionId: string, questionId: string, text: string): Promise<Submission>;
  /** Đổi chỗ câu trả lời giữa hai câu khi AI ghép nhầm, rồi chấm lại cả hai. */
  reassignAnswer(submissionId: string, questionId: string, targetQuestionId: string): Promise<Submission>;
  /**
   * Gán bài cho một học viên trong lớp. Nếu học viên đó đã có bài chưa xác nhận, hai bài đổi
   * học viên cho nhau. Trả về mọi bài đã thay đổi.
   */
  assignStudent(submissionId: string, studentId: string): Promise<Submission[]>;
  confirmSubmission(submissionId: string): Promise<Submission>;
  /** Quyền điều chỉnh sau xác nhận còn chờ quyết định (docs/business-workflows). */
  reopenSubmission(submissionId: string): Promise<Submission>;
  deleteSubmission(submissionId: string): Promise<void>;
  createExam(input: ExamInput): Promise<Exam>;
  /** Bộ đề đã có bài nộp bị khóa: Backend trả lỗi EXAM_LOCKED. */
  updateExam(examId: string, input: ExamInput): Promise<Exam>;
  /** Bộ đề đã có bài nộp bị khóa: Backend trả lỗi EXAM_LOCKED. */
  deleteExam(examId: string): Promise<void>;
  createClassroom(input: ClassroomInput): Promise<Classroom>;
  updateClassroom(classroomId: string, input: ClassroomInput): Promise<Classroom>;
  /** Lớp đã có bộ đề bị khóa: Backend trả lỗi CLASSROOM_IN_USE. */
  deleteClassroom(classroomId: string): Promise<void>;
  /** Thêm nhiều học viên một lúc, theo thứ tự tên gửi lên. Trả về các học viên vừa tạo. */
  addStudents(classroomId: string, names: string[]): Promise<Student[]>;
  renameStudent(studentId: string, name: string): Promise<Student>;
  /** Học viên đã có bài nộp bị khóa: Backend trả lỗi STUDENT_IN_USE. */
  deleteStudent(studentId: string): Promise<void>;
  /** Điểm chính thức của mọi bài đã xác nhận trong các bộ đề của một lớp. */
  getClassResults(classroomId: string): Promise<ClassResult[]>;
};

export const ACCEPTED_IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp"];
export const MAX_UPLOAD_BYTES = 15 * 1024 * 1024;

/** Kiểm tra ảnh ngay trên trình duyệt để báo lỗi sớm, trước khi gửi lên Backend. */
export function validateImageFile(file: File) {
  if (!ACCEPTED_IMAGE_TYPES.includes(file.type)) {
    throw new ApiError({ code: "UNSUPPORTED_FILE", message: "Tệp này không phải ảnh JPG, PNG hoặc WebP.", retryable: false });
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    throw new ApiError({ code: "FILE_TOO_LARGE", message: "Ảnh lớn hơn 15 MB. Chụp lại hoặc giảm dung lượng.", retryable: false });
  }
}
