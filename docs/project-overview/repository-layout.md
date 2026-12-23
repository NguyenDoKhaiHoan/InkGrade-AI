# Cây thư mục đợt khởi tạo

Workspace và repo GitHub ban đầu trống. 160 tệp trong bản khởi tạo đều được tạo mới. Cây dưới đây liệt kê toàn bộ thư mục cùng các tệp có nội dung. 100 tệp `.gitkeep` giữ các thư mục dành cho triển khai tiếp theo.

```text
InkGrade-AI/
├── .github/
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug.md
│   │   └── feature.md
│   ├── workflows/
│   │   └── scaffold.yml
│   └── pull_request_template.md
├── backend/
│   ├── app/
│   │   ├── common/
│   │   ├── core/
│   │   ├── database/
│   │   ├── integrations/
│   │   │   ├── computer_vision/
│   │   │   └── nlp/
│   │   ├── modules/
│   │   │   ├── answer_keys/
│   │   │   ├── auth/
│   │   │   ├── classrooms/
│   │   │   ├── exams/
│   │   │   ├── grading/
│   │   │   ├── questions/
│   │   │   ├── recognition/
│   │   │   ├── results/
│   │   │   ├── rubrics/
│   │   │   ├── students/
│   │   │   ├── submissions/
│   │   │   └── users/
│   │   ├── workers/
│   │   └── main.py
│   ├── migrations/
│   ├── scripts/
│   ├── tests/
│   │   └── test_health.py
│   ├── .env.example
│   ├── README.md
│   ├── requirements-dev.txt
│   └── requirements.txt
├── computer-vision/
│   ├── annotation-tool/
│   │   └── README.md
│   ├── configs/
│   ├── evaluation/
│   ├── experiments/
│   ├── notebooks/
│   ├── scripts/
│   ├── src/
│   │   ├── classification/
│   │   ├── detection/
│   │   ├── extraction/
│   │   ├── layout_analysis/
│   │   ├── matching/
│   │   ├── pipelines/
│   │   ├── preprocessing/
│   │   ├── recognition/
│   │   │   ├── handwritten/
│   │   │   └── printed/
│   │   └── utils/
│   ├── tests/
│   ├── training/
│   ├── README.md
│   └── requirements.txt
├── contracts/
│   ├── api/
│   │   └── README.md
│   ├── examples/
│   │   ├── error-response.json
│   │   ├── grading-request.json
│   │   ├── grading-response.json
│   │   ├── recognition-request.json
│   │   └── recognition-response.json
│   ├── schemas/
│   │   └── README.md
│   └── README.md
├── datasets/
│   ├── annotations/
│   ├── detection/
│   ├── evaluation/
│   ├── exam_templates/
│   ├── processed/
│   ├── raw/
│   ├── recognition/
│   └── README.md
├── deployment/
│   ├── docker/
│   ├── scripts/
│   └── README.md
├── docs/
│   ├── api/
│   │   └── README.md
│   ├── architecture/
│   │   └── README.md
│   ├── business-workflows/
│   │   └── README.md
│   ├── database/
│   │   └── README.md
│   ├── decisions/
│   │   └── README.md
│   ├── experiments/
│   │   └── README.md
│   ├── meeting-notes/
│   │   └── README.md
│   ├── project-overview/
│   │   ├── repository-layout.md
│   │   └── team-plan.md
│   ├── requirements/
│   │   └── README.md
│   ├── research/
│   │   └── README.md
│   ├── user-guide/
│   │   └── README.md
│   └── README.md
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── assets/
│   │   ├── components/
│   │   ├── features/
│   │   │   ├── auth/
│   │   │   ├── dashboard/
│   │   │   ├── exams/
│   │   │   ├── grading/
│   │   │   ├── recognition/
│   │   │   ├── results/
│   │   │   └── submissions/
│   │   ├── hooks/
│   │   ├── layouts/
│   │   ├── pages/
│   │   ├── routes/
│   │   ├── services/
│   │   ├── stores/
│   │   ├── types/
│   │   ├── utils/
│   │   ├── main.tsx
│   │   └── styles.css
│   ├── tests/
│   ├── index.html
│   ├── package-lock.json
│   ├── package.json
│   ├── README.md
│   ├── tsconfig.json
│   └── vite.config.ts
├── models/
│   ├── classification/
│   ├── detection/
│   ├── recognition/
│   └── README.md
├── nlp/
│   ├── configs/
│   ├── evaluation/
│   ├── prompts/
│   ├── rubrics/
│   ├── src/
│   │   ├── answer_matching/
│   │   ├── feedback/
│   │   ├── grading/
│   │   ├── grammar_checking/
│   │   ├── pipelines/
│   │   ├── providers/
│   │   │   └── README.md
│   │   ├── question_answering/
│   │   ├── schemas/
│   │   ├── security/
│   │   ├── semantic_analysis/
│   │   └── utils/
│   ├── tests/
│   ├── README.md
│   └── requirements.txt
├── scripts/
├── testing/
│   ├── ai/
│   │   ├── computer_vision/
│   │   └── nlp/
│   ├── api/
│   ├── e2e/
│   │   ├── auth/
│   │   ├── exam_management/
│   │   ├── grading_review/
│   │   ├── recognition_review/
│   │   ├── result_confirmation/
│   │   ├── submission_upload/
│   │   └── scaffold.spec.ts
│   ├── fixtures/
│   ├── integration/
│   ├── performance/
│   ├── reports/
│   ├── security/
│   │   └── prompt_injection/
│   ├── test-cases/
│   ├── test-plans/
│   ├── package-lock.json
│   ├── package.json
│   ├── playwright.config.ts
│   └── README.md
├── .editorconfig
├── .env.example
├── .gitattributes
├── .gitignore
├── CONTRIBUTING.md
├── docker-compose.yml
└── README.md
```

Để liệt kê từng tệp Git theo dõi, gồm cả `.gitkeep`, chạy `git ls-files` tại gốc repo. Để xem danh sách và trạng thái các tệp trong commit đầu tiên, dùng `git show --name-status $(git rev-list --max-parents=0 HEAD)`.
