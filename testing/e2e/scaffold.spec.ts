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

test("khoanh vùng chữ rồi duyệt điểm tự luận theo từng tiêu chí", async ({ page }) => {
  const answer = {
    candidate_id: "paper:p1:writing-test",
    question_id: null,
    question_text: null,
    raw_prediction: { kind: "ruled_writing_task", selected_area: [.2, .3, .8, .6],
      answer_lines: [{ line_number: 1, text: "Social media helps us stay in touch.", needs_review: true }] },
    raw_recognized_answer: "Social media helps us stay in touch.",
    resolved_prediction: { answer_state: "answered", selected_options: [], canceled_options: [], ambiguous_options: [] },
    review_reasons: [],
  };
  await page.route("**/api/cv/jobs", (route) => route.fulfill({ status: 202, json: { job_id: "paper" } }));
  await page.route("**/api/cv/jobs/paper", (route) => route.fulfill({ json: {
    status: "completed", result: { document_id: "paper", status: "blocked", processing_errors: [], pages: [{
      page_id: "paper:p1", page_number: 1, ocr_lines: [], questions: [], processing_errors: [], review_reasons: [],
    }] }, previews: [{ page_number: 1, jpeg_base64: "" }],
  } }));
  await page.route("**/pages/1/source", (route) => route.fulfill({ contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="480" height="210"><rect width="480" height="210" fill="white"/></svg>' }));
  await page.route("**/pages/1/writing-region", async (route) => {
    const area = route.request().postDataJSON();
    expect(area.left).toBeCloseTo(.2, 1);
    expect(area.bottom).toBeCloseTo(.6, 1);
    expect(area.right).toBeCloseTo(.8, 1);
    await route.fulfill({ json: { candidate: answer } });
  });
  await page.route("**/api/grading/drafts", async (route) => {
    const [item] = route.request().postDataJSON().items;
    expect(item).toMatchObject({ kind: "written", candidate_id: answer.candidate_id, reviewed: true, max_points: 2,
      rubric: { criteria: [{ description: "Nội dung", max_points: 1 }, { description: "Diễn đạt", max_points: 1 }] } });
    await route.fulfill({ json: { suggested_points: 0, scored_max_points: 0, max_points: 2, review_count: 1,
      rows: [{ id: item.id, label: item.label, reason: "teacher_grading_required", max_points: 2, suggested_points: null,
        criterion_scores: [] }] } });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Dùng tài khoản thử" }).click();
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await page.getByRole("link", { name: "Nhận diện", exact: true }).click();
  await page.getByLabel("Tệp bài làm").setInputFiles({ name: "paper.png", mimeType: "image/png", buffer: Buffer.from("scan") });
  await page.getByRole("button", { name: "Nhận diện", exact: true }).click();
  await page.getByRole("button", { name: "Khoanh vùng tự luận" }).click();
  const canvas = page.getByRole("group", { name: /Vùng chọn/ });
  await canvas.scrollIntoViewIfNeeded();
  const box = (await canvas.boundingBox())!;
  await page.mouse.move(box.x+box.width*.2, box.y+box.height*.3);
  await page.mouse.down();
  await page.mouse.move(box.x+box.width*.8, box.y+box.height*.6);
  await page.mouse.up();
  await page.getByRole("button", { name: "Đọc vùng chữ" }).click();
  await expect(page.getByRole("heading", { name: "Bản chép vùng tự luận" })).toBeVisible();
  await expect(page.getByLabel("Bài làm đã đọc")).toHaveValue(answer.raw_recognized_answer);
  await page.getByRole("button", { name: "Thêm tiêu chí chấm" }).click();
  await page.getByLabel("Tiêu chí 1", { exact: true }).fill("Nội dung");
  await page.getByRole("button", { name: "Thêm tiêu chí chấm" }).click();
  await page.getByLabel("Tiêu chí 2", { exact: true }).fill("Diễn đạt");
  await page.getByRole("checkbox", { name: "Đã đối chiếu bài làm" }).check();
  await page.getByRole("button", { name: "Chấm nháp" }).click();
  const confirm = page.getByRole("button", { name: "Xác nhận điểm" });
  await expect(confirm).toBeDisabled();
  await page.getByRole("spinbutton", { name: /^Điểm Nội dung/ }).fill("0.75");
  await page.getByRole("spinbutton", { name: /^Điểm Diễn đạt/ }).fill("0.5");
  await confirm.click();
  await expect(page.getByText("Điểm đã xác nhận 1,25/2")).toBeVisible();
});
