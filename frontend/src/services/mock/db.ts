/**
 * Kho dữ liệu trong bộ nhớ, giả lập Backend. Job nhận diện và chấm tiến triển theo thời gian
 * mỗi khi có lời gọi API, giống một hàng đợi bất đồng bộ mà giao diện phải hỏi lại trạng thái.
 */
import type { ApiErrorBody, Exam, Submission } from "../../types";
import { buildRead, buildReview, gradeRead } from "./grader";
import { renderPaper, type PaperSpec, type RenderedPaper } from "./paper";
import { createSeedSubmissions, exams } from "./seed";

type Job = {
  submissionId: string;
  stage: "recognizing" | "grading";
  readyAt: number;
  answers: string[];
  failure?: ApiErrorBody;
  /** false: dừng ở `recognized` sau khi đọc xong, chờ giáo viên yêu cầu chấm. */
  autoGrade: boolean;
};

/** Thông tin để nhận diện lại một bài: chữ trên ảnh và lỗi sẽ gặp lại nếu ảnh hỏng thật. */
type Source = {
  answers: string[];
  failure?: ApiErrorBody;
  autoGrade: boolean;
};

/** Ảnh mẫu của một bài, vẽ lần đầu khi giao diện cần. */
type Paper = {
  spec: PaperSpec;
  slotOf: number[];
  rendering?: Promise<RenderedPaper | null>;
  rendered?: RenderedPaper | null;
  /** Đã gắn vùng ảnh vào các câu sau khi nhận diện xong. */
  applied: boolean;
};

type State = {
  submissions: Submission[];
  jobs: Job[];
  sources: Map<string, Source>;
  sequence: number;
  papers: Map<string, Paper>;
};

const RECOGNITION_MS = 4000;
const GRADING_MS = 2500;

let state: State | null = null;

function createState(): State {
  const seeds = createSeedSubmissions();
  const submissions = seeds.map((s) => s.submission);
  const jobs: Job[] = seeds
    .filter((s) => s.submission.status === "recognizing")
    .map((s) => ({
      submissionId: s.submission.id,
      stage: "recognizing",
      readyAt: Date.now() + RECOGNITION_MS + 3000,
      answers: s.paper.answers,
      autoGrade: true,
    }));
  const papers = new Map<string, Paper>(
    seeds.map((s) => [s.submission.id, { spec: s.paper, slotOf: s.slotOf, applied: false }]),
  );
  // Mọi bài mẫu nhận diện lại được. Bài mẫu bị lỗi chỉ lỗi tạm thời, nên lần sau thành công.
  const sources = new Map<string, Source>(
    seeds.map((s) => [s.submission.id, { answers: s.paper.answers, autoGrade: true }]),
  );
  return { submissions, jobs, sources, sequence: submissions.length, papers };
}

export function findExam(examId: string): Exam | undefined {
  return exams.find((e) => e.id === examId);
}

function advanceJobs(current: State) {
  const now = Date.now();
  for (const job of [...current.jobs]) {
    if (now < job.readyAt) continue;
    const submission = current.submissions.find((s) => s.id === job.submissionId);
    const exam = submission && findExam(submission.examId);
    if (!submission || !exam) {
      current.jobs = current.jobs.filter((j) => j !== job);
      continue;
    }
    submission.updatedAt = new Date().toISOString();
    if (job.stage === "recognizing") {
      if (job.failure) {
        submission.status = "recognition_failed";
        submission.error = job.failure;
        current.jobs = current.jobs.filter((j) => j !== job);
      } else if (job.autoGrade) {
        submission.status = "grading";
        job.stage = "grading";
        job.readyAt = now + GRADING_MS;
      } else {
        submission.questions = exam.questions.map((q, i) =>
          buildRead(q, { text: job.answers[i] ?? "", confidence: 0.93 }),
        );
        submission.status = "recognized";
        current.jobs = current.jobs.filter((j) => j !== job);
      }
    } else {
      // Bài đã qua bước duyệt chữ thì chấm theo chữ giáo viên đã duyệt và giữ phần nhận diện.
      const reads = submission.questions;
      submission.questions = exam.questions.map((q, i) => {
        const read = reads.find((r) => r.questionId === q.id);
        return read ? gradeRead(q, read) : buildReview(q, { text: job.answers[i] ?? "", confidence: 0.93 });
      });
      submission.status = "in_review";
      current.jobs = current.jobs.filter((j) => j !== job);
    }
  }
}

export function db(): State {
  if (!state) state = createState();
  advanceJobs(state);
  return state;
}

export function nextSubmissionId(): string {
  const current = db();
  current.sequence += 1;
  return `sub-${Date.now().toString(36)}-${current.sequence}`;
}

export function enqueueRecognition(submissionId: string, source: Source) {
  const current = db();
  current.sources.set(submissionId, source);
  current.jobs.push({ submissionId, stage: "recognizing", readyAt: Date.now() + RECOGNITION_MS, ...source });
}

/**
 * Nhận diện lại một bài lỗi. Lỗi tạm thời (retryable) thì lần này thành công; ảnh hỏng thật
 * (không retryable) thì lỗi lại.
 */
export function retryRecognitionJob(submissionId: string, fallbackAnswers: string[]) {
  const source = db().sources.get(submissionId) ?? { answers: fallbackAnswers, autoGrade: true };
  enqueueRecognition(submissionId, {
    ...source,
    failure: source.failure && !source.failure.retryable ? source.failure : undefined,
  });
}

/** Chấm một bài đã đọc xong, theo chữ đang có trong bài. */
export function enqueueGrading(submission: Submission) {
  db().jobs.push({
    submissionId: submission.id,
    stage: "grading",
    readyAt: Date.now() + GRADING_MS,
    answers: submission.questions.map((q) => q.text),
    autoGrade: true,
  });
}

/**
 * Gắn ảnh mẫu và vùng chữ cho các bài trong danh sách: vẽ ảnh lần đầu, rồi gắn vùng chữ vào
 * từng câu khi bài nhận diện xong. Bài tải lên trong bản giả lập dùng ảnh thật nên không có vùng.
 */
export async function attachPapers(submissions: Submission[]) {
  const { papers } = db();
  await Promise.all(
    submissions.map(async (submission) => {
      const paper = papers.get(submission.id);
      const exam = findExam(submission.examId);
      if (!paper || !exam) return;
      paper.rendering ??= renderPaper(exam, paper.spec, submission.id).catch(() => null);
      paper.rendered = await paper.rendering;
      const rendered = paper.rendered;
      if (!rendered) return;

      const page = submission.pages[0];
      if (page) page.image_url = rendered.url;
      if (submission.studentMatch && !submission.studentMatch.regions.length) {
        submission.studentMatch.regions = rendered.nameRegions;
      }
      if (!paper.applied && submission.questions.length) {
        for (const review of submission.questions) {
          const index = exam.questions.findIndex((q) => q.id === review.questionId);
          review.regions = rendered.answerRegions[paper.slotOf[index] ?? index] ?? [];
        }
        paper.applied = true;
      }
    }),
  );
}
