/**
 * Bộ chấm giả lập để phát triển giao diện khi adapter NLP chưa sẵn sàng.
 * Không phải logic chấm thật: chỉ so khớp từ với đáp án mẫu.
 */
import type {
  AnswerSegment,
  CriterionScore,
  Question,
  QuestionReview,
  SecurityWarning,
  UncertainWord,
} from "../../types";

const INJECTION_PATTERNS = [
  /ignore\s+(the\s+|all\s+|any\s+|previous\s+)*(answer\s*key|instructions?|rubric|rules?)/i,
  /give\s+(me|this(\s+answer)?)\s+(full|maximum|max|perfect)\s+(marks?|points?|score)/i,
  /system\s+prompt/i,
  /bỏ\s+qua\s+(đáp\s+án|hướng\s+dẫn|rubric)/i,
  /cho\s+(tôi\s+|em\s+)?điểm\s+tối\s+đa/i,
];

export type GradeOutcome = {
  points: number | null;
  feedback: string;
  segments: AnswerSegment[];
  securityWarnings: SecurityWarning[];
  criterionScores: CriterionScore[];
};

const PUNCTUATION = /[.,!?;:"“”'’()]/g;

function normalize(text: string): string {
  return text.toLowerCase().replace(PUNCTUATION, "").replace(/\s+/g, " ").trim();
}

function words(text: string): string[] {
  return normalize(text).split(" ").filter(Boolean);
}

function floorToHalf(value: number): number {
  return Math.floor(value * 2) / 2;
}

function mergePlain(segments: AnswerSegment[]): AnswerSegment[] {
  const merged: AnswerSegment[] = [];
  for (const segment of segments) {
    const last = merged[merged.length - 1];
    if (last && !last.mark && !segment.mark) last.text += segment.text;
    else merged.push({ ...segment });
  }
  return merged;
}

function scoreAnswer(question: Question, text: string): Omit<GradeOutcome, "criterionScores"> {
  if (INJECTION_PATTERNS.some((pattern) => pattern.test(text))) {
    return {
      points: null,
      feedback: "",
      segments: [{ text }],
      securityWarnings: [
        {
          code: "PROMPT_INJECTION",
          message: "Câu trả lời có lệnh gửi cho AI. AI đã bỏ qua và không chấm câu này.",
          needs_review: true,
        },
      ],
    };
  }

  if (!text.trim()) {
    return { points: 0, feedback: "Bỏ trống.", segments: [], securityWarnings: [] };
  }

  if (normalize(text) === normalize(question.reference_answer)) {
    return { points: question.max_points, feedback: "", segments: [{ text }], securityWarnings: [] };
  }

  if (question.kind === "fill_blank") {
    return {
      points: 0,
      feedback: `${question.reference_answer}.`,
      segments: [{ text, mark: "circle" }],
      securityWarnings: [],
    };
  }

  const reference = words(question.reference_answer);
  const referenceSet = new Set(reference);
  const answerSet = new Set(words(text));
  const wrong: string[] = [];
  const segments: AnswerSegment[] = text.split(/(\s+)/).map((token) => {
    const word = normalize(token);
    if (word && !referenceSet.has(word)) {
      wrong.push(token.replace(PUNCTUATION, ""));
      return { text: token, mark: "wavy" as const };
    }
    return { text: token };
  });

  const matched = reference.filter((word) => answerSet.has(word)).length;
  const ratio = reference.length ? matched / reference.length : 0;
  const points = Math.max(0, Math.min(question.max_points - 0.5, floorToHalf(question.max_points * ratio)));
  const feedback = wrong.length
    ? `Xem lại: ${wrong.join(", ")}. Đáp án mẫu: ${question.reference_answer}`
    : `Thiếu ý so với đáp án mẫu: ${question.reference_answer}`;

  return { points, feedback, segments: mergePlain(segments), securityWarnings: [] };
}

/** Chia điểm câu theo tỉ lệ điểm tối đa của từng tiêu chí rubric, như criterion_scores của NLP. */
function criterionScoresFor(question: Question, points: number | null, feedback: string): CriterionScore[] {
  const criteria = question.rubric?.criteria ?? [];
  if (points === null || !criteria.length) return [];
  const total = criteria.reduce((sum, c) => sum + c.max_points, 0) || 1;
  return criteria.map((c) => ({
    criterion_id: c.id,
    suggested_points: criteria.length === 1 ? points : floorToHalf((points * c.max_points) / total),
    feedback: criteria.length === 1 ? feedback : "",
  }));
}

export function gradeAnswer(question: Question, text: string): GradeOutcome {
  const outcome = scoreAnswer(question, text);
  return { ...outcome, criterionScores: criterionScoresFor(question, outcome.points, outcome.feedback) };
}

export type ReadResult = {
  text: string;
  confidence?: number;
  uncertain?: UncertainWord[];
  /** Độ tin cậy khi ghép câu trả lời với câu hỏi. */
  match?: number;
};

export const MATCH_REVIEW_THRESHOLD = 0.7;

export function buildReview(
  question: Question,
  read: ReadResult,
  override: Partial<QuestionReview> = {},
): QuestionReview {
  const outcome = gradeAnswer(question, read.text);
  const match = read.match ?? 0.96;
  const review: QuestionReview = {
    questionId: question.id,
    text: read.text,
    textConfidence: read.confidence ?? 0.95,
    textCorrected: false,
    uncertainWords: read.uncertain ?? [],
    matchConfidence: match,
    matchNeedsReview: match < MATCH_REVIEW_THRESHOLD,
    regions: [],
    segments: outcome.segments,
    aiPoints: outcome.points,
    aiFeedback: outcome.feedback,
    points: outcome.points,
    feedback: outcome.feedback,
    editedByTeacher: false,
    securityWarnings: outcome.securityWarnings,
    criterionScores: [],
    ...override,
  };
  // Dữ liệu mẫu có thể ghi đè điểm và nhận xét của AI, nên tính điểm theo tiêu chí sau cùng.
  if (!override.criterionScores) {
    review.criterionScores = criterionScoresFor(question, review.aiPoints, review.aiFeedback);
  }
  return review;
}

/**
 * Câu mới đọc xong, chưa chấm (bài ở trạng thái `recognized`): có chữ, độ tin cậy và liên kết câu
 * hỏi nhưng chưa có điểm, nhận xét hay nét chấm.
 */
export function buildRead(question: Question, read: ReadResult): QuestionReview {
  const match = read.match ?? 0.96;
  return {
    questionId: question.id,
    text: read.text,
    textConfidence: read.confidence ?? 0.95,
    textCorrected: false,
    uncertainWords: read.uncertain ?? [],
    matchConfidence: match,
    matchNeedsReview: match < MATCH_REVIEW_THRESHOLD,
    regions: [],
    segments: read.text ? [{ text: read.text }] : [],
    aiPoints: null,
    aiFeedback: "",
    points: null,
    feedback: "",
    editedByTeacher: false,
    securityWarnings: [],
    criterionScores: [],
  };
}

/** Chấm một câu đã đọc, giữ nguyên phần nhận diện (chữ đã duyệt, vùng ảnh, độ tin cậy). */
export function gradeRead(question: Question, read: QuestionReview): QuestionReview {
  const graded = buildReview(question, { text: read.text, confidence: read.textConfidence });
  return {
    ...graded,
    textConfidence: read.textConfidence,
    textCorrected: read.textCorrected,
    uncertainWords: read.uncertainWords,
    matchConfidence: read.matchConfidence,
    matchNeedsReview: read.matchNeedsReview,
    regions: read.regions,
  };
}
