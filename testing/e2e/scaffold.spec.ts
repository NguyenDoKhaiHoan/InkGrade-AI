import { expect, test } from "@playwright/test";

for (const withOriginal of [false, true]) {
  test(`nhận diện bài làm ${withOriginal ? "có đề gốc" : "chỉ từ bài nộp"}`, async ({ page }) => {
    await page.route("**/api/cv/jobs", async (route) => {
      expect(route.request().method()).toBe("POST");
      const form = route.request().postData() ?? "";
      expect([...form.matchAll(/Content-Disposition: form-data; name="([^"]+)"/g)].map((match) => match[1]))
        .toEqual(withOriginal ? ["submission", "submission", "original"] : ["submission", "submission"]);
      expect(form).toContain("scan.png");
      expect(form.indexOf("scan.png")).toBeLessThan(form.indexOf("scan-next.png"));
      expect(form).not.toContain("discard.png");
      expect(form.includes("exam.pdf")).toBe(withOriginal);
      await route.fulfill({ status: 202, json: { job_id: "test-job" } });
    });
    let checks = 0;
    await page.route("**/api/cv/jobs/test-job", async (route) => {
      expect(route.request().method()).toBe("GET");
      if (++checks === 1) {
        await route.fulfill({ json: { status: "processing", processed_pages: 1, total_pages: 2 } });
        return;
      }
      if (withOriginal && checks === 2) {
        await route.abort();
        return;
      }
      await route.fulfill({
        json: {
          status: "completed",
          result: {
            document_id: "test-document",
            status: "review_required",
            processing_errors: [],
            pages: [{
              page_id: "test-document:p1",
              page_number: 1,
              processing_errors: [],
              review_reasons: [],
              ocr_lines: [],
              questions: [{
                candidate_id: "test-document:p1:q1",
                question_id: withOriginal ? "1" : null,
                question_text: null,
                raw_prediction: { detected_question_number: "1" },
                raw_recognized_answer: "The student answer",
                resolved_prediction: { answer_state: "answered", selected_options: [], canceled_options: [], ambiguous_options: [] },
                review_reasons: [],
              }],
            }],
          },
          previews: [],
        },
      });
    });
    if (!withOriginal) await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/");
    await page.getByRole("button", { name: "Dùng tài khoản thử" }).click();
    await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
    await page.getByRole("link", { name: "Nhận diện", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Nhận diện bài làm" })).toBeVisible();
    await expect(page.locator('input[type="file"]')).toHaveCount(2);
    await expect(page.getByRole("combobox")).toHaveCount(0);
    const recognizeButton = page.getByRole("button", { name: "Nhận diện", exact: true });
    const submissionInput = page.getByLabel("Tệp bài làm");
    const discard = { name: "discard.png", mimeType: "image/png", buffer: Buffer.from("test") };
    await expect(recognizeButton).toBeDisabled();
    await submissionInput.setInputFiles(discard);
    await page.getByRole("button", { name: "Xóa discard.png" }).click();
    await expect(recognizeButton).toBeDisabled();
    await submissionInput.setInputFiles([{ ...discard, name: "scan.png" }, discard]);
    await page.getByRole("button", { name: "Xóa discard.png" }).click();
    await expect(page.getByText("scan.png", { exact: true })).toBeVisible();
    await submissionInput.setInputFiles({ ...discard, name: "scan-next.png" });
    await page.getByLabel("Đề gốc (tùy chọn)").setInputFiles({ name: "exam.pdf", mimeType: "application/pdf", buffer: Buffer.from("test") });
    if (!withOriginal) {
      await page.getByRole("button", { name: "Xóa exam.pdf" }).click();
      await expect(page.getByText("exam.pdf", { exact: true })).toHaveCount(0);
    }
    await recognizeButton.click();
    await expect(page.getByRole("status").getByText("Đã xử lý 1/2 trang.")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Kết quả OCR cần kiểm tra" })).toBeVisible();
    await expect(page.getByRole("heading", { name: withOriginal ? "Câu 1" : "Câu 1 · cần đối chiếu", exact: true })).toBeVisible();
    await expect(page.getByRole("region", { name: "Kết quả nhận diện" })
      .getByText("The student answer", { exact: true })).toBeVisible();
    if (!withOriginal) {
      await page.route("**/api/grading/drafts", async (route) => {
        const request = route.request().postDataJSON();
        expect(request.recognition_job_id).toBe("test-job");
        const [item] = request.items;
        expect(item).toMatchObject({ candidate_id: "test-document:p1:q1", answer: "Corrected answer",
          kind: "fill_blank", references: ["Corrected answer"], max_points: 1 });
        await route.fulfill({ json: {
          rows: [{ id: item.id, label: item.label, suggested_points: item.reviewed ? 1 : null, max_points: 1,
            reason: item.reviewed ? "matches_key" : "ocr_review_required", criterion_scores: [] }],
          suggested_points: item.reviewed ? 1 : 0, scored_max_points: item.reviewed ? 1 : 0,
          max_points: 1, review_count: item.reviewed ? 0 : 1,
        } });
      });
      await page.getByRole("link", { name: "Qua chấm bài" }).click();
      await page.getByLabel("Dạng câu").selectOption("fill_blank");
      await page.getByLabel("Bài làm đã đọc").fill("Corrected answer");
      await page.getByLabel("Đáp án mẫu").fill("Corrected answer");
      await page.getByRole("button", { name: "Chấm nháp" }).click();
      await expect(page.getByText("Chờ đối chiếu bài làm")).toBeVisible();
      await expect(page.getByRole("button", { name: "Xác nhận điểm" })).toBeDisabled();
      await page.getByRole("checkbox", { name: "Đã đối chiếu bài làm" }).check();
      await page.getByRole("button", { name: "Chấm nháp" }).click();
      await expect(page.getByText("Khớp đáp án · Đề xuất 1")).toBeVisible();
      await page.getByRole("spinbutton", { name: "Điểm xác nhận Trang 1 · Câu 1" }).fill("0.5");
      await page.getByRole("button", { name: "Xác nhận điểm" }).click();
      await expect(page.getByText("Điểm đã xác nhận 0,5/1")).toBeVisible();
      const download = page.waitForEvent("download");
      await page.getByRole("button", { name: "Tải bảng điểm CSV" }).click();
      expect((await download).suggestedFilename()).toBe("inkgrade-diem-da-xac-nhan.csv");
    }
  });
}
