/**
 * Chuyển dữ liệu Backend (types/dto.ts, snake_case theo contracts/) sang kiểu giao diện
 * (types/index.ts). Khi contract đổi, chỉ sửa file này và types/dto.ts.
 */
import type { ExamInput } from "./client";
import type {
  ClassResultDto,
  ClassroomDto,
  ExamDto,
  ExamInputDto,
  ExamSummaryDto,
  GradingResultDto,
  QuestionPatchDto,
  RecognitionResultDto,
  StudentMatchDto,
  TextRegionDto,
  StudentDto,
  SubmissionDto,
  TeacherDto,
  TeacherReviewDto,
} from "../types/dto";
import type {
  AnswerSegment,
  ClassResult,
  Classroom,
  Exam,
  ExamSummary,
  ImageRegion,
  QuestionReview,
  Student,
  StudentMatch,
  Submission,
  Teacher,
  UncertainWord,
} from "../types";

/** Từ có độ tin cậy dưới ngưỡng này được tô để giáo viên kiểm tra. */
export const UNCERTAIN_WORD_THRESHOLD = 0.75;

export type QuestionPatch = {
  /** Chữ giáo viên sửa lại. Nét chấm của AI bị bỏ vì không còn khớp với chữ mới. */
  text?: string;
  points?: number | null;
  feedback?: string;
  /** Giáo viên đã xem chữ AI đọc và liên kết câu hỏi. */
  reviewed?: boolean;
};

export function toTeacher(dto: TeacherDto): Teacher {
  return { id: dto.id, name: dto.name, email: dto.email };
}

export function toClassroom(dto: ClassroomDto): Classroom {
  return { id: dto.id, code: dto.code, name: dto.name };
}

export function toStudent(dto: StudentDto): Student {
  return { id: dto.id, classroomId: dto.classroom_id, name: dto.name };
}

export function toClassResult(dto: ClassResultDto): ClassResult {
  return {
    submissionId: dto.submission_id,
    examId: dto.exam_id,
    studentId: dto.student_id,
    points: dto.confirmed_points,
    maxPoints: dto.max_points,
    confirmedAt: dto.confirmed_at,
  };
}

export function toExam(dto: ExamDto): Exam {
  return {
    id: dto.id,
    classroomId: dto.classroom_id,
    title: dto.title,
    questions: [...dto.questions]
      .sort((a, b) => a.number - b.number)
      .map((q) => ({
        id: q.id,
        number: q.number,
        kind: q.kind,
        prompt: q.prompt,
        hint: q.hint ?? undefined,
        reference_answer: q.reference_answer,
        max_points: q.max_points,
        rubric: q.rubric,
      })),
  };
}

export function toExamInputDto(input: ExamInput): ExamInputDto {
  return {
    classroom_id: input.classroomId,
    title: input.title,
    questions: input.questions.map((q, index) => ({
      ...(q.id ? { id: q.id } : {}),
      number: index + 1,
      kind: q.kind,
      prompt: q.prompt,
      hint: q.hint || null,
      reference_answer: q.reference_answer,
      max_points: q.max_points,
      rubric: q.rubric
        ? {
            criteria: q.rubric.criteria.map((c) => ({
              ...(c.id ? { id: c.id } : {}),
              description: c.description,
              max_points: c.max_points,
            })),
          }
        : null,
    })),
  };
}

export function toExamSummary(dto: ExamSummaryDto): ExamSummary {
  return {
    examId: dto.exam_id,
    rosterSize: dto.roster_size,
    submitted: dto.submitted,
    confirmed: dto.confirmed,
    processing: dto.processing ?? null,
  };
}

export function toQuestionPatchDto(patch: QuestionPatch): QuestionPatchDto {
  const dto: QuestionPatchDto = {};
  if (patch.text !== undefined) dto.answer_text = patch.text;
  if (patch.points !== undefined) dto.points = patch.points;
  if (patch.feedback !== undefined) dto.feedback = patch.feedback;
  if (patch.reviewed !== undefined) dto.reviewed = patch.reviewed;
  return dto;
}

function toImageRegion(region: TextRegionDto): ImageRegion {
  const { x, y, width, height } = region.bbox;
  return { pageNumber: region.page_number, bbox: { x, y, width, height } };
}

/** Chữ AI đọc cho một câu, ghép từ question_matches → extracted_answers → regions. */
function readAnswer(recognition: RecognitionResultDto | null | undefined, questionId: string) {
  const match = recognition?.question_matches.find((m) => m.question_id === questionId);
  const answer = match && recognition?.extracted_answers.find((a) => a.answer_id === match.answer_id);
  if (!recognition || !match || !answer) {
    return {
      text: "",
      textConfidence: 0,
      matchConfidence: 0,
      matchNeedsReview: Boolean(recognition),
      uncertainWords: [],
      regions: [] as ImageRegion[],
    };
  }
  const regions = recognition.regions.filter((r) => answer.region_ids.includes(r.region_id));
  const handwritten = regions.filter((r) => r.recognized_text.kind === "handwritten");
  const used = handwritten.length ? handwritten : regions;
  const confidences = used.map((r) => r.recognized_text.confidence);
  const uncertainWords: UncertainWord[] = used
    .flatMap((r) => r.recognized_text.words ?? [])
    .filter((w) => w.confidence < UNCERTAIN_WORD_THRESHOLD)
    .map((w) => ({ word: w.text, confidence: w.confidence }));
  return {
    text: answer.text,
    textConfidence: confidences.length ? Math.min(...confidences) : 0,
    matchConfidence: match.confidence,
    matchNeedsReview: match.needs_review,
    uncertainWords,
    regions: used.map(toImageRegion),
  };
}

function segmentsFor(text: string, grading: GradingResultDto | undefined, corrected: boolean): AnswerSegment[] {
  if (!text) return [];
  // Nét chấm chỉ đúng với chữ AI đã chấm. Chữ giáo viên sửa thì hiện trơn cho tới khi chấm lại.
  if (!corrected && grading?.answer_segments?.length) {
    return grading.answer_segments.map((s) => (s.mark ? { text: s.text, mark: s.mark } : { text: s.text }));
  }
  return [{ text }];
}

function toQuestionReview(
  questionId: string,
  recognition: RecognitionResultDto | null | undefined,
  grading: GradingResultDto | undefined,
  review: TeacherReviewDto | undefined,
): QuestionReview {
  const read = readAnswer(recognition, questionId);
  const teacherText = review?.answer_text ?? null;
  const text = teacherText ?? read.text;
  const textCorrected = teacherText !== null && teacherText !== read.text;
  const aiPoints = grading?.suggested_points ?? null;
  const aiFeedback = grading?.feedback ?? "";
  const points = review?.points !== undefined ? review.points : aiPoints;
  const feedback = review?.feedback ?? aiFeedback;
  const reviewed = review?.reviewed === true;

  return {
    questionId,
    text,
    textConfidence: read.textConfidence,
    textCorrected,
    uncertainWords: reviewed || textCorrected ? [] : read.uncertainWords,
    matchConfidence: read.matchConfidence,
    matchNeedsReview: reviewed ? false : read.matchNeedsReview,
    regions: read.regions,
    segments: segmentsFor(text, grading, textCorrected),
    aiPoints,
    aiFeedback,
    points,
    feedback,
    editedByTeacher: points !== aiPoints || feedback !== aiFeedback,
    securityWarnings: grading?.security_warnings ?? [],
    criterionScores: grading?.criterion_scores ?? [],
  };
}

function toStudentMatch(dto: StudentMatchDto, recognition: RecognitionResultDto | null | undefined): StudentMatch {
  const ids = dto.region_ids ?? [];
  return {
    nameText: dto.name_text,
    confidence: dto.confidence,
    needsReview: dto.needs_review,
    regions: (recognition?.regions ?? []).filter((r) => ids.includes(r.region_id)).map(toImageRegion),
  };
}

/**
 * @param exam Bộ đề của bài, để xếp câu theo thứ tự đề. Không có thì lấy các câu xuất hiện trong dữ liệu.
 */
export function toSubmission(dto: SubmissionDto, exam?: Exam): Submission {
  // Bài `recognized` đã có chữ AI đọc nhưng chưa có điểm: các câu có aiPoints và points là null.
  const hasResults = dto.status === "recognized" || dto.status === "in_review" || dto.status === "confirmed";
  const questionIds = exam
    ? exam.questions.map((q) => q.id)
    : [
        ...new Set([
          ...(dto.recognition?.question_matches.map((m) => m.question_id) ?? []),
          ...(dto.grading?.map((g) => g.question_id) ?? []),
          ...(dto.reviews?.map((r) => r.question_id) ?? []),
        ]),
      ];

  const submission: Submission = {
    manualEntry: dto.recognition?.manual_entry,
    id: dto.id,
    examId: dto.exam_id,
    studentId: dto.student_id ?? null,
    status: dto.status,
    pages: dto.pages.map((p) => ({
      page_number: p.page_number,
      image_ref: p.image_ref,
      file_name: p.file_name ?? undefined,
      image_url: p.image_url ?? undefined,
    })),
    questions: hasResults
      ? questionIds.map((id) =>
          toQuestionReview(
            id,
            dto.recognition,
            dto.grading?.find((g) => g.question_id === id),
            dto.reviews?.find((r) => r.question_id === id),
          ),
        )
      : [],
    updatedAt: dto.updated_at,
  };
  if (dto.error) submission.error = dto.error;
  if (dto.student_match) submission.studentMatch = toStudentMatch(dto.student_match, dto.recognition);
  if (dto.status === "confirmed" && dto.confirmed_points != null && dto.confirmed_at) {
    submission.confirmed = { points: dto.confirmed_points, at: dto.confirmed_at };
  }
  return submission;
}
