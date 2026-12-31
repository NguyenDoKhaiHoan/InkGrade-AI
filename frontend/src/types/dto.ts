/**
 * Dữ liệu Frontend chờ nhận từ Backend, dùng snake_case như contracts/.
 *
 * - Phần nhận diện và chấm bám đúng contracts/examples (recognition-response, grading-response).
 * - Phần còn lại (đăng nhập, lớp, đề, bài làm, sửa của giáo viên) là ĐỀ XUẤT của Frontend,
 *   chờ Backend xác nhận. Khi OpenAPI được công bố, sửa file này và services/mappers.ts;
 *   các màn hình không phải đổi.
 * - Trường đánh dấu "mở rộng" không có trong contract. Thiếu thì giao diện vẫn chạy.
 */
import type { ApiErrorBody, CriterionScore, MarkKind, QuestionKind, Rubric, SecurityWarning, SubmissionStatus } from "./index";

// ---- Xác thực (đề xuất) ----

export type TeacherDto = {
  id: string;
  name: string;
  email: string;
};

export type LoginResponseDto = {
  access_token: string;
  token_type?: string;
  teacher: TeacherDto;
};

// ---- Lớp, học viên, đề (đề xuất) ----

export type ClassroomDto = {
  id: string;
  code: string;
  name: string;
};

export type StudentDto = {
  id: string;
  classroom_id: string;
  name: string;
};

/** Thân POST /classrooms và PUT /classrooms/{id} (đề xuất). */
export type ClassroomInputDto = {
  code: string;
  name: string;
};

/** Thân POST /classrooms/{id}/students (đề xuất). */
export type AddStudentsDto = {
  students: { name: string }[];
};

/** Thân PATCH /students/{id} (đề xuất). */
export type StudentUpdateDto = {
  name: string;
};

export type QuestionDto = {
  id: string;
  number: number;
  kind: QuestionKind;
  prompt: string;
  hint?: string | null;
  reference_answer: string;
  max_points: number;
  rubric: Rubric | null;
};

export type ExamDto = {
  id: string;
  classroom_id: string;
  title: string;
  questions: QuestionDto[];
};

/** Thân của POST /exams và PUT /exams/{id} (đề xuất). Backend gán id cho câu và tiêu chí mới. */
export type CriterionInputDto = {
  /** Vắng mặt với tiêu chí mới. */
  id?: string;
  description: string;
  max_points: number;
};

export type QuestionInputDto = {
  /** Vắng mặt với câu mới. Câu cũ không còn trong danh sách là câu bị xóa. */
  id?: string;
  number: number;
  kind: QuestionKind;
  prompt: string;
  hint: string | null;
  reference_answer: string;
  max_points: number;
  /** Backend tự tăng `version` của rubric khi tiêu chí thay đổi. */
  rubric: { criteria: CriterionInputDto[] } | null;
};

export type ExamInputDto = {
  classroom_id: string;
  title: string;
  questions: QuestionInputDto[];
};

export type ExamSummaryDto = {
  exam_id: string;
  roster_size: number;
  submitted: number;
  confirmed: number;
  /** Đề xuất mới: số bài đang `recognizing` hoặc `grading`. Backend chưa gửi thì bỏ trống. */
  processing?: number;
};

// ---- Nhận diện: contracts/examples/recognition-response.json ----

export type RecognizedWordDto = {
  text: string;
  confidence: number;
};

export type TextRegionDto = {
  region_id: string;
  page_number: number;
  bbox: { x: number; y: number; width: number; height: number };
  recognized_text: {
    kind: "printed" | "handwritten";
    text: string;
    confidence: number;
    /** Mở rộng: độ tin cậy từng từ, để tô các từ AI đọc chưa chắc. */
    words?: RecognizedWordDto[];
  };
};

export type ExtractedAnswerDto = {
  answer_id: string;
  region_ids: string[];
  text: string;
};

export type QuestionMatchDto = {
  answer_id: string;
  question_id: string;
  confidence: number;
  needs_review: boolean;
};

export type RecognitionResultDto = {
  manual_entry?: boolean;
  submission_id: string;
  regions: TextRegionDto[];
  extracted_answers: ExtractedAnswerDto[];
  question_matches: QuestionMatchDto[];
};

// ---- Chấm: contracts/examples/grading-response.json ----

export type AnswerSegmentDto = {
  text: string;
  mark?: MarkKind | null;
};

export type GradingResultDto = {
  submission_id: string;
  question_id: string;
  /** null khi AI từ chối chấm, ví dụ có lệnh chèn vào câu trả lời. */
  suggested_points: number | null;
  criterion_scores: CriterionScore[];
  feedback: string;
  security_warnings: SecurityWarning[];
  /** Mở rộng: chữ đã chia đoạn kèm nét chấm (khoanh, gạch, lượn sóng) để vẽ bút đỏ. */
  answer_segments?: AnswerSegmentDto[];
};

// ---- Bài làm (đề xuất) ----

/** Phần giáo viên đã sửa cho một câu. Trường vắng mặt nghĩa là giữ kết quả của AI. */
export type TeacherReviewDto = {
  question_id: string;
  /** Chữ giáo viên sửa lại thay cho chữ AI đọc. */
  answer_text?: string | null;
  points?: number | null;
  feedback?: string | null;
  /** Giáo viên đã xem chữ AI đọc và liên kết câu hỏi. */
  reviewed?: boolean;
};

export type SubmissionPageDto = {
  page_number: number;
  image_ref: string;
  file_name?: string | null;
  /**
   * Ảnh gốc của trang. URL đầy đủ (ví dụ URL ký sẵn) được dùng trực tiếp. Đường dẫn tương đối
   * được hiểu là đường dẫn API sau VITE_API_BASE_URL và được tải kèm token đăng nhập.
   */
  image_url?: string | null;
};

/**
 * Mở rộng: AI ghép tên ghi trên bài với danh sách lớp. `region_ids` trỏ tới
 * `recognition.regions[]` chứa tên, để giao diện cắt đúng vùng ảnh.
 */
export type StudentMatchDto = {
  name_text: string;
  confidence: number;
  needs_review: boolean;
  region_ids?: string[];
};

export type SubmissionDto = {
  id: string;
  exam_id: string;
  /** null khi chưa ghép được học viên. */
  student_id: string | null;
  student_match?: StudentMatchDto | null;
  status: SubmissionStatus;
  pages: SubmissionPageDto[];
  error?: ApiErrorBody | null;
  /** Kết quả nhận diện mới nhất. null khi chưa nhận diện xong. */
  recognition?: RecognitionResultDto | null;
  /** Kết quả chấm mới nhất của từng câu. */
  grading?: GradingResultDto[];
  reviews?: TeacherReviewDto[];
  confirmed_points?: number | null;
  confirmed_at?: string | null;
  updated_at: string;
};

/** Một dòng của GET /classrooms/{id}/results (đề xuất): chỉ bài đã xác nhận. */
export type ClassResultDto = {
  submission_id: string;
  exam_id: string;
  student_id: string;
  confirmed_points: number;
  max_points: number;
  confirmed_at: string;
};

/** Thân PUT /submissions/{id}/student. */
export type AssignStudentDto = {
  student_id: string;
};

/** Thân PATCH /submissions/{id}/questions/{question_id}. */
export type QuestionPatchDto = {
  answer_text?: string;
  points?: number | null;
  feedback?: string;
  reviewed?: boolean;
};
