import { expect, test } from "@playwright/test";

test("đăng nhập giao diện giáo viên và xem kết quả nhận diện", async ({ page }) => {
  await page.route("**/api/cv/recognize", async (route) => {
    expect(route.request().method()).toBe("POST");
    const form = route.request().postData() ?? "";
    expect([...form.matchAll(/Content-Disposition: form-data; name="([^"]+)"/g)].map((match) => match[1])).toEqual(["submission", "exam"]);
    expect(form).toContain("scan.png");
    expect(form).toContain('"id":"exam-gq2"');
    expect(form).toContain('"id":"gq2-q1","number":1');
    expect(form).not.toContain("reference_answer");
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
              question_id: "gq2-q1",
              question_text: null,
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
  await expect(page.locator('input[type="file"]')).toHaveCount(1);
  await page.getByLabel("Bộ đề", { exact: true }).selectOption("exam-gq2");
  await page.getByLabel("Tệp bài làm").setInputFiles({ name: "scan.png", mimeType: "image/png", buffer: Buffer.from("test") });
  await page.getByRole("button", { name: "Chạy nhận diện" }).click();
  await expect(page.getByRole("heading", { name: "Kết quả OCR cần kiểm tra" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Câu 1", exact: true })).toBeVisible();
  await expect(page.getByText("The student answer", { exact: true })).toBeVisible();
});
