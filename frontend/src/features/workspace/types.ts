export type Role = "submission" | "original" | "answer_key" | "rubric";
export type Kind = "written" | "fill_blank" | "rewrite" | "multiple_choice" | "true_false";
export type Mark = "A" | "B" | "C" | "D";
export type SuggestedKey = { model: string; questions: { number: number; option: Mark | null; explanation: string }[] };
export type ImportedAnswerKey = { filename: string; entries: string; count: number; points_per_question: number | null };
export type AnswerState = "answered" | "blank" | "ambiguous" | "multiple_selected" | "unknown";

export type Conversation = { id: string; title: string; state: string; exam_id: string | null;
  submission_id: string | null; updated_at: string };
export type Progress = { state: string; kind: string | null; processed: number | null; total: number | null; error: string | null };
export type Attachment = { id: string; role: Role; file_name: string; media_type: string; size: number };
export type Box = { role: string; bbox_xyxy: [number, number, number, number]; text?: string | null };
export type Candidate = {
  candidate_id: string; question_id: string | null; question_type: string; question_text: string | null;
  raw_recognized_answer: string | null; bounding_boxes: Box[]; review_reasons: string[];
  confidence: { recognition?: number | null };
  raw_prediction?: { kind?: string; detected_question_number?: string } | unknown[] | null;
  resolved_prediction: { answer_state: AnswerState; selected_options: Mark[]; canceled_options: Mark[] };
};
export type Page = { page_number: number; image_width: number; image_height: number; questions: Candidate[]; layout: Box[]; ocr_lines: Box[] };
export type Correction = { candidate_id: string; question_id: string | null; question_number?: number | null; kind: Kind; text: string;
  state: AnswerState; selected: Mark[]; canceled: Mark[] };
export type Criterion = { id: string; description: string; max_points: number; levels: string[]; required_evidence: string };
export type Rubric = { criteria: Criterion[]; teacher_instructions: string; reference_answers: string[] };
export type RubricVersion = { id: string; candidate_id: string; version: number; rubric: Rubric; question_id: string | null; kind: Kind };
export type Assessment = { assessment_id: string; candidate_id: string; rubric_version: number; provider: string;
  model: string | null; provider_error?: string; evidence?: string; feedback: string; suggested_points: number | null;
  criteria: { criterion_id: string; finding?: string; evidence?: string[]; feedback: string; suggested_points?: number }[];
  detected_errors: string[]; suggested_improvements: string[]; uncertainty: string;
  teacher_review?: { points: number; feedback: string; reviewed_at: string } };
export type Proposal = {
  assessment_id: string; label: string; feedback: string; maximum: number; suggested_points: number | null;
  answer_key?: { answers: Record<string, string>; points_per_question: number } | null;
  rows: { id: string; candidate_id: string | null; number: number; prompt: string; transcript: string;
    maximum: number | null; suggested_points: number | null; feedback: string; check_ocr: boolean;
    criteria: Assessment["criteria"]; uncertainty?: string | null;
    detected_errors?: string[] | null; suggested_improvements?: string[] | null;
    rubric_snapshot?: { criteria: Pick<Criterion, "id" | "description" | "max_points">[] } | null }[];
  teacher_review?: { points: number; reviewed_at: string; saved_to_class: boolean };
};
export type Detail = Conversation & {
  progress: Progress; raw_result: { pages: Page[]; warnings?: string[]; rejected_uploads?: { filename: string }[];
    model_versions?: Record<string,string> } | null;
  reviews: Correction[]; rubrics: RubricVersion[]; assessment: Assessment | null; files: Attachment[];
  proposal?: Proposal | null; student_required?: boolean;
  official: { points: number; at: string } | null;
  messages: { id: string; role: string; kind: string; content: string; created_at: string }[];
};

export const roles: Record<Role, string> = { submission: "Bài làm", original: "Đề gốc", answer_key: "Đáp án", rubric: "Rubric" };
export const states: Record<string, string> = {
  UPLOADED: "Chờ nhận diện", QUEUED: "Đang xếp hàng", PROCESSING_CV: "Đang đọc ảnh", OCR_REVIEW_REQUIRED: "Cần duyệt OCR",
  OCR_VERIFIED: "Đã duyệt OCR", RUBRIC_REQUIRED: "Cần xác nhận rubric", RUBRIC_VERIFIED: "Đã xác nhận rubric", ANALYZING: "Đang phân tích",
  ASSESSMENT_READY: "Đã có phân tích", TEACHER_REVIEW_REQUIRED: "Chờ giáo viên đánh giá", COMPLETED: "Đã lưu đánh giá",
  FAILED: "Xử lý gặp lỗi", CANCELED: "Đã hủy",
};
export const activeStates = new Set(["QUEUED", "PROCESSING_CV", "ANALYZING"]);

export function numberLabel(candidate: Candidate, index: number) {
  const raw = candidate.raw_prediction;
  const number = raw && !Array.isArray(raw) ? raw.detected_question_number : null;
  return number ? `Câu ${number}` : `Vùng ${index+1}`;
}
