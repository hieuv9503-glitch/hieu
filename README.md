# Voice AI Assistant

Trợ lý AI trò chuyện bằng giọng nói, trả lời dựa trên kho kiến thức riêng (RAG) có trích dẫn nguồn.

```
Browser (VAD + mic) ─WebSocket─► FastAPI ─► STT ─► RAG (pgvector + FTS) ─► LLM (stream)
        ▲                                                                       │
        └──────────── audio từng câu ◄── TTS ◄── tách câu ◄────────────────────┘
Admin ─► upload ─► extract ─► clean ─► chunk ─► embed ─► pgvector
```

## Đã có gì
- Đăng nhập JWT, phân quyền Admin/User (tài khoản đầu tiên là Admin).
- Voice chat: tự phát hiện hết câu (VAD), **ngắt lời AI**, trạng thái Đang nghe/suy nghĩ/trả lời, transcript realtime, nhập văn bản dự phòng.
- Kho kiến thức: PDF, DOCX, XLSX, TXT, CSV, MD, ảnh (OCR), URL, văn bản nhập tay; trạng thái xử lý, xem đoạn đã ghi nhận, xử lý lại, xóa.
- RAG hybrid (vector + full-text, RRF), ngưỡng liên quan, trích dẫn nguồn, AI thừa nhận "chưa có dữ liệu".
- Lịch sử hội thoại: tạo, đổi tên, xem lại, xóa; AI nhớ ngữ cảnh.
- Admin: thống kê, tài liệu, cấu hình tính cách/system prompt/giọng, người dùng (đổi quyền, xóa kèm dữ liệu).
- Bảo mật: key chỉ ở server, giới hạn loại/dung lượng file + kiểm tra magic bytes, chống SSRF khi nạp URL, chống prompt injection (tài liệu bị cô lập trong `<context>` và quy tắc nằm ở server), rate limit.
- Provider abstraction (`apps/api/app/providers/`) + provider `mock` để chạy thử khi chưa có key.

## Chạy local

Cần: Docker, Python 3.11+, Node 20+.

```bash
# 1. Database (Postgres + pgvector)
docker compose up -d db

# 2. Backend
cd apps/api
cp .env.example .env            # mặc định PROVIDER=mock, chạy được ngay
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
pytest                          # chạy test đơn vị (tùy chọn)

# 3. Frontend (terminal khác)
cd apps/web
cp .env.example .env.local
npm install && npm run dev
```
Mở http://localhost:3000 → **Đăng ký** (tài khoản đầu = Admin) → vào **Quản trị → Kiến thức** nạp tài liệu → quay lại chat, bấm micro.

Hoặc chạy tất cả bằng `docker compose up --build` (sau khi tạo `apps/api/.env`).

> Micro trình duyệt chỉ hoạt động trên `localhost` hoặc **HTTPS**.

## Dùng AI thật
Trong `apps/api/.env`: `PROVIDER=openai`, điền `OPENAI_API_KEY`, kiểm tra tên model trong bảng giá hiện hành của nhà cung cấp.
- Đổi `EMBEDDING_MODEL` hoặc `EMBEDDING_DIM` ⇒ phải xóa bảng `chunks` và nạp lại tài liệu (nút "Xử lý lại"). Chỉ mục HNSW của pgvector hỗ trợ tối đa 2000 chiều.
- Dùng nhà cung cấp khác: thêm lớp mới trong `providers/` (implement `LLMProvider`, `STTProvider`, `TTSProvider`, `EmbeddingProvider`) rồi đăng ký trong `providers/__init__.py`. Có thể trộn (ví dụ STT/TTS tốt cho tiếng Việt của nhà cung cấp A, LLM của B). Hãy thử giọng thật tiếng Việt trước khi chốt.

## Deploy lên internet
Cách đơn giản nhất: **một VPS** (2 vCPU/4GB) + Docker Compose + Caddy lấy HTTPS tự động.
1. Trỏ domain: `app.example.com` (web) và `api.example.com` (api) về IP VPS.
2. Trên VPS: clone repo, tạo `apps/api/.env` với `JWT_SECRET` ngẫu nhiên, `CORS_ORIGINS=https://app.example.com`, `PROVIDER=openai`, key thật. Đặt `NEXT_PUBLIC_API_URL=https://api.example.com` trong `docker-compose.yml` (build arg của `web`). Bỏ `ports` của `db`.
3. Caddyfile:
   ```
   app.example.com { reverse_proxy web:3000 }
   api.example.com { reverse_proxy api:8000 }
   ```
   (thêm service `caddy` vào compose, mount Caddyfile, mở cổng 80/443). Caddy tự xử lý WebSocket.
4. Sao lưu volume `pgdata` và `storage` định kỳ.

Phương án managed: Frontend trên Vercel; API (Docker) trên Fly.io/Railway/Render; Postgres có pgvector (Supabase, Neon…). Lưu file vào S3/R2 thay cho ổ đĩa (sửa `core/storage.py`, giao diện 3 hàm).

## Tối ưu chi phí AI
1. Model nhỏ cho hội thoại thường; chỉ dùng model mạnh khi cần (có thể thêm bộ định tuyến theo độ khó).
2. Giữ `RAG_TOP_K` 4-6, `HISTORY_TURNS` vừa phải; bật prompt caching nếu nhà cung cấp hỗ trợ.
3. Giọng nói: câu ngắn (đã cắt ở 350 token) vừa rẻ vừa tự nhiên.
4. VAD phía client đã chỉ gửi âm thanh khi có người nói.
5. Cache audio TTS cho các câu lặp lại (lời chào, thông báo).
6. Embedding: băm nội dung chunk để không embed lại phần không đổi khi cập nhật tài liệu.
7. Đặt hạn mức theo người dùng (`RATE_LIMIT_PER_MIN` là bước đầu) và theo dõi bảng `usage_logs`.
8. Chế độ speech-to-speech realtime (độ trễ thấp nhất nhưng đắt hơn) nên là tùy chọn riêng, cắm qua provider mới.

## Hạn chế hiện tại / việc nên làm tiếp
- Chưa được chạy thử end-to-end với Postgres và API AI thật trong môi trường tạo mã; hãy test với giọng thật và tài liệu thật của bạn, đặc biệt chất lượng STT/TTS tiếng Việt.
- Xử lý tài liệu dùng BackgroundTasks của FastAPI (đủ cho MVP). Khi tải lớn, chuyển sang hàng đợi (ARQ/Celery + Redis); hàm `ingest_document` giữ nguyên.
- Rate limit đang ở bộ nhớ (1 process) → chuyển sang Redis khi chạy nhiều instance.
- Schema tạo bằng `create_all`; trước khi lên production nên dùng Alembic để quản lý migration.
- Token đăng nhập lưu ở localStorage; production nên chuyển sang cookie httpOnly.
- VAD theo năng lượng âm thanh (đơn giản); môi trường ồn có thể cần chỉnh ngưỡng trong `lib/voice.ts` hoặc dùng VAD model (Silero).
- Chưa có: thống kê chi phí theo tiền, video/audio làm nguồn kiến thức, app native (PWA là bước tiếp theo hợp lý), chế độ realtime speech-to-speech.
