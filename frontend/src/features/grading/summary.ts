import type { Exam, Question, Student, Submission } from "../../types";
import { formatScore, joinNumbers } from "../../utils/format";

export const KIND_LABEL: Record<Question["kind"], string> = {
  fill_blank: "Điền từ",
  rewrite: "Viết lại câu",
  open: "Trả lời câu hỏi",
};

export function examMaxPoints(exam: Exam): number {
  return exam.questions.reduce((sum, q) => sum + q.max_points, 0);
}

export type Totals = {
  total: number;
  max: number;
  /** Câu chưa có điểm (AI không chấm và giáo viên chưa cho điểm). */
  missing: Question[];
  uncertainWords: number;
  matchIssues: Question[];
};

export function computeTotals(exam: Exam, submission: Submission): Totals {
  let total = 0;
  let uncertainWords = 0;
  const missing: Question[] = [];
  const matchIssues: Question[] = [];
  for (const question of exam.questions) {
    const review = submission.questions.find((r) => r.questionId === question.id);
    if (!review || review.points === null) missing.push(question);
    else total += review.points;
    if (review) {
      uncertainWords += review.uncertainWords.length;
      if (review.matchNeedsReview) matchIssues.push(question);
    }
  }
  return { total, max: examMaxPoints(exam), missing, uncertainWords, matchIssues };
}

export function questionNumbers(questions: Question[]): string {
  return joinNumbers(questions.map((q) => q.number));
}

export type EntryTone = "alert" | "doubt" | "normal" | "busy" | "done" | "none";

/**
 * student: bài chính của một học viên trong lớp (hoặc học viên chưa nộp).
 * unassigned: bài chưa ghép được với học viên nào.
 * duplicate: bài thứ hai trở đi của cùng một học viên.
 */
export type EntryKind = "student" | "unassigned" | "duplicate";

export type Entry = {
  key: string;
  kind: EntryKind;
  student: Student | null;
  /** Tên hiển thị trong danh sách. */
  name: string;
  submission?: Submission;
  tone: EntryTone;
  label: string;
  openable: boolean;
};

const RANK: Record<EntryTone, number> = { alert: 0, doubt: 1, normal: 2, busy: 3, done: 4, none: 5 };

export const UNASSIGNED_NAME = "Chưa rõ học viên";

type Status = Pick<Entry, "tone" | "label" | "openable">;

function describeStatus(exam: Exam, submission: Submission): Status {
  switch (submission.status) {
    case "recognizing":
      return { tone: "busy", label: "Đang nhận diện ảnh, chưa mở được", openable: false };
    case "grading":
      return { tone: "busy", label: "AI đang chấm, chưa mở được", openable: false };
    case "recognition_failed":
      return submission.error?.retryable
        ? { tone: "alert", label: "Nhận diện lỗi, bấm để nhận diện lại", openable: true }
        : { tone: "alert", label: "Không đọc được ảnh, cần tải lại", openable: true };
    case "recognized": {
      const totals = computeTotals(exam, submission);
      if (submission.studentMatch?.needsReview) {
        return { tone: "doubt", label: "Chờ duyệt chữ: AI chưa chắc tên học viên", openable: true };
      }
      if (totals.matchIssues.length) {
        return { tone: "doubt", label: `Chờ duyệt chữ: câu ${questionNumbers(totals.matchIssues)} có thể bị ghép nhầm`, openable: true };
      }
      if (totals.uncertainWords) {
        return { tone: "doubt", label: `Chờ duyệt chữ: ${totals.uncertainWords} chữ AI đọc chưa chắc`, openable: true };
      }
      return { tone: "normal", label: "Đã đọc xong, chờ bạn yêu cầu chấm", openable: true };
    }
    case "confirmed":
      return {
        tone: "done",
        label: `Đã xác nhận ${formatScore(submission.confirmed?.points ?? 0, examMaxPoints(exam))}`,
        openable: true,
      };
    case "in_review": {
      const totals = computeTotals(exam, submission);
      if (totals.missing.length) {
        return { tone: "alert", label: `Câu ${questionNumbers(totals.missing)} cần bạn chấm`, openable: true };
      }
      if (submission.studentMatch?.needsReview) {
        return { tone: "doubt", label: "AI chưa chắc tên học viên", openable: true };
      }
      if (totals.matchIssues.length) {
        return { tone: "doubt", label: `Câu ${questionNumbers(totals.matchIssues)} có thể bị ghép nhầm`, openable: true };
      }
      if (totals.uncertainWords) {
        return { tone: "doubt", label: `${totals.uncertainWords} chữ AI đọc chưa chắc`, openable: true };
      }
      return { tone: "normal", label: `Chờ duyệt, tạm tính ${formatScore(totals.total, totals.max)}`, openable: true };
    }
  }
}

function isProcessing(submission: Submission) {
  return submission.status === "recognizing" || submission.status === "grading";
}

function unassignedEntry(exam: Exam, submission: Submission): Entry {
  const status = describeStatus(exam, submission);
  const read = submission.studentMatch?.nameText;
  const base = { key: submission.id, kind: "unassigned" as const, student: null, name: UNASSIGNED_NAME, submission };
  if (isProcessing(submission)) return { ...base, ...status };
  return {
    ...base,
    tone: "alert",
    label: read ? `AI đọc tên “${read}”, chọn học viên` : "Chọn học viên cho bài này",
    openable: status.openable,
  };
}

function duplicateEntry(exam: Exam, student: Student, submission: Submission): Entry {
  const status = describeStatus(exam, submission);
  const base = { key: submission.id, kind: "duplicate" as const, student, name: student.name, submission };
  if (isProcessing(submission)) return { ...base, ...status };
  return { ...base, tone: "alert", label: "Bài thứ hai của học viên này. Đổi học viên hoặc xóa", openable: status.openable };
}

/**
 * Danh sách lớp kèm trạng thái bài làm, thêm các bài chưa rõ học viên và bài trùng học viên.
 * Bài cần giáo viên xem được xếp lên đầu.
 */
export function buildEntries(exam: Exam, roster: Student[], submissions: Submission[]): Entry[] {
  const rosterIds = new Set(roster.map((s) => s.id));
  const byStudent = new Map<string, Submission[]>();
  const unassigned: Submission[] = [];
  for (const submission of submissions) {
    if (submission.studentId && rosterIds.has(submission.studentId)) {
      const list = byStudent.get(submission.studentId) ?? [];
      list.push(submission);
      byStudent.set(submission.studentId, list);
    } else {
      unassigned.push(submission);
    }
  }

  const indexed: { entry: Entry; index: number }[] = [];
  roster.forEach((student, index) => {
    const [latest, ...older] = (byStudent.get(student.id) ?? []).sort((a, b) => (a.updatedAt < b.updatedAt ? 1 : -1));
    const base = { key: student.id, kind: "student" as const, student, name: student.name };
    indexed.push({
      entry: latest
        ? { ...base, submission: latest, ...describeStatus(exam, latest) }
        : { ...base, tone: "none", label: "Chưa nộp bài", openable: false },
      index,
    });
    for (const submission of older) indexed.push({ entry: duplicateEntry(exam, student, submission), index });
  });
  unassigned.forEach((submission, i) => indexed.push({ entry: unassignedEntry(exam, submission), index: roster.length + i }));

  return indexed
    .sort((a, b) => RANK[a.entry.tone] - RANK[b.entry.tone] || a.index - b.index)
    .map(({ entry }) => entry);
}

/** Bài AI đã đọc xong và đang chờ giáo viên yêu cầu chấm. */
export function waitingForGrading(submissions: Submission[]): Submission[] {
  return submissions.filter((s) => s.status === "recognized");
}

/** Số học viên trong lớp có bài đã xác nhận. */
export function countConfirmed(entries: Entry[]): number {
  return entries.filter((e) => e.kind === "student" && e.submission?.status === "confirmed").length;
}

/** Bài tiếp theo cần xem sau bài hiện tại; nếu không còn, bài mở được tiếp theo. */
export function nextEntry(entries: Entry[], currentId: string | undefined): Entry | undefined {
  const openable = entries.filter((e) => e.openable && e.submission && e.submission.id !== currentId);
  return openable.find((e) => RANK[e.tone] <= RANK.normal) ?? openable[0];
}
