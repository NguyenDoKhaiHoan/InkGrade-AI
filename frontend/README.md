# Frontend

Ứng dụng giáo viên dùng React, TypeScript, Vite, Tailwind CSS và React Router. Giao diện theo phương án D, "Bản chốt: luồng A, trình bày C": giáo viên chấm ngay trên tờ bài làm. Bấm vào nét bút đỏ để sửa điểm, nhận xét hoặc chữ AI đọc được.

Luồng giáo viên: tạo lớp và nhập danh sách học viên, soạn bộ đề, tải ảnh bài làm, duyệt chữ AI đọc (tùy chọn), duyệt điểm AI đề xuất, xác nhận, rồi xem kết quả theo bộ đề hoặc cả lớp.

Nút "Ảnh gốc" trên thanh công cụ hiện ảnh học viên nộp, kèm khung từng vùng chữ AI nhận diện. Bấm vào một khung để mở câu đó trên tờ chấm. Khung sửa một câu có ảnh cắt đúng vùng chữ của câu trả lời, để giáo viên so với chữ AI đọc. Đầu tờ bài cho biết AI ghép bài với học viên nào, và giáo viên có thể đổi học viên tại đó.

Chạy với Node.js 22.12+ trên nhánh 22 LTS trong `frontend/`.

```sh
npm ci
npm run dev
npm run build
```

Tài khoản dùng thử: `giaovien@inkgrade.demo` / `inkgrade`. Trang đăng nhập có nút điền sẵn.

Trong mục **Nhận diện**, tải ảnh hoặc PDF bài làm, thêm đề gốc nếu có rồi bấm **Nhận diện**. FastAPI tự đọc bố cục và dùng đề gốc để đối chiếu khi đọc được thông tin cần thiết. OCR hoạt động với tài khoản thử trên giao diện. [Cấu hình Backend OCR](../computer-vision/annotation-tool/README.md)

## Dữ liệu giả lập

Mặc định giao diện chạy trên dữ liệu trong bộ nhớ tại `src/services/mock/`. Mọi dữ liệu là tổng hợp và mất khi tải lại trang. Xem mục [Nối Backend](#nối-backend) để chuyển sang API thật.

| Tình huống mẫu | Cách tạo |
| --- | --- |
| Câu trả lời có lệnh gửi cho AI (prompt injection) | Bài của Nguyễn Minh Anh, câu 5. Giáo viên phải tự cho điểm. |
| Chữ AI đọc chưa chắc | Nguyễn Minh Anh câu 4, Trần Quốc Bảo câu 1 và 3. |
| AI ghép nhầm câu trả lời với câu hỏi | Bùi Thanh Tâm câu 3 và 4. Sửa bằng ô "Câu trả lời này thuộc". |
| Đang nhận diện, tự mở khi xong | Võ Ngọc Lan lúc mới tải trang, hoặc mọi ảnh vừa tải lên. |
| AI chưa chắc tên học viên | Bài của Phạm Gia Huy (tên đọc được "Pham Gia Hu"). |
| AI không ghép được học viên | Bài "Chưa rõ học viên", tên viết trên bài là "Gia Bao". Chọn học viên ở đầu tờ bài. |
| Đổi học viên cho nhau | Chọn một học viên đã có bài chưa xác nhận: hai bài đổi học viên. Học viên có bài đã xác nhận bị khóa trong danh sách. |
| Ảnh không đọc được | Tải ảnh nhỏ hơn 20 KB. |
| Tệp bị từ chối | Tải tệp không phải JPG, PNG, WebP hoặc lớn hơn 15 MB. |
| Bộ đề chưa sẵn sàng | Vocabulary Quiz 2 thiếu rubric câu 2. Bấm "Bổ sung bộ đề" để thêm rubric. |
| Bộ đề bị khóa sửa | Grammar Quiz 3 đã có bài nộp, chỉ xem và nhân bản được. |
| Nhận diện lỗi tạm thời, nhận diện lại | Bài của Tạ Thu Trang. Bấm "Nhận diện lại ảnh này": lần này đọc được. Ảnh nhỏ hơn 20 KB vẫn lỗi lại khi nhận diện lại. |
| Duyệt chữ trước khi chấm | Bài của Lâm Gia Bảo (chữ "pley" AI đọc chưa chắc) và Cao Thùy Dung. Sửa chữ, rồi bấm "Yêu cầu AI chấm bài này", hoặc "Yêu cầu AI chấm cả N bài" ở danh sách. Ảnh tải lên với ô "Duyệt chữ AI đọc trước khi chấm" cũng dừng ở bước này. |
| Kết quả cả lớp qua nhiều bộ đề | Trang Kết quả, chế độ "Cả lớp, mọi bộ đề". Grammar Quiz 2 của lớp ENG101 đã chấm xong (30/32), Reading & Writing 1 của lớp ENG102 có 9/12 bài. |
| Lớp và học viên | Trang Lớp học. Lớp đã có bộ đề không xóa được. Học viên đã có bài nộp không xóa được. Nhập danh sách bỏ qua dòng tiêu đề, cột số thứ tự và tên đã có trong lớp. |

Bộ chấm giả lập trong `mock/grader.ts` chỉ so khớp từ với đáp án mẫu, để giao diện có dữ liệu thay đổi khi giáo viên sửa OCR và chấm lại.

Ảnh gốc của bài mẫu do `mock/paper.ts` vẽ bằng canvas, nên khung vùng chữ khớp đúng chữ trên ảnh. Bài tải lên trong bản giả lập hiện chính ảnh đã chọn nhưng không có khung, vì bản giả lập không thật sự nhận diện ảnh. Bản giả lập gán ảnh tải lên cho học viên tiếp theo chưa nộp bài. Khi mọi học viên đã có bài, ảnh mới thành bài chưa rõ học viên.

## Cấu trúc

| Thư mục | Nội dung |
| --- | --- |
| `features/auth` | Đăng nhập. |
| `features/classrooms` | Tạo, sửa, xóa lớp. Thêm, đổi tên, xóa học viên. Nhập danh sách từ chữ dán vào hoặc tệp CSV, TXT (`roster.ts`). |
| `features/exams` | Chọn lớp và bộ đề, xem câu hỏi, đáp án mẫu và rubric. Soạn, sửa, nhân bản và xóa bộ đề (`ExamEditorPage`, `QuestionCard`, `examDraft.ts`). |
| `features/submissions` | Hộp thoại tải ảnh, kèm trạng thái gửi, lỗi và thử lại. |
| `features/recognition` | Chữ viết tay, sửa chữ AI đọc, sửa liên kết câu hỏi, tải ảnh gốc, xem ảnh gốc có khung vùng chữ, ảnh cắt theo vùng. |
| `features/grading` | Màn chấm theo phương án D: danh sách bài, tờ bài làm, con dấu điểm, khung sửa tại dòng, đổi học viên, cảnh báo an toàn, thanh xác nhận. Bước duyệt chữ trước khi chấm và nhận diện lại bài lỗi. |
| `features/results` | Kết quả theo bộ đề (`ExamResults`): điểm từng câu, bộ lọc, tải CSV. Kết quả cả lớp (`ClassResults`): mỗi học viên một dòng, mỗi bộ đề một cột, trung bình, tải CSV. |
| `layouts`, `routes` | Khung trang có header và điều hướng `/login`, `/classes`, `/exams`, `/exams/new`, `/exams/:examId/edit`, `/grading/:submissionId`, `/results` (thêm `?view=class&classroom=` cho kết quả cả lớp). |
| `stores` | Phiên đăng nhập, danh mục lớp và đề, danh sách bài làm. Danh sách bài tự cập nhật lại sau mỗi 1,5 giây khi còn bài đang nhận diện hoặc chấm. |
| `services`, `types` | Lớp API (giả lập hoặc HTTP), bộ chuyển đổi dữ liệu và kiểu dữ liệu. Xem [Nối Backend](#nối-backend). |
| `components`, `hooks`, `utils` | Nút, bộ tăng giảm điểm, trạng thái tải và lỗi, định dạng số và giờ, tải CSV. `Skeleton` vẽ khung xương cùng bố cục với từng trang khi đang tải dữ liệu; việc đang chạy (AI nhận diện, tải ảnh lên) vẫn dùng vòng xoay kèm câu mô tả. `ErrorBoundary` bắt lỗi khi vẽ giao diện ở hai tầng: trong trang (header vẫn còn, chuyển trang thì tự hết lỗi) và ngoài cùng ứng dụng. |

Token màu và font của phương án D nằm trong `@theme` của [styles.css](src/styles.css).

## Nối Backend

Màn hình chỉ gọi [services/api.ts](src/services/api.ts). File này chọn bản giả lập hoặc bản HTTP theo biến môi trường, nên khi đổi nguồn dữ liệu không phải sửa màn hình nào.

```sh
cp .env.example .env.local   # rồi đặt VITE_USE_MOCK=false
npm run dev                  # "/api/..." được proxy tới http://127.0.0.1:8000
```

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `VITE_USE_MOCK` | Dev dùng mock, build dùng API thật | `false` để nối backend khi dev. `true` để build riêng cho kiểm thử mock. |
| `VITE_API_BASE_URL` | `/api` | Tiền tố URL của API. Đặt URL đầy đủ nếu không qua proxy; khi đó Backend phải bật CORS. |
| `VITE_API_PROXY_TARGET` | `http://127.0.0.1:8000` | Địa chỉ Backend mà proxy `/api` của `npm run dev` chuyển tới. |

| File | Vai trò |
| --- | --- |
| [services/client.ts](src/services/client.ts) | Giao diện chung `ApiClient` mà cả hai bản cùng thực hiện, cùng kiểm tra ảnh trước khi tải. |
| [services/httpApi.ts](src/services/httpApi.ts) | Bản gọi Backend. Sửa đường dẫn tại đây khi OpenAPI chốt route. |
| [services/http.ts](src/services/http.ts) | `fetch` dùng chung: gắn `Authorization: Bearer`, đổi mọi lỗi về `ApiError`, báo hết phiên khi nhận 401. |
| [services/mappers.ts](src/services/mappers.ts), [types/dto.ts](src/types/dto.ts) | Dạng dữ liệu Backend (snake_case) và cách chuyển sang kiểu giao diện. Sửa tại đây khi contract đổi. |
| [services/errors.ts](src/services/errors.ts) | Câu báo lỗi tiếng Việt theo `error.code`. |
| [services/mock/mockApi.ts](src/services/mock/mockApi.ts) | Bản giả lập, được `api.ts` nạp bằng import động. Khi `VITE_USE_MOCK=false` nhánh này bị bỏ lúc build nên bản build không chứa dữ liệu giả lập. |

Lỗi được đọc theo [error-response.json](../contracts/examples/error-response.json) `{ "error": { code, message, retryable } }`, hoặc dạng mặc định của FastAPI `{ "detail": ... }`. Khi chỉ có mã HTTP, giao diện tự đặt mã: 401 `SESSION_EXPIRED`, 403 `FORBIDDEN`, 404 `NOT_FOUND`, 409 `CONFLICT`, 413 `FILE_TOO_LARGE`, 422 `VALIDATION_ERROR`, 5xx `SERVER_ERROR`. Nhận 401 ở request đã đăng nhập thì giao diện đăng xuất và báo phiên hết hạn.

### Endpoint Frontend cần (đề xuất, chờ Backend xác nhận)

Đường dẫn tính sau `VITE_API_BASE_URL`. Dạng dữ liệu chi tiết nằm trong [types/dto.ts](src/types/dto.ts).

| Thao tác | Request | Response |
| --- | --- | --- |
| Đăng nhập | `POST /auth/login` `{ email, password }` | `{ access_token, teacher: { id, name, email } }`. Sai thông tin trả 401. |
| Đăng xuất | `POST /auth/logout` | 204. Không bắt buộc; lỗi bị bỏ qua. |
| Lớp, đề, học viên | `GET /classrooms`, `GET /exams`, `GET /students` | `ClassroomDto[]`, `ExamDto[]` (kèm `questions[]` và `rubric`), `StudentDto[]` của giáo viên đang đăng nhập. |
| Thống kê bộ đề | `GET /exams/summaries` | `[{ exam_id, roster_size, submitted, confirmed, processing }]`. `processing` (đề xuất mới) là số bài đang `recognizing` hoặc `grading`. Giao diện dùng nó để báo số bài AI đã đọc xong (`submitted − processing`). Backend chưa gửi trường này thì giao diện vẫn chạy, chỉ báo số bài đã nhận. |
| Danh sách bài | `GET /exams/{exam_id}/submissions` | `SubmissionDto[]`. Giao diện hỏi lại sau mỗi 1,5 giây khi còn bài `recognizing` hoặc `grading`. |
| Tải ảnh | `POST /exams/{exam_id}/submissions`, multipart, trường `file` và `auto_grade` (`"true"` hoặc `"false"`) | `SubmissionDto` với `status: "recognizing"`. `auto_grade=false`: đọc xong thì dừng ở `recognized`, chờ giáo viên yêu cầu chấm. Backend bỏ qua trường này thì giao diện vẫn chạy, bài đi thẳng sang chấm. |
| Nhận diện lại | `POST /submissions/{id}/recognize` | `SubmissionDto` với `status: "recognizing"`, dùng lại chính ảnh đã tải và cùng giá trị `auto_grade`. Bài không ở `recognition_failed` trả 409 `INVALID_STATE`. |
| Yêu cầu chấm | `POST /submissions/{id}/grade` | `SubmissionDto` với `status: "grading"`. AI chấm theo chữ hiện có trong bài, gồm chữ giáo viên đã sửa trong `reviews[]`. Bài không ở `recognized` trả 409 `INVALID_STATE`. Giao diện gọi route này từng bài, kể cả khi bấm chấm cả loạt. |
| Sửa một câu | `PATCH /submissions/{id}/questions/{question_id}` `{ answer_text?, points?, feedback?, reviewed? }` | `SubmissionDto`. Bài `recognized` chỉ nhận `answer_text` và `reviewed`. |
| Chấm lại một câu | `POST /submissions/{id}/questions/{question_id}/regrade` `{ answer_text }` | `SubmissionDto` |
| Sửa ghép câu | `POST /submissions/{id}/questions/{question_id}/reassign` `{ target_question_id }` | `SubmissionDto`, đã chấm lại hai câu đổi chỗ. Bài `recognized` chỉ đổi chỗ phần nhận diện, chưa chấm. |
| Đổi học viên | `PUT /submissions/{id}/student` `{ student_id }` | `SubmissionDto[]`: bài vừa đổi, và bài trước đó của học viên được chọn nếu có. Hai bài đổi học viên cho nhau; bài kia đặt `student_match.needs_review: true`. Bài đã xác nhận, hoặc học viên đã có bài đã xác nhận, trả 409. |
| Xác nhận | `POST /submissions/{id}/confirm` | `SubmissionDto` với `status: "confirmed"`, `confirmed_points`, `confirmed_at`. Bài chưa có học viên trả lỗi `STUDENT_REQUIRED`. |
| Mở lại | `POST /submissions/{id}/reopen` | `SubmissionDto` với `status: "in_review"`. |
| Xóa bài | `DELETE /submissions/{id}` | 204 |
| Tạo bộ đề | `POST /exams` `ExamInputDto` | `ExamDto`, kèm id mới của câu hỏi, rubric và tiêu chí. |
| Sửa bộ đề | `PUT /exams/{exam_id}` `ExamInputDto` | `ExamDto`. Gửi toàn bộ câu hỏi theo thứ tự. Câu có `id` là câu cũ, câu không có `id` là câu mới, câu cũ vắng mặt là câu bị xóa. Bộ đề đã có bài nộp trả 409 `EXAM_LOCKED`. |
| Xóa bộ đề | `DELETE /exams/{exam_id}` | 204. Bộ đề đã có bài nộp trả 409 `EXAM_LOCKED`. |
| Tạo lớp | `POST /classrooms` `{ code, name }` | `ClassroomDto`. Mã lớp trùng (không phân biệt hoa thường) trả 409 `CLASSROOM_CODE_TAKEN`. |
| Sửa lớp | `PUT /classrooms/{id}` `{ code, name }` | `ClassroomDto` |
| Xóa lớp | `DELETE /classrooms/{id}` | 204, xóa luôn học viên của lớp. Lớp đã có bộ đề trả 409 `CLASSROOM_IN_USE`. |
| Thêm học viên | `POST /classrooms/{id}/students` `{ students: [{ name }] }` | `StudentDto[]` vừa tạo, theo thứ tự gửi. Dùng cho cả thêm một bạn và nhập cả danh sách (tối đa 200 tên mỗi lần). Frontend đã bỏ tên trống, tên lặp và tên đã có trong lớp. |
| Đổi tên học viên | `PATCH /students/{id}` `{ name }` | `StudentDto` |
| Xóa học viên | `DELETE /students/{id}` | 204. Học viên đã có bài nộp trả 409 `STUDENT_IN_USE`. |
| Kết quả cả lớp | `GET /classrooms/{id}/results` | `[{ submission_id, exam_id, student_id, confirmed_points, max_points, confirmed_at }]`, chỉ gồm bài `confirmed` đã có học viên, của mọi bộ đề trong lớp. |

`ExamInputDto` là `{ classroom_id, title, questions: [{ id?, number, kind, prompt, hint, reference_answer, max_points, rubric: { criteria: [{ id?, description, max_points }] } | null }] }`. Frontend đã kiểm tra trước khi gửi: tên bộ đề không trống, câu điền từ có `___`, điểm từ 0,5 tới 100 theo bước 0,5, và `max_points` của câu bằng tổng điểm các tiêu chí. Backend vẫn nên kiểm tra lại và trả 422 khi sai. Khi tiêu chí của một câu thay đổi, Backend tăng `rubric.version`. Bộ đề lưu được khi còn câu thiếu đáp án mẫu hoặc rubric. Màn Bộ đề chặn chấm bộ đề đó cho tới khi đủ.

`SubmissionDto` gói kết quả mới nhất của từng bước. `recognition` có dạng [recognition-response.json](../contracts/examples/recognition-response.json). `grading[]` gồm từng [grading-response.json](../contracts/examples/grading-response.json) theo câu. `reviews[]` là phần giáo viên đã sửa. `status` là một trong `recognizing`, `recognition_failed`, `recognized`, `grading`, `in_review`, `confirmed`. `recognized` nghĩa là đã có `recognition` nhưng chưa có `grading`. `error.retryable: true` trên bài `recognition_failed` (ví dụ dịch vụ nhận diện quá thời gian) làm giao diện đưa nút "Nhận diện lại" lên đầu; `false` (ảnh mờ) thì đưa nút "Tải ảnh khác" lên đầu.

`student_id` là `null` khi AI chưa ghép được bài với học viên nào. Giao diện vẫn hiện bài đó trong danh sách, với tên "Chưa rõ học viên", và chặn xác nhận cho tới khi giáo viên chọn học viên.

Ảnh gốc lấy từ `pages[].image_url`. URL đầy đủ, ví dụ URL ký sẵn, được dùng trực tiếp. Đường dẫn tương đối được hiểu là đường dẫn API sau `VITE_API_BASE_URL` và được tải kèm header `Authorization`. Khung vùng chữ dùng `regions[].bbox` của recognition-response, tính bằng pixel của chính ảnh đó.

Ba trường mở rộng không có trong contract. Thiếu thì giao diện vẫn chạy, chỉ mất phần hiển thị tương ứng:

- `regions[].recognized_text.words[]` `{ text, confidence }` để tô các từ AI đọc chưa chắc.
- `grading[].answer_segments[]` `{ text, mark }` để vẽ nét bút đỏ (`circle`, `strike`, `wavy`).
- `student_match` `{ name_text, confidence, needs_review, region_ids? }` trên `SubmissionDto`: tên AI đọc trên bài, độ tin cậy khi ghép với học viên, và các vùng chứa tên để cắt ảnh.

## Còn chờ quyết định

- Chấm ngay hay chờ giáo viên duyệt chữ. Giao diện hỗ trợ cả hai: giáo viên chọn ở hộp tải ảnh (mặc định chấm ngay, lựa chọn được nhớ trên trình duyệt). Backend cần nhận `auto_grade` và route `/grade` nếu nhóm giữ bước duyệt chữ như [luồng giáo viên](../docs/business-workflows/README.md).
- Ai tạo lớp và học viên. Giao diện cho giáo viên tự tạo. Nếu trường nhập danh sách từ hệ thống khác, chỉ cần ẩn trang Lớp học; các route đọc vẫn dùng như cũ.
- Cách ghép ảnh với học viên. Giao diện giả định Backend tự ghép theo tên viết trên bài, và giáo viên sửa ở màn chấm. Nếu Backend muốn giáo viên chọn học viên ngay khi tải ảnh, `uploadSubmission` sẽ thêm tham số `studentId`.
- Quyền điều chỉnh sau khi xác nhận. Bản giả lập cho phép "Mở lại để điều chỉnh".
- Khóa sửa bộ đề. Frontend giả định bộ đề đã có bài nộp thì không sửa hoặc xóa được, chỉ nhân bản được, để điểm các bài đã chấm không bị lệch. Nếu nhóm cho sửa rubric rồi chấm lại các bài cũ, màn soạn đề sẽ cần thêm bước xác nhận chấm lại.
- Bài nhiều trang. Chế độ Ảnh gốc đã hiện được nhiều trang, nhưng hộp thoại tải ảnh vẫn tính mỗi ảnh là bài của một học viên.

Xem [testing](../testing/README.md) để chạy Playwright trên bản build.
