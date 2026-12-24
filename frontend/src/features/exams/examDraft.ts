/**
 * Bản nháp bộ đề trong màn soạn đề. Điểm được giữ dạng chuỗi để giáo viên gõ dở (ví dụ "1,")
 * mà không bị nhảy số. Khi lưu, bản nháp được kiểm tra rồi đổi sang ExamInput của lớp API.
 */
import type { ExamInput } from "../../services/api";
import type { Exam, QuestionKind } from "../../types";
import { formatPoints } from "../../utils/format";

export type CriterionDraft = {
  key: string;
  id?: string;
  description: string;
  points: string;
};

export type QuestionDraft = {
  key: string;
  id?: string;
  kind: QuestionKind;
  prompt: string;
  hint: string;
  reference: string;
  /** Chỉ dùng khi câu chưa có rubric. Có rubric thì điểm câu là tổng điểm các tiêu chí. */
  maxPoints: string;
  /** null: câu chưa có rubric. */
  criteria: CriterionDraft[] | null;
};

export type ExamDraft = {
  classroomId: string;
  title: string;
  questions: QuestionDraft[];
};

/** Chỗ học viên viết trong câu điền từ, như dữ liệu đề hiện có. */
export const BLANK = "___";

let nextKey = 1;
const key = () => `k${nextKey++}`;

export function blankCriterion(points = "1"): CriterionDraft {
  return { key: key(), description: "", points };
}

export function blankQuestion(kind: QuestionKind = "fill_blank"): QuestionDraft {
  const points = kind === "fill_blank" ? "1" : "2";
  return { key: key(), kind, prompt: "", hint: "", reference: "", maxPoints: points, criteria: [blankCriterion(points)] };
}

/**
 * @param copy true khi nhân bản: bỏ id để Backend tạo câu và tiêu chí mới.
 */
export function draftFromExam(exam: Exam, copy = false): ExamDraft {
  return {
    classroomId: exam.classroomId,
    title: copy ? `${exam.title} (bản sao)` : exam.title,
    questions: exam.questions.map((q) => ({
      key: key(),
      id: copy ? undefined : q.id,
      kind: q.kind,
      prompt: q.prompt,
      hint: q.hint ?? "",
      reference: q.reference_answer,
      maxPoints: formatPoints(q.max_points),
      criteria: q.rubric
        ? q.rubric.criteria.map((c) => ({
            key: key(),
            id: copy ? undefined : c.id,
            description: c.description,
            points: formatPoints(c.max_points),
          }))
        : null,
    })),
  };
}

export function emptyDraft(classroomId: string): ExamDraft {
  return { classroomId, title: "", questions: [blankQuestion()] };
}

/** Đọc điểm giáo viên gõ, nhận cả dấu phẩy thập phân. NaN khi không phải số. */
export function parsePoints(value: string): number {
  const text = value.trim().replace(",", ".");
  return text && /^\d*\.?\d+$/.test(text) ? Number(text) : Number.NaN;
}

function validPoints(value: number) {
  return Number.isFinite(value) && value > 0 && value <= 100 && Number.isInteger(value * 2);
}

/** Điểm câu: tổng tiêu chí nếu có rubric, nếu không là ô điểm tối đa. NaN khi có số chưa hợp lệ. */
export function questionPoints(question: QuestionDraft): number {
  if (!question.criteria) return parsePoints(question.maxPoints);
  return question.criteria.reduce((sum, c) => sum + parsePoints(c.points), 0);
}

export function draftTotal(draft: ExamDraft): number {
  return draft.questions.reduce((sum, q) => sum + questionPoints(q), 0);
}

/** Id của ô nhập ứng với một lỗi, để danh sách lỗi đưa con trỏ tới đúng ô. */
export const fieldId = {
  title: "exam-title",
  classroom: "exam-classroom",
  prompt: (q: QuestionDraft) => `${q.key}-prompt`,
  maxPoints: (q: QuestionDraft) => `${q.key}-points`,
  criterionText: (c: CriterionDraft) => `${c.key}-text`,
  criterionPoints: (c: CriterionDraft) => `${c.key}-points`,
};

export type DraftIssue = {
  /** Id ô nhập liên quan. */
  field: string;
  message: string;
};

export type DraftCheck = {
  /** Lỗi chặn việc lưu. */
  errors: DraftIssue[];
  /** Bộ đề vẫn lưu được nhưng chưa chấm được. */
  warnings: DraftIssue[];
};

const POINTS_RULE = "từ 0,5 tới 100, bước 0,5";

export function checkDraft(draft: ExamDraft): DraftCheck {
  const errors: DraftIssue[] = [];
  const warnings: DraftIssue[] = [];

  if (!draft.classroomId) errors.push({ field: fieldId.classroom, message: "Chọn lớp cho bộ đề." });
  if (!draft.title.trim()) errors.push({ field: fieldId.title, message: "Đặt tên cho bộ đề." });
  if (!draft.questions.length) {
    warnings.push({ field: fieldId.title, message: "Bộ đề chưa có câu hỏi nào." });
  }

  draft.questions.forEach((q, index) => {
    const label = `Câu ${index + 1}`;
    if (!q.prompt.trim()) {
      errors.push({ field: fieldId.prompt(q), message: `${label}: nhập nội dung đề.` });
    } else if (q.kind === "fill_blank" && !q.prompt.includes(BLANK)) {
      errors.push({ field: fieldId.prompt(q), message: `${label}: câu điền từ cần "${BLANK}" ở chỗ học viên viết.` });
    }
    if (!q.criteria && !validPoints(parsePoints(q.maxPoints))) {
      errors.push({ field: fieldId.maxPoints(q), message: `${label}: điểm tối đa phải ${POINTS_RULE}.` });
    }
    q.criteria?.forEach((c, ci) => {
      const criterion = `${label}, tiêu chí ${ci + 1}`;
      if (!c.description.trim()) {
        errors.push({ field: fieldId.criterionText(c), message: `${criterion}: nhập mô tả.` });
      }
      if (!validPoints(parsePoints(c.points))) {
        errors.push({ field: fieldId.criterionPoints(c), message: `${criterion}: điểm phải ${POINTS_RULE}.` });
      }
    });
    if (!q.reference.trim()) {
      warnings.push({ field: `${q.key}-reference`, message: `${label} chưa có đáp án mẫu.` });
    }
    if (!q.criteria) {
      warnings.push({ field: `${q.key}-rubric`, message: `${label} chưa có rubric.` });
    }
  });

  return { errors, warnings };
}

export function draftToInput(draft: ExamDraft): ExamInput {
  return {
    classroomId: draft.classroomId,
    title: draft.title.trim(),
    questions: draft.questions.map((q) => ({
      ...(q.id ? { id: q.id } : {}),
      kind: q.kind,
      prompt: q.prompt.trim(),
      ...(q.hint.trim() ? { hint: q.hint.trim() } : {}),
      reference_answer: q.reference.trim(),
      max_points: questionPoints(q),
      rubric: q.criteria
        ? {
            criteria: q.criteria.map((c) => ({
              ...(c.id ? { id: c.id } : {}),
              description: c.description.trim(),
              max_points: parsePoints(c.points),
            })),
          }
        : null,
    })),
  };
}

/** So sánh nội dung, bỏ qua key nội bộ, để biết bản nháp có thay đổi chưa lưu. */
export function sameDraft(a: ExamDraft, b: ExamDraft): boolean {
  const strip = (d: ExamDraft) =>
    JSON.stringify({
      ...d,
      questions: d.questions.map(({ key: _k, criteria, ...q }) => ({
        ...q,
        criteria: criteria?.map(({ key: _c, ...c }) => c) ?? null,
      })),
    });
  return strip(a) === strip(b);
}
