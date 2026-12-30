/**
 * Kiểu dữ liệu phía giáo viên. Tên trường bám theo bản nháp trong contracts/examples
 * (snake_case cho các trường lấy từ contract). Cập nhật khi contract được chốt.
 */

export type ApiErrorBody = {
  code: string;
  message: string;
  retryable: boolean;
};

export type Teacher = {
  id: string;
  name: string;
  email: string;
};

export type Classroom = {
  id: string;
  code: string;
  name: string;
};

export type Student = {
  id: string;
  classroomId: string;
  name: string;
};

export type RubricCriterion = {
  id: string;
  description: string;
  max_points: number;
};

export type Rubric = {
  id: string;
  version: number;
  criteria: RubricCriterion[];
};

export type QuestionKind = "fill_blank" | "rewrite" | "open";

export type Question = {
  id: string;
  number: number;
  kind: QuestionKind;
  /** Chữ in trên đề. Với câu điền từ, "___" đánh dấu chỗ học viên viết. */
  prompt: string;
  /** Phần in thêm sau câu, ví dụ "(play)" hoặc "(Viết lại: My father is a …)". */
  hint?: string;
  reference_answer: string;
  max_points: number;
  rubric: Rubric | null;
};

export type Exam = {
  id: string;
  classroomId: string;
  title: string;
  questions: Question[];
};

export type ExamSummary = {
  examId: string;
  rosterSize: number;
  submitted: number;
  confirmed: number;
  /** Số bài AI đang nhận diện hoặc đang chấm. null: Backend chưa gửi trường này. */
  processing: number | null;
};

/** Nét chấm của AI trên chữ viết tay. */
export type MarkKind = "circle" | "strike" | "wavy";

export type AnswerSegment = {
  text: string;
  mark?: MarkKind;
};

export type UncertainWord = {
  word: string;
  confidence: number;
};

/** Điểm đề xuất theo từng tiêu chí rubric, như `criterion_scores[]` trong grading-response. */
export type CriterionScore = {
  criterion_id: string;
  suggested_points: number;
  feedback: string;
};

export type SecurityWarning = {
  code: string;
  message: string;
  needs_review: boolean;
};

/** Khung chữ trên ảnh gốc, tính bằng pixel của ảnh (như `bbox` trong recognition-response). */
export type BBox = { x: number; y: number; width: number; height: number };

/** Một vùng chữ trên một trang ảnh bài làm. */
export type ImageRegion = {
  pageNumber: number;
  bbox: BBox;
};

/** Trạng thái duyệt của một câu trong một bài làm: kết quả OCR, liên kết câu hỏi và điểm. */
export type QuestionReview = {
  questionId: string;
  /** Chữ viết tay AI đọc được, hoặc chữ giáo viên đã sửa. */
  text: string;
  textConfidence: number;
  textCorrected: boolean;
  uncertainWords: UncertainWord[];
  matchConfidence: number;
  matchNeedsReview: boolean;
  /** Vùng chữ viết tay của câu trả lời trên ảnh gốc. Rỗng khi không có dữ liệu vùng. */
  regions: ImageRegion[];
  segments: AnswerSegment[];
  aiPoints: number | null;
  aiFeedback: string;
  /** Điểm đang dùng. null khi AI không chấm và giáo viên chưa cho điểm. */
  points: number | null;
  feedback: string;
  editedByTeacher: boolean;
  securityWarnings: SecurityWarning[];
  /** Điểm AI đề xuất theo từng tiêu chí. Rỗng khi câu không có rubric hoặc AI không chấm. */
  criterionScores: CriterionScore[];
};

/**
 * recognized: AI đã đọc xong chữ, chờ giáo viên duyệt chữ rồi yêu cầu chấm. Chỉ có khi bài được
 * tải lên với tùy chọn duyệt chữ trước (Backend tự chấm ngay thì bài đi thẳng sang grading).
 */
export type SubmissionStatus =
  | "recognizing"
  | "recognition_failed"
  | "recognized"
  | "grading"
  | "in_review"
  | "confirmed";

export type SubmissionPage = {
  page_number: number;
  image_ref: string;
  file_name?: string;
  /** URL xem ảnh gốc, nếu Backend cung cấp. */
  image_url?: string;
};

/** Kết quả AI ghép tên ghi trên bài với danh sách lớp. */
export type StudentMatch = {
  /** Tên AI đọc được trên bài. Rỗng khi không đọc được. */
  nameText: string;
  confidence: number;
  needsReview: boolean;
  regions: ImageRegion[];
};

export type Submission = {
  manualEntry?: boolean;
  id: string;
  examId: string;
  /** null khi AI chưa ghép được bài với học viên nào. Giáo viên chọn ở màn chấm. */
  studentId: string | null;
  studentMatch?: StudentMatch;
  status: SubmissionStatus;
  pages: SubmissionPage[];
  questions: QuestionReview[];
  error?: ApiErrorBody;
  confirmed?: { points: number; at: string };
  updatedAt: string;
};

/** Điểm chính thức của một bài đã xác nhận, dùng cho bảng kết quả cả lớp. */
export type ClassResult = {
  submissionId: string;
  examId: string;
  studentId: string;
  points: number;
  maxPoints: number;
  confirmedAt: string;
};
