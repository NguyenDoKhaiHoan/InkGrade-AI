/**
 * Lớp API giả lập, chạy khi VITE_USE_MOCK khác "false". Dữ liệu nằm trong bộ nhớ
 * (db.ts, seed.ts) và mất khi tải lại trang. Không dùng khi build cho Backend thật.
 */
import type {
  ClassResult,
  Classroom,
  Exam,
  ExamSummary,
  Question,
  QuestionReview,
  Rubric,
  Student,
  Submission,
} from "../../types";
import type { ApiClient, Catalog, ClassroomInput, ExamInput, QuestionInput, QuestionPatch, UploadOptions } from "../client";
import { validateImageFile } from "../client";
import { ApiError } from "../errors";
import { stripDiacritics } from "../../utils/format";
import {
  attachPapers,
  db,
  enqueueGrading,
  enqueueRecognition,
  findExam,
  nextSubmissionId,
  retryRecognitionJob,
} from "./db";
import { gradeAnswer } from "./grader";
import { classrooms, DEMO_ACCOUNT, DEMO_TEACHER, exams, GQ3_ANSWER_SETS, students } from "./seed";

/** Ảnh nhỏ hơn ngưỡng này được giả lập là quá mờ để nhận diện. */
const UNREADABLE_BELOW_BYTES = 20 * 1024;

function wait(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function clone<T>(value: T): T {
  return structuredClone(value);
}

function now() {
  return new Date().toISOString();
}

function findSubmission(submissionId: string): Submission {
  const submission = db().submissions.find((s) => s.id === submissionId);
  if (!submission) {
    throw new ApiError({ code: "NOT_FOUND", message: "Không tìm thấy bài làm này.", retryable: false });
  }
  return submission;
}

function findReview(submission: Submission, questionId: string): QuestionReview {
  const review = submission.questions.find((q) => q.questionId === questionId);
  if (!review) {
    throw new ApiError({ code: "NOT_FOUND", message: "Không tìm thấy câu hỏi trong bài làm.", retryable: false });
  }
  return review;
}

/**
 * @param allowRecognized Cho phép bài `recognized` (chưa chấm): chỉ sửa chữ AI đọc và liên kết câu hỏi.
 */
function ensureEditable(submission: Submission, allowRecognized = false) {
  if (submission.status === "confirmed") {
    throw new ApiError({
      code: "SUBMISSION_LOCKED",
      message: "Bài đã xác nhận. Mở lại bài trước khi sửa điểm.",
      retryable: false,
    });
  }
  if (allowRecognized && submission.status === "recognized") return;
  if (submission.status === "recognized") {
    throw new ApiError({
      code: "NOT_GRADED",
      message: "Bài chưa được chấm. Yêu cầu AI chấm trước khi sửa điểm.",
      retryable: false,
    });
  }
  if (submission.status !== "in_review") {
    throw new ApiError({ code: "NOT_READY", message: "Bài chưa nhận diện xong.", retryable: true });
  }
}

function invalidState(message: string): never {
  throw new ApiError({ code: "INVALID_STATE", message, retryable: false });
}

function regrade(submission: Submission, review: QuestionReview, text: string) {
  const exam = findExam(submission.examId);
  const question = exam?.questions.find((q) => q.id === review.questionId);
  if (!question) return;
  const outcome = gradeAnswer(question, text);
  review.textCorrected = review.textCorrected || text !== review.text;
  review.text = text;
  review.segments = outcome.segments;
  review.aiPoints = outcome.points;
  review.aiFeedback = outcome.feedback;
  review.points = outcome.points;
  review.feedback = outcome.feedback;
  review.securityWarnings = outcome.securityWarnings;
  review.criterionScores = outcome.criterionScores;
  review.editedByTeacher = false;
  review.uncertainWords = [];
  review.matchNeedsReview = false;
}

async function login(email: string, password: string) {
  await wait(450);
  if (email.trim().toLowerCase() !== DEMO_ACCOUNT.email || password !== DEMO_ACCOUNT.password) {
    throw new ApiError({ code: "INVALID_CREDENTIALS", message: "Email hoặc mật khẩu không đúng.", retryable: false });
  }
  return { teacher: clone(DEMO_TEACHER), accessToken: "mock-token" };
}

async function logout() {
  await wait(100);
}

async function getCatalog(): Promise<Catalog> {
  await wait(300);
  return clone({ classrooms, exams, students });
}

async function getExamSummaries(): Promise<ExamSummary[]> {
  await wait(200);
  const { submissions } = db();
  return exams.map((exam) => {
    const forExam = submissions.filter((s) => s.examId === exam.id);
    return {
      examId: exam.id,
      rosterSize: students.filter((s) => s.classroomId === exam.classroomId).length,
      submitted: forExam.length,
      confirmed: forExam.filter((s) => s.status === "confirmed").length,
      processing: forExam.filter((s) => s.status === "recognizing" || s.status === "grading").length,
    };
  });
}

async function listSubmissions(examId: string): Promise<Submission[]> {
  await wait(250);
  const list = db().submissions.filter((s) => s.examId === examId);
  await attachPapers(list);
  return clone(list);
}

/**
 * Bản giả lập tự gán ảnh cho học viên tiếp theo chưa nộp bài, hoặc để trống khi mọi học viên
 * đã có bài. Ảnh hiển thị là chính ảnh vừa tải lên, nên không có khung vùng chữ.
 */
async function uploadSubmission(examId: string, file: File, options?: UploadOptions): Promise<Submission> {
  await wait(700);
  const exam = findExam(examId);
  if (!exam) throw new ApiError({ code: "NOT_FOUND", message: "Không tìm thấy bộ đề.", retryable: false });
  validateImageFile(file);

  const state = db();
  const taken = new Set(state.submissions.filter((s) => s.examId === examId).map((s) => s.studentId));
  const student = students.find((s) => s.classroomId === exam.classroomId && !taken.has(s.id));

  const submission: Submission = {
    id: nextSubmissionId(),
    examId,
    studentId: student?.id ?? null,
    studentMatch: student
      ? { nameText: stripDiacritics(student.name), confidence: 0.9, needsReview: false, regions: [] }
      : { nameText: "", confidence: 0, needsReview: true, regions: [] },
    status: "recognizing",
    pages: [
      {
        page_number: 1,
        image_ref: `upload-${Date.now()}`,
        file_name: file.name,
        image_url: URL.createObjectURL(file),
      },
    ],
    questions: [],
    updatedAt: now(),
  };
  state.submissions.push(submission);

  const answers = exam.id === "exam-gq3"
    ? GQ3_ANSWER_SETS[state.submissions.length % GQ3_ANSWER_SETS.length]
    : exam.questions.map((q) => q.reference_answer);
  const failure = file.size < UNREADABLE_BELOW_BYTES
    ? { code: "IMAGE_UNREADABLE", message: "Ảnh quá mờ hoặc quá nhỏ, AI không đọc được chữ.", retryable: false }
    : undefined;
  enqueueRecognition(submission.id, { answers, failure, autoGrade: options?.autoGrade ?? true });
  return clone(submission);
}

async function retryRecognition(submissionId: string): Promise<Submission> {
  await wait(400);
  const submission = findSubmission(submissionId);
  if (submission.status !== "recognition_failed") invalidState("Bài này không bị lỗi nhận diện.");
  const exam = findExam(submission.examId);
  submission.status = "recognizing";
  delete submission.error;
  submission.questions = [];
  submission.updatedAt = now();
  retryRecognitionJob(submission.id, exam?.questions.map((q) => q.reference_answer) ?? []);
  return clone(submission);
}

async function requestGrading(submissionId: string): Promise<Submission> {
  await wait(400);
  const submission = findSubmission(submissionId);
  if (submission.status !== "recognized") invalidState("Bài này không ở bước chờ chấm.");
  submission.status = "grading";
  submission.updatedAt = now();
  enqueueGrading(submission);
  return clone(submission);
}

async function updateQuestion(submissionId: string, questionId: string, patch: QuestionPatch): Promise<Submission> {
  await wait(300);
  const submission = findSubmission(submissionId);
  ensureEditable(submission, true);
  const review = findReview(submission, questionId);
  if (submission.status === "recognized" && (patch.points !== undefined || patch.feedback !== undefined)) {
    throw new ApiError({
      code: "NOT_GRADED",
      message: "Bài chưa được chấm. Yêu cầu AI chấm trước khi sửa điểm.",
      retryable: false,
    });
  }

  if (patch.text !== undefined && patch.text !== review.text) {
    review.text = patch.text;
    review.textCorrected = true;
    review.segments = patch.text ? [{ text: patch.text }] : [];
  }
  if (patch.points !== undefined) review.points = patch.points;
  if (patch.feedback !== undefined) review.feedback = patch.feedback;
  if (patch.reviewed) {
    review.uncertainWords = [];
    review.matchNeedsReview = false;
  }
  review.editedByTeacher = review.points !== review.aiPoints || review.feedback !== review.aiFeedback;
  submission.updatedAt = now();
  return clone(submission);
}

async function regradeQuestion(submissionId: string, questionId: string, text: string): Promise<Submission> {
  await wait(900);
  const submission = findSubmission(submissionId);
  ensureEditable(submission);
  if (!text.trim()) {
    throw new ApiError({ code: "EMPTY_ANSWER", message: "Chưa có chữ để chấm. Nhập câu trả lời trước.", retryable: false });
  }
  regrade(submission, findReview(submission, questionId), text.trim());
  submission.updatedAt = now();
  return clone(submission);
}

async function reassignAnswer(submissionId: string, questionId: string, targetQuestionId: string): Promise<Submission> {
  await wait(900);
  const submission = findSubmission(submissionId);
  ensureEditable(submission, true);
  const from = findReview(submission, questionId);
  const to = findReview(submission, targetQuestionId);
  if (submission.status === "recognized") {
    // Chưa chấm: chỉ đổi chỗ phần nhận diện, AI chấm sau khi giáo viên yêu cầu.
    [from.text, to.text] = [to.text, from.text];
    [from.textConfidence, to.textConfidence] = [to.textConfidence, from.textConfidence];
    [from.regions, to.regions] = [to.regions, from.regions];
    [from.uncertainWords, to.uncertainWords] = [to.uncertainWords, from.uncertainWords];
    for (const review of [from, to]) {
      review.segments = review.text ? [{ text: review.text }] : [];
      review.textCorrected = false;
      review.matchNeedsReview = false;
    }
    submission.updatedAt = now();
    return clone(submission);
  }
  const fromText = from.text;
  const toText = to.text;
  [from.textConfidence, to.textConfidence] = [to.textConfidence, from.textConfidence];
  [from.regions, to.regions] = [to.regions, from.regions];
  regrade(submission, from, toText);
  regrade(submission, to, fromText);
  from.textCorrected = false;
  to.textCorrected = false;
  submission.updatedAt = now();
  return clone(submission);
}

/** Gán bài cho học viên. Nếu học viên đó đã có bài, hai bài đổi học viên cho nhau. */
async function assignStudent(submissionId: string, studentId: string): Promise<Submission[]> {
  await wait(400);
  const submission = findSubmission(submissionId);
  if (submission.status === "confirmed") {
    throw new ApiError({
      code: "SUBMISSION_LOCKED",
      message: "Bài đã xác nhận. Mở lại bài trước khi đổi học viên.",
      retryable: false,
    });
  }
  const exam = findExam(submission.examId);
  const student = students.find((s) => s.id === studentId && s.classroomId === exam?.classroomId);
  if (!student) {
    throw new ApiError({ code: "NOT_FOUND", message: "Học viên không thuộc lớp của bộ đề này.", retryable: false });
  }

  const changed = [submission];
  if (submission.studentId !== studentId) {
    const other = db().submissions.find(
      (s) => s.id !== submission.id && s.examId === submission.examId && s.studentId === studentId,
    );
    if (other) {
      if (other.status === "confirmed") {
        throw new ApiError({
          code: "STUDENT_LOCKED",
          message: `Bài của ${student.name} đã xác nhận. Mở lại bài đó trước khi đổi.`,
          retryable: false,
        });
      }
      other.studentId = submission.studentId;
      other.studentMatch = { ...(other.studentMatch ?? { nameText: "", confidence: 0, regions: [] }), needsReview: true };
      other.updatedAt = now();
      changed.push(other);
    }
    submission.studentId = studentId;
  }
  if (submission.studentMatch) submission.studentMatch.needsReview = false;
  submission.updatedAt = now();
  return clone(changed);
}

async function confirmSubmission(submissionId: string): Promise<Submission> {
  await wait(500);
  const submission = findSubmission(submissionId);
  ensureEditable(submission);
  if (!submission.studentId) {
    throw new ApiError({
      code: "STUDENT_REQUIRED",
      message: "Bài chưa ghép với học viên. Chọn học viên trước khi xác nhận.",
      retryable: false,
    });
  }
  const missing = submission.questions.filter((q) => q.points === null);
  if (missing.length) {
    throw new ApiError({ code: "MISSING_POINTS", message: "Còn câu chưa có điểm.", retryable: false });
  }
  submission.status = "confirmed";
  submission.confirmed = {
    points: submission.questions.reduce((sum, q) => sum + (q.points ?? 0), 0),
    at: now(),
  };
  submission.updatedAt = now();
  return clone(submission);
}

async function reopenSubmission(submissionId: string): Promise<Submission> {
  await wait(400);
  const submission = findSubmission(submissionId);
  submission.status = "in_review";
  delete submission.confirmed;
  submission.updatedAt = now();
  return clone(submission);
}

async function deleteSubmission(submissionId: string): Promise<void> {
  await wait(300);
  const state = db();
  state.submissions = state.submissions.filter((s) => s.id !== submissionId);
  state.jobs = state.jobs.filter((j) => j.submissionId !== submissionId);
}

let examSequence = 0;

function newId(prefix: string) {
  examSequence += 1;
  return `${prefix}-${Date.now().toString(36)}-${examSequence}`;
}

function invalid(message: string): never {
  throw new ApiError({ code: "VALIDATION_ERROR", message, retryable: false });
}

/** Kiểm tra như Backend sẽ làm. Câu thiếu đáp án mẫu hoặc rubric vẫn lưu được, chỉ chưa chấm được. */
function validateExamInput(input: ExamInput) {
  if (!classrooms.some((c) => c.id === input.classroomId)) invalid("Lớp không tồn tại.");
  if (!input.title.trim()) invalid("Bộ đề cần có tên.");
  input.questions.forEach((q, i) => {
    const label = `Câu ${i + 1}`;
    if (!q.prompt.trim()) invalid(`${label} chưa có nội dung đề.`);
    if (!(q.max_points > 0)) invalid(`${label} cần điểm tối đa lớn hơn 0.`);
    if (q.rubric) {
      if (!q.rubric.criteria.length) invalid(`${label}: rubric cần ít nhất một tiêu chí.`);
      if (q.rubric.criteria.some((c) => !c.description.trim() || !(c.max_points > 0))) {
        invalid(`${label}: mỗi tiêu chí cần mô tả và điểm lớn hơn 0.`);
      }
      const sum = q.rubric.criteria.reduce((total, c) => total + c.max_points, 0);
      if (sum !== q.max_points) invalid(`${label}: tổng điểm các tiêu chí phải bằng điểm tối đa của câu.`);
    }
  });
}

function ensureExamUnlocked(examId: string) {
  if (db().submissions.some((s) => s.examId === examId)) {
    throw new ApiError({
      code: "EXAM_LOCKED",
      message: "Bộ đề đã có bài nộp nên không sửa hoặc xóa được. Nhân bản bộ đề để soạn bản mới.",
      retryable: false,
    });
  }
}

function buildRubric(input: QuestionInput, previous: Question | undefined): Rubric | null {
  if (!input.rubric) return null;
  const criteria = input.rubric.criteria.map((c) => ({
    id: c.id ?? newId("criterion"),
    description: c.description.trim(),
    max_points: c.max_points,
  }));
  const old = previous?.rubric;
  if (!old) return { id: newId("rubric"), version: 1, criteria };
  const same = JSON.stringify(old.criteria) === JSON.stringify(criteria);
  return { id: old.id, version: same ? old.version : old.version + 1, criteria };
}

function buildExam(examId: string, input: ExamInput, previous?: Exam): Exam {
  return {
    id: examId,
    classroomId: input.classroomId,
    title: input.title.trim(),
    questions: input.questions.map((q, i) => {
      const old = q.id ? previous?.questions.find((p) => p.id === q.id) : undefined;
      const question: Question = {
        id: old?.id ?? newId(`${examId}-q`),
        number: i + 1,
        kind: q.kind,
        prompt: q.prompt.trim(),
        reference_answer: q.reference_answer.trim(),
        max_points: q.max_points,
        rubric: buildRubric(q, old),
      };
      if (q.hint?.trim()) question.hint = q.hint.trim();
      return question;
    }),
  };
}

async function createExam(input: ExamInput): Promise<Exam> {
  await wait(500);
  validateExamInput(input);
  const exam = buildExam(newId("exam"), input);
  exams.push(exam);
  return clone(exam);
}

async function updateExam(examId: string, input: ExamInput): Promise<Exam> {
  await wait(500);
  const index = exams.findIndex((e) => e.id === examId);
  if (index < 0) throw new ApiError({ code: "NOT_FOUND", message: "Không tìm thấy bộ đề.", retryable: false });
  ensureExamUnlocked(examId);
  validateExamInput(input);
  const exam = buildExam(examId, input, exams[index]);
  exams[index] = exam;
  return clone(exam);
}

async function deleteExam(examId: string): Promise<void> {
  await wait(400);
  const index = exams.findIndex((e) => e.id === examId);
  if (index < 0) throw new ApiError({ code: "NOT_FOUND", message: "Không tìm thấy bộ đề.", retryable: false });
  ensureExamUnlocked(examId);
  exams.splice(index, 1);
}

// ---- Lớp và học viên ----

function findClassroom(classroomId: string): Classroom {
  const classroom = classrooms.find((c) => c.id === classroomId);
  if (!classroom) throw new ApiError({ code: "NOT_FOUND", message: "Không tìm thấy lớp.", retryable: false });
  return classroom;
}

function validateClassroom(input: ClassroomInput, exceptId?: string): ClassroomInput {
  const code = input.code.trim().replace(/\s+/g, " ");
  const name = input.name.trim().replace(/\s+/g, " ");
  if (!code) invalid("Lớp cần có mã lớp.");
  if (code.length > 20) invalid("Mã lớp dài tối đa 20 ký tự.");
  if (!name) invalid("Lớp cần có tên.");
  const taken = classrooms.some((c) => c.id !== exceptId && c.code.toLowerCase() === code.toLowerCase());
  if (taken) {
    throw new ApiError({ code: "CLASSROOM_CODE_TAKEN", message: `Đã có lớp mã ${code}. Chọn mã khác.`, retryable: false });
  }
  return { code, name };
}

function cleanStudentName(name: string): string {
  const clean = name.trim().replace(/\s+/g, " ");
  if (!clean) invalid("Tên học viên không được để trống.");
  if (clean.length > 100) invalid("Tên học viên dài tối đa 100 ký tự.");
  return clean;
}

async function createClassroom(input: ClassroomInput): Promise<Classroom> {
  await wait(400);
  const classroom: Classroom = { id: newId("class"), ...validateClassroom(input) };
  classrooms.push(classroom);
  return clone(classroom);
}

async function updateClassroom(classroomId: string, input: ClassroomInput): Promise<Classroom> {
  await wait(400);
  const classroom = findClassroom(classroomId);
  Object.assign(classroom, validateClassroom(input, classroomId));
  return clone(classroom);
}

async function deleteClassroom(classroomId: string): Promise<void> {
  await wait(400);
  findClassroom(classroomId);
  if (exams.some((e) => e.classroomId === classroomId)) {
    throw new ApiError({
      code: "CLASSROOM_IN_USE",
      message: "Lớp đã có bộ đề nên không xóa được. Xóa các bộ đề của lớp trước.",
      retryable: false,
    });
  }
  classrooms.splice(classrooms.findIndex((c) => c.id === classroomId), 1);
  for (let i = students.length - 1; i >= 0; i -= 1) {
    if (students[i].classroomId === classroomId) students.splice(i, 1);
  }
}

async function addStudents(classroomId: string, names: string[]): Promise<Student[]> {
  await wait(450);
  findClassroom(classroomId);
  if (!names.length) invalid("Chưa có tên học viên nào để thêm.");
  const created = names.map((name) => ({ id: newId("stu"), classroomId, name: cleanStudentName(name) }));
  students.push(...created);
  return clone(created);
}

async function renameStudent(studentId: string, name: string): Promise<Student> {
  await wait(350);
  const student = students.find((s) => s.id === studentId);
  if (!student) throw new ApiError({ code: "NOT_FOUND", message: "Không tìm thấy học viên.", retryable: false });
  student.name = cleanStudentName(name);
  return clone(student);
}

async function deleteStudent(studentId: string): Promise<void> {
  await wait(350);
  const index = students.findIndex((s) => s.id === studentId);
  if (index < 0) throw new ApiError({ code: "NOT_FOUND", message: "Không tìm thấy học viên.", retryable: false });
  if (db().submissions.some((s) => s.studentId === studentId)) {
    throw new ApiError({
      code: "STUDENT_IN_USE",
      message: `${students[index].name} đã có bài nộp nên không xóa được.`,
      retryable: false,
    });
  }
  students.splice(index, 1);
}

async function getClassResults(classroomId: string): Promise<ClassResult[]> {
  await wait(350);
  findClassroom(classroomId);
  const classExams = new Map(exams.filter((e) => e.classroomId === classroomId).map((e) => [e.id, e]));
  return db()
    .submissions.filter((s) => s.status === "confirmed" && s.confirmed && s.studentId && classExams.has(s.examId))
    .map((s) => ({
      submissionId: s.id,
      examId: s.examId,
      studentId: s.studentId!,
      points: s.confirmed!.points,
      maxPoints: classExams.get(s.examId)!.questions.reduce((sum, q) => sum + q.max_points, 0),
      confirmedAt: s.confirmed!.at,
    }));
}

export const mockApi: ApiClient = {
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
};

/** Tài khoản dùng thử hiển thị ở trang đăng nhập, chỉ khi chạy giả lập. */
export const MOCK_DEMO_ACCOUNT = { ...DEMO_ACCOUNT };
