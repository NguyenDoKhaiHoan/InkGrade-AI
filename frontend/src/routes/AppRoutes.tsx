import type { ReactNode } from "react";
import { Link, Navigate, Route, Routes, useLocation } from "react-router";
import { buttonClass } from "../components/Button";
import { EmptyState } from "../components/StatusViews";
import { LoginPage } from "../features/auth/LoginPage";
import { ClassesPage } from "../features/classrooms/ClassesPage";
import { ExamEditorPage } from "../features/exams/ExamEditorPage";
import { ExamsPage } from "../features/exams/ExamsPage";
import { GradingPage } from "../features/grading/GradingPage";
import { RecognitionPage } from "../features/recognition/RecognitionPage";
import { ResultsPage } from "../features/results/ResultsPage";
import { WorkspacePage } from "../features/workspace/WorkspacePage";
import { TeacherAnalytics, TeachingLibrary } from "../features/workspace/TeacherResources";
import { USE_MOCK } from "../config";
import { AppLayout } from "../layouts/AppLayout";
import { CatalogProvider } from "../stores/catalog";
import { useSession } from "../stores/session";

function RequireAuth({ children }: { children: ReactNode }) {
  const { teacher } = useSession();
  const location = useLocation();
  if (!teacher) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <>{children}</>;
}

function HomeRedirect() {
  const { examId } = useSession();
  return <Navigate to={USE_MOCK ? (examId ? "/grading" : "/exams") : "/workspace"} replace />;
}

function NotFoundPage() {
  return (
    <main id="noi-dung" className="px-5 sm:px-10">
      <EmptyState
        title="Không tìm thấy trang"
        action={
          <Link to="/" className={buttonClass("primary")}>
            Về trang chính
          </Link>
        }
      >
        Đường dẫn này không tồn tại.
      </EmptyState>
    </main>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <CatalogProvider>
              <AppLayout />
            </CatalogProvider>
          </RequireAuth>
        }
      >
        <Route index element={<HomeRedirect />} />
          <Route path="workspace" element={<WorkspacePage />} />
          <Route path="library" element={<TeachingLibrary />} />
          <Route path="analytics" element={<TeacherAnalytics />} />
        <Route path="classes" element={<ClassesPage />} />
        <Route path="exams" element={<ExamsPage />} />
        <Route path="exams/new" element={<ExamEditorPage />} />
        <Route path="exams/:examId/edit" element={<ExamEditorPage />} />
        <Route path="grading" element={<GradingPage />} />
        <Route path="grading/:submissionId" element={<GradingPage />} />
        <Route path="recognition" element={<RecognitionPage />} />
        <Route path="results" element={<ResultsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
