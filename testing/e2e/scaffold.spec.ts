import { expect, test } from "@playwright/test";

for (const withOriginal of [false, true]) {
  test(`nhận diện bài làm ${withOriginal ? "có đề gốc" : "chỉ từ bài nộp"}`, async ({ page }) => {
    await page.route("**/api/cv/recognize", async (route) => {
      expect(route.request().method()).toBe("POST");
      const form = route.request().postData() ?? "";
      expect([...form.matchAll(/Content-Disposition: form-data; name="([^"]+)"/g)].map((match) => match[1])).toEqual(withOriginal ? ["submission", "original"] : ["submission"]);
      expect(form).toContain("scan.png");
      if (withOriginal) expect(form).toContain("exam.pdf");
      await route.fulfill({
        json: {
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
    await page.goto("/");
    await page.getByRole("button", { name: "Dùng tài khoản thử" }).click();
    await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
    await page.getByRole("link", { name: "Nhận diện", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Nhận diện bài làm" })).toBeVisible();
    await expect(page.locator('input[type="file"]')).toHaveCount(2);
    await expect(page.getByRole("combobox")).toHaveCount(0);
    await page.getByLabel("Tệp bài làm").setInputFiles({ name: "scan.png", mimeType: "image/png", buffer: Buffer.from("test") });
    if (withOriginal) await page.getByLabel("Đề gốc (tùy chọn)").setInputFiles({ name: "exam.pdf", mimeType: "application/pdf", buffer: Buffer.from("test") });
    await page.getByRole("button", { name: "Nhận diện", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Kết quả OCR cần kiểm tra" })).toBeVisible();
    await expect(page.getByRole("heading", { name: withOriginal ? "Câu 1" : "Câu 1 · cần đối chiếu", exact: true })).toBeVisible();
    await expect(page.getByText("The student answer", { exact: true })).toBeVisible();
  });
}
