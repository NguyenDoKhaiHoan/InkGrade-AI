# Triển khai

Compose tại gốc repo chạy PostgreSQL cho phát triển cục bộ và chỉ công bố cổng database trên loopback. Chưa có migration hay kết nối từ FastAPI.

Sao chép `.env.example` ở gốc thành `.env` và tự đặt giá trị `POSTGRES_PASSWORD` cho môi trường phát triển. Từ gốc repo, chạy các lệnh sau.

```sh
docker compose config --quiet
docker compose up -d postgres
docker compose ps
```

Dừng bằng `docker compose down`. Dữ liệu phát triển nằm trong named volume và được giữ khi dừng theo cách này. Dockerfile ứng dụng, script phát hành và môi trường production sẽ được thêm khi nhóm có yêu cầu triển khai.
