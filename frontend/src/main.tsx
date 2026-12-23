import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const root = document.getElementById("root");

if (!root) {
  throw new Error("Missing application root");
}

createRoot(root).render(
  <StrictMode>
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col justify-center px-6">
      <h1 className="text-4xl font-semibold tracking-tight">InkGrade AI</h1>
      <p className="mt-4 text-lg">Hệ thống hỗ trợ chấm bài kiểm tra tiếng Anh viết tay.</p>
    </main>
  </StrictMode>,
);
