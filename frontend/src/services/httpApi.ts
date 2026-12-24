/**
 * Lớp API gọi Backend thật. Route và dạng dữ liệu là ĐỀ XUẤT của Frontend
 * (bảng endpoint trong frontend/README.md), chờ Backend chốt trong OpenAPI.
 * Khi route khác, chỉ sửa đường dẫn ở đây; dạng dữ liệu sửa ở types/dto.ts và mappers.ts.
 */
import type { Exam } from "../types";
import type {
  AddStudentsDto,
  AssignStudentDto,
  ClassResultDto,
  ClassroomDto,
  ClassroomInputDto,
  ExamDto,
  ExamSummaryDto,
  LoginResponseDto,
  StudentDto,
  StudentUpdateDto,
  SubmissionDto,
} from "../types/dto";
import type { ApiClient } from "./client";
import { validateImageFile } from "./client";
import { ApiError } from "./errors";
import { http } from "./http";
import {
  toClassResult,
  toClassroom,
  toExam,
  toExamInputDto,
  toExamSummary,
  toQuestionPatchDto,
  toStudent,
  toSubmission,
  toTeacher,
} from "./mappers";

/** Bộ đề đã tải, để xếp câu của bài làm theo thứ tự đề. */
const examCache = new Map<string, Exam>();

function mapSubmission(dto: SubmissionDto) {
  return toSubmission(dto, examCache.get(dto.exam_id));
}

const id = encodeURIComponent;

export const httpApi: ApiClient = {
  async login(email, password) {
    try {
      const dto = await http.post<LoginResponseDto>("/auth/login", {
        json: { email: email.trim(), password },
        auth: false,
      });
      return { teacher: toTeacher(dto.teacher), accessToken: dto.access_token };
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 400)) {
        throw new ApiError({ code: "INVALID_CREDENTIALS", message: error.message, retryable: false }, error.status);
      }
      throw error;
    }
  },

  async logout() {
    await http.post<void>("/auth/logout");
  },

  async getCatalog() {
    const [classrooms, exams, students] = await Promise.all([
      http.get<ClassroomDto[]>("/classrooms"),
      http.get<ExamDto[]>("/exams"),
      http.get<StudentDto[]>("/students"),
    ]);
    const mappedExams = exams.map(toExam);
    examCache.clear();
    for (const exam of mappedExams) examCache.set(exam.id, exam);
    return {
      classrooms: classrooms.map(toClassroom),
      exams: mappedExams,
      students: students.map(toStudent),
    };
  },

  async getExamSummaries() {
    const summaries = await http.get<ExamSummaryDto[]>("/exams/summaries");
    return summaries.map(toExamSummary);
  },

  async listSubmissions(examId) {
    const list = await http.get<SubmissionDto[]>(`/exams/${id(examId)}/submissions`);
    return list.map(mapSubmission);
  },

  async uploadSubmission(examId, file, options) {
    validateImageFile(file);
    const form = new FormData();
    form.append("file", file, file.name);
    form.append("auto_grade", String(options?.autoGrade ?? true));
    return mapSubmission(await http.post<SubmissionDto>(`/exams/${id(examId)}/submissions`, { form }));
  },

  async retryRecognition(submissionId) {
    return mapSubmission(await http.post<SubmissionDto>(`/submissions/${id(submissionId)}/recognize`));
  },

  async requestGrading(submissionId) {
    return mapSubmission(await http.post<SubmissionDto>(`/submissions/${id(submissionId)}/grade`));
  },

  async updateQuestion(submissionId, questionId, patch) {
    const dto = await http.patch<SubmissionDto>(`/submissions/${id(submissionId)}/questions/${id(questionId)}`, {
      json: toQuestionPatchDto(patch),
    });
    return mapSubmission(dto);
  },

  async regradeQuestion(submissionId, questionId, text) {
    const dto = await http.post<SubmissionDto>(`/submissions/${id(submissionId)}/questions/${id(questionId)}/regrade`, {
      json: { answer_text: text.trim() },
    });
    return mapSubmission(dto);
  },

  async reassignAnswer(submissionId, questionId, targetQuestionId) {
    const dto = await http.post<SubmissionDto>(`/submissions/${id(submissionId)}/questions/${id(questionId)}/reassign`, {
      json: { target_question_id: targetQuestionId },
    });
    return mapSubmission(dto);
  },

  async assignStudent(submissionId, studentId) {
    const body: AssignStudentDto = { student_id: studentId };
    const list = await http.put<SubmissionDto[]>(`/submissions/${id(submissionId)}/student`, { json: body });
    return list.map(mapSubmission);
  },

  async confirmSubmission(submissionId) {
    return mapSubmission(await http.post<SubmissionDto>(`/submissions/${id(submissionId)}/confirm`));
  },

  async reopenSubmission(submissionId) {
    return mapSubmission(await http.post<SubmissionDto>(`/submissions/${id(submissionId)}/reopen`));
  },

  async deleteSubmission(submissionId) {
    await http.delete<void>(`/submissions/${id(submissionId)}`);
  },

  async createExam(input) {
    const exam = toExam(await http.post<ExamDto>("/exams", { json: toExamInputDto(input) }));
    examCache.set(exam.id, exam);
    return exam;
  },

  async updateExam(examId, input) {
    const exam = toExam(await http.put<ExamDto>(`/exams/${id(examId)}`, { json: toExamInputDto(input) }));
    examCache.set(exam.id, exam);
    return exam;
  },

  async deleteExam(examId) {
    await http.delete<void>(`/exams/${id(examId)}`);
    examCache.delete(examId);
  },

  async createClassroom(input) {
    const body: ClassroomInputDto = { code: input.code.trim(), name: input.name.trim() };
    return toClassroom(await http.post<ClassroomDto>("/classrooms", { json: body }));
  },

  async updateClassroom(classroomId, input) {
    const body: ClassroomInputDto = { code: input.code.trim(), name: input.name.trim() };
    return toClassroom(await http.put<ClassroomDto>(`/classrooms/${id(classroomId)}`, { json: body }));
  },

  async deleteClassroom(classroomId) {
    await http.delete<void>(`/classrooms/${id(classroomId)}`);
  },

  async addStudents(classroomId, names) {
    const body: AddStudentsDto = { students: names.map((name) => ({ name: name.trim() })) };
    const list = await http.post<StudentDto[]>(`/classrooms/${id(classroomId)}/students`, { json: body });
    return list.map(toStudent);
  },

  async renameStudent(studentId, name) {
    const body: StudentUpdateDto = { name: name.trim() };
    return toStudent(await http.patch<StudentDto>(`/students/${id(studentId)}`, { json: body }));
  },

  async deleteStudent(studentId) {
    await http.delete<void>(`/students/${id(studentId)}`);
  },

  async getClassResults(classroomId) {
    const list = await http.get<ClassResultDto[]>(`/classrooms/${id(classroomId)}/results`);
    return list.map(toClassResult);
  },
};
