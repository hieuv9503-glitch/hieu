# Voice AI Assistant

Trợ lý AI trò chuyện bằng giọng nói thời gian thực, trả lời dựa trên kho kiến thức riêng (RAG) có trích dẫn nguồn.

```
Browser (VAD + mic) ─WebSocket─► FastAPI ─► STT (Whisper via Groq) ─► RAG (pgvector + FTS) ─► LLM (Llama 3.3 via Groq)
        ▲                                                                                              │
        └──────────── audio từng câu ◄── TTS (Edge-TTS / Browser) ◄── tách câu ◄──────────────────────┘
Admin / Folder `documents/` ─► upload/sync ─► extract ─► chunk ─► Nemotron Embed ─► pgvector
```

## Kiến trúc AI
- **LLM**: Sử dụng qua **GROQ** (mặc định `llama-3.3-70b-versatile` hoặc `llama-3.1-8b-instant`), tốc độ inference siêu tốc cho hội thoại giọng nói.
- **Speech-to-Text (STT)**: Mô hình **Whisper** qua **GROQ** (`whisper-large-v3`), nhận diện tiếng Việt và tiếng Anh chính xác.
- **Embedding**: Mô hình **NVIDIA Nemotron** qua OpenRouter (`nvidia/nemotron-3-embed-1b:free`) với cơ chế tự động chuyển đổi dự phòng (fallback) sang `nvidia/nemotron-3.5-embed-1b:free`.
- **Text-to-Speech (TTS)**: Hỗ trợ Edge-TTS chất lượng cao (`vi-VN-HoaiMyNeural`, `vi-VN-NamMinhNeural`) và tự động fallback sang Web Speech API của trình duyệt.
- **Thư mục tài liệu**: Thư mục `documents/` chuyên dụng lưu trữ tài liệu với tính năng tự động đồng bộ (sync).

## Đã có gì
- Đăng nhập JWT, phân quyền Admin/User (tài khoản đầu tiên là Admin).
- Voice chat: tự phát hiện hết câu (VAD), **ngắt lời AI (barge-in)**, trạng thái Đang nghe/suy nghĩ/trả lời, transcript realtime, nhập văn bản dự phòng.
- Kho kiến thức: PDF, DOCX, XLSX, TXT, CSV, MD, ảnh (OCR), URL, văn bản nhập tay; lưu trữ trực tiếp vào thư mục `documents/`.
- Hỗ trợ nút và API **Đồng bộ thư mục tài liệu** (`POST /documents/sync`) tự động nạp các file được copy vào `documents/`.
- RAG hybrid (vector + full-text, RRF), ngưỡng liên quan, trích dẫn nguồn, AI thừa nhận "chưa có dữ liệu".
- Lịch sử hội thoại: tạo, đổi tên, xem lại, xóa; AI nhớ ngữ cảnh.
- Admin: thống kê hệ thống và model đang dùng, quản lý tài liệu, cấu hình AI persona / giọng nói, quản lý người dùng.
- Bảo mật: key lưu ở server, giới hạn loại/dung lượng file + kiểm tra magic bytes, chống SSRF khi nạp URL, rate limit.

## Cấu hình & Chạy nhanh

Cần: Docker, Python 3.11+, Node 20+.

```bash
# 1. Khởi động Database (Postgres + pgvector)
docker compose up -d db

# 2. Cấu hình Backend
cd apps/api
cp .env.example .env
# Điền GROQ_API_KEY và OPENROUTER_API_KEY vào .env

# Chạy Backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
pytest                          # chạy bộ test e2e & unit

# 3. Frontend (terminal khác)
cd apps/web
cp .env.example .env.local
npm install && npm run dev
```

Mở http://localhost:3000 → **Đăng ký** (tài khoản đầu = Admin) → vào **Quản trị → Kiến thức** nạp tài liệu hoặc bấm **Đồng bộ thư mục documents** → quay lại chat và nhấn biểu tượng micro.

Hoặc chạy toàn bộ bằng Docker Compose:
```bash
docker compose up --build
```
> Thư mục `documents/` được mount trực tiếp vào container tại `/data/documents`. Mọi tài liệu thêm vào đây đều được lưu trên máy chủ và có thể đồng bộ ngay lập tức.
