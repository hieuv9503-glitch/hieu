# Voice AI Assistant

Trợ lý AI trò chuyện bằng giọng nói thời gian thực (Full-duplex Voice Chat), trả lời dựa trên kho kiến thức riêng (RAG) với trích dẫn nguồn minh bạch và độ trễ siêu thấp.

---

```
Browser (VAD + mic) ─WebSocket─► FastAPI ─► STT (Whisper via Groq) ─► RAG (pgvector + FTS) ─► LLM (Llama 3.3 via Groq)
        ▲                                                                                              │
        └──────────── audio từng câu ◄── TTS (Edge-TTS / Browser) ◄── tách câu ◄──────────────────────┘
Admin / Folder `documents/` ─► upload/sync ─► extract ─► chunk ─► Nemotron Embed ─► pgvector
```

---

## 🌟 Tính năng nổi bật

- **Voice Chat độ trễ cực thấp (Realtime Voice)**: Tự động nhận diện khoảng lặng hết câu (VAD) để gửi audio tức thì, phản hồi âm thanh stream từng câu.
- **Ngắt lời AI tức thì (Barge-in)**: Người dùng có thể nói chen ngang bất kỳ lúc nào; hệ thống sẽ ngay lập tức dừng phát âm thanh của AI và lắng nghe câu hỏi mới.
- **RAG Hybrid Search**: Kết hợp tìm kiếm vector tương đồng (Cosine similarity với pgvector HNSW index) và Full-Text Search (tsvector GIN index), xếp hạng bằng thuật toán Reciprocal Rank Fusion (RRF).
- **Trích dẫn nguồn minh bạch**: Hiển thị chính xác đoạn tài liệu và tên file được AI tham khảo; AI tự động thông báo khi chưa có dữ liệu.
- **Tự động đồng bộ tài liệu (Folder Watcher)**: Thư mục `documents/` được theo dõi liên tục; chỉ cần thả file vào là hệ thống tự động bóc tách (extract), chia đoạn (chunk) và tạo vector embedding.
- **Hệ thống TTS giọng Việt tự nhiên**: Hỗ trợ Microsoft Edge-TTS (`vi-VN-HoaiMyNeural`, `vi-VN-NamMinhNeural`) và tự động fallback sang Web Speech API trên trình duyệt.
- **Giao diện trực quan**: Trang quản trị tài liệu, cấu hình Persona AI, quản lý người dùng, xem lịch sử và visualizer âm thanh (Orb canvas) mượt mà.

---

## 🏗️ Kiến trúc công nghệ & Mô hình AI

| Thành phần | Công nghệ / Mô hình | Mô tả |
| :--- | :--- | :--- |
| **Backend** | **FastAPI** (Python 3.11+) | WebSocket full-duplex, xử lý luồng âm thanh và điều phối AI |
| **Database** | **PostgreSQL 16 + pgvector** | Lưu trữ quan hệ, vector embeddings 1024 chiều và chỉ mục HNSW/GIN |
| **Frontend** | **Next.js 14 + Tailwind CSS** | Audio visualizer Orb canvas, quản lý audio recorder & audio player |
| **LLM** | **Llama 3.3 70B Versatile** (qua Groq) | Suy luận tốc độ cao, khả năng hiểu tiếng Việt và xử lý ngữ cảnh sâu |
| **STT** | **Whisper Large v3** (qua Groq) | Chuyển đổi giọng nói thành văn bản chính xác với độ trễ tối thiểu |
| **Embedding** | **NVIDIA Nemotron-3.5 Embed 1B** (qua OpenRouter) | Vector embedding chất lượng cao, định dạng Matryoshka 1024 chiều |
| **TTS** | **Edge-TTS / Web Speech API** | Giọng đọc tiếng Việt truyền cảm, tự động dự phòng khi mạng chập chờn |

---

## 📋 Yêu cầu hệ thống (Prerequisites)

Trước khi bắt đầu, máy tính của bạn cần cài đặt sẵn:

1. **Docker & Docker Compose** (để chạy PostgreSQL + pgvector)
2. **Python 3.11+** (khuyên dùng Python 3.12)
3. **Node.js 18+ hoặc 20+** cùng trình quản lý gói `npm`
4. **API Keys cần chuẩn bị**:
   - **Groq API Key**: Dùng cho LLM và Whisper STT. Đăng ký nhận key miễn phí tại: [Groq Console](https://console.groq.com/keys)
   - **OpenRouter API Key**: Dùng cho mô hình embedding Nemotron. Lấy key tại: [OpenRouter Keys](https://openrouter.ai/keys)

---

## 🚀 Hướng dẫn chạy chi tiết

Bạn có thể lựa chọn 1 trong 2 cách khởi chạy dưới đây:
- **Cách 1: Chạy từng phần (Local Development)** — Khuyên dùng khi phát triển hoặc muốn debug nhanh.
- **Cách 2: Chạy toàn bộ bằng Docker Compose** — Khuyên dùng khi muốn đóng gói triển khai trọn gói.

---

### Cách 1: Chạy Local Development (Khuyên dùng)

#### Bước 1: Khởi động Cơ sở dữ liệu (PostgreSQL + pgvector)

Tại thư mục gốc của dự án, khởi chạy service `db` bằng Docker Compose:

```bash
docker compose up -d db
```

*Kiểm tra trạng thái container:*
```bash
docker compose ps
# Container db phải ở trạng thái running (healthy) trên cổng 5432
```

---

#### Bước 2: Thiết lập và Khởi chạy Backend (FastAPI)

1. **Di chuyển vào thư mục backend:**
   ```bash
   cd apps/api
   ```

2. **Tạo môi trường ảo Python và kích hoạt:**
   - Trên Linux / macOS:
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```
   - Trên Windows (Command Prompt / PowerShell):
     ```cmd
     python -m venv .venv
     .venv\Scripts\activate
     ```

3. **Cài đặt các gói phụ thuộc:**
   ```bash
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. **Tạo file cấu hình môi trường `.env`:**
   ```bash
   cp .env.example .env
   ```

   Mở file `.env` vừa tạo và điền các API Key của bạn:
   ```ini
   GROQ_API_KEY=gsk_your_groq_api_key_here
   OPENROUTER_API_KEY=sk-or-v1-your_openrouter_api_key_here
   ```

5. **Khởi chạy máy chủ Backend:**
   ```bash
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```
   - API Docs Swagger: [http://localhost:8000/docs](http://localhost:8000/docs)
   - Kiểm tra sức khỏe hệ thống: [http://localhost:8000/health](http://localhost:8000/health)

6. *(Tùy chọn) Chạy kiểm thử tự động:*
   Mở một terminal mới (vẫn kích hoạt virtualenv) và chạy:
   ```bash
   cd apps/api
   python -m pytest tests/test_rag_units.py
   ```

---

#### Bước 3: Đồng bộ dữ liệu tri thức RAG (Knowledge Base)

Hệ thống đã có sẵn bộ tài liệu mẫu về **Bảo tàng Đà Nẵng** nằm trong thư mục `documents/`.

- **Lựa chọn A (Tự động nạp toàn bộ dữ liệu mẫu qua script):**
  Tại thư mục gốc dự án (sử dụng python của môi trường backend):
  ```bash
  PYTHONPATH=apps/api apps/api/.venv/bin/python scripts/sync_clean_museum_kb.py
  ```
  *(Script sẽ đọc các file Markdown trong `documents/`, cắt nhỏ thành các chunk và tính toán vector embedding lưu vào database).*

- **Lựa chọn B (Tính năng tự động nhận diện của hệ thống):**
  Khi backend đang chạy, thư mục `documents/` được background watcher theo dõi tự động mỗi 5 giây. Bạn chỉ cần thả file mới (`.pdf`, `.docx`, `.txt`, `.md`,...) vào thư mục `documents/`, hệ thống sẽ tự nạp vào cơ sở dữ liệu.

---

#### Bước 4: Thiết lập và Khởi chạy Frontend (Next.js)

Mở một cửa sổ terminal mới:

1. **Di chuyển vào thư mục frontend:**
   ```bash
   cd apps/web
   ```

2. **Tạo file cấu hình môi trường `.env.local`:**
   ```bash
   cp .env.example .env.local
   ```
   *(Mặc định trỏ đến `NEXT_PUBLIC_API_URL=http://localhost:8000`)*

3. **Cài đặt dependencies:**
   ```bash
   npm install
   ```

4. **Khởi động ứng dụng Next.js ở chế độ phát triển:**
   ```bash
   npm run dev
   ```

5. **Truy cập ứng dụng:**
   Mở trình duyệt web và truy cập địa chỉ:
   👉 **[http://localhost:3000](http://localhost:3000)**

---

### Cách 2: Chạy toàn bộ bằng Docker Compose

Nếu bạn muốn chạy trọn gói Database, Backend và Frontend trong container:

1. **Chuẩn bị cấu hình Backend:**
   Đảm bảo bạn đã tạo file `apps/api/.env` từ `apps/api/.env.example` và điền đầy đủ `GROQ_API_KEY` cùng `OPENROUTER_API_KEY`.

2. **Khởi chạy tất cả các dịch vụ:**
   Tại thư mục gốc dự án:
   ```bash
   docker compose up --build
   ```

3. **Truy cập:**
   - Frontend: [http://localhost:3000](http://localhost:3000)
   - Backend API: [http://localhost:8000](http://localhost:8000)

> **Lưu ý:** Thư mục `./documents` được mount trực tiếp vào container backend tại `/data/documents`. Mọi tài liệu bạn copy vào thư mục này trên máy host sẽ lập tức được hệ thống nhận diện.

---

## 🎯 Hướng dẫn sử dụng sau khi khởi động

1. **Tạo tài khoản Quản trị viên (Admin):**
   - Vào [http://localhost:3000](http://localhost:3000) và nhấn **Đăng ký**.
   - **Tài khoản đầu tiên** được đăng ký trên hệ thống sẽ tự động được cấp quyền **Admin**.
   - *(Hệ thống cũng hỗ trợ trải nghiệm nhanh với tài khoản Guest mặc định).*

2. **Trò chuyện bằng giọng nói (Voice Chat):**
   - Nhấp vào biểu tượng chiếc micro ở giữa màn hình để bắt đầu phiên voice chat.
   - Trình duyệt sẽ yêu cầu quyền truy cập micro: hãy chọn **Cho phép (Allow)**.
   - Nói bằng tiếng Việt bình thường (ví dụ: *"Bảo tàng Đà Nẵng mở cửa vào những khung giờ nào?", "Giá vé tham quan là bao nhiêu?"*).
   - Khi bạn dừng nói khoảng 0.5s, hệ thống sẽ tự động gửi âm thanh, hiển thị transcript, truy vấn tri thức RAG và phát câu trả lời.
   - **Barge-in (Ngắt lời)**: Khi AI đang nói, nếu bạn cất lời, AI sẽ tự động ngừng nói để lắng nghe bạn.

3. **Quản trị tài liệu & Cấu hình AI:**
   - Truy cập trang **Quản trị** (`/admin`):
     - **Quản lý tri thức**: Tải lên tài liệu mới (PDF, Word, Text, URL web...) hoặc nhấn **Đồng bộ thư mục documents**.
     - **Cấu hình Trợ lý**: Đổi persona, tinh chỉnh prompt hệ thống, chọn giọng đọc Edge-TTS (`vi-VN-HoaiMyNeural` giọng nữ hoặc `vi-VN-NamMinhNeural` giọng nam).
     - **Người dùng**: Phân quyền, kiểm tra danh sách tài khoản.

---

## 📁 Cấu trúc thư mục dự án

```plaintext
.
├── apps/
│   ├── api/                     # Backend FastAPI
│   │   ├── app/
│   │   │   ├── core/            # Cấu hình config, database, bảo mật JWT
│   │   │   ├── orchestrator/    # Bộ điều phối hội thoại, tách câu, voice pipeline
│   │   │   ├── providers/       # Groq (LLM, Whisper), Nemotron (Embedding), Edge-TTS
│   │   │   ├── rag/             # Chunking, RRF Hybrid Search, trích dẫn, watcher
│   │   │   ├── routers/         # Các API routes: auth, admin, documents, ws
│   │   │   └── main.py          # Entrypoint FastAPI
│   │   ├── tests/               # Bộ test e2e và unit test
│   │   ├── .env.example         # File mẫu cấu hình backend
│   │   ├── Dockerfile           # Dockerfile đóng gói backend
│   │   └── requirements.txt     # Danh sách thư viện Python
│   │
│   └── web/                     # Frontend Next.js 14
│       ├── app/                 # Next.js App Router (trang chủ, login, admin)
│       ├── components/          # UI components (Canvas Orb visualizer, Audio controls)
│       ├── lib/                 # voice.ts (VAD, Web Audio API), api.ts
│       ├── .env.example         # File mẫu cấu hình frontend
│       ├── Dockerfile           # Dockerfile đóng gói frontend
│       └── package.json         # Danh sách thư viện Node.js
│
├── documents/                   # Thư mục lưu trữ tài liệu tri thức (RAG Documents)
├── scripts/
│   ├── sync_clean_museum_kb.py  # Script đồng bộ dữ liệu mẫu Bảo tàng Đà Nẵng
│   └── reembed_chunks.py        # Script tính lại vector embedding cho toàn bộ chunks
├── docker-compose.yml           # File cấu hình chạy đa container (DB, API, Web)
└── README.md                    # Tài liệu hướng dẫn dự án
```

---

## 🔑 Các biến môi trường quan trọng (`.env`)

| Biến môi trường | Giá trị mặc định | Giải thích |
| :--- | :--- | :--- |
| `DATABASE_URL` | `postgresql+asyncpg://voice:voice@localhost:5432/voice` | Chuỗi kết nối đến PostgreSQL pgvector |
| `JWT_SECRET` | `thay-the-bang-chuoi-bi-mat` | Khóa bí mật dùng để mã hóa và xác thực token JWT |
| `PROVIDER` | `groq` | Nhà cung cấp AI chính (`groq` hoặc `openai`) |
| `GROQ_API_KEY` | *(Bắt buộc)* | API Key lấy từ console.groq.com |
| `GROQ_LLM_MODEL` | `llama-3.3-70b-versatile` | Mô hình LLM xử lý câu trả lời |
| `GROQ_WHISPER_MODEL` | `whisper-large-v3` | Mô hình chuyển đổi tiếng nói thành văn bản |
| `OPENROUTER_API_KEY` | *(Bắt buộc)* | API Key lấy từ openrouter.ai |
| `EMBEDDING_MODEL` | `nvidia/nemotron-3.5-embed-1b:free` | Model tạo vector embedding tri thức |
| `EMBEDDING_DIM` | `1024` | Kích thước số chiều vector embedding |
| `TTS_VOICE` | `vi-VN-HoaiMyNeural` | Giọng đọc Edge-TTS tiếng Việt |
| `DOCUMENTS_DIR` | `./documents` | Đường dẫn thư mục tài liệu tri thức nội bộ |

---

## 🛠️ Khắc phục sự cố thường gặp (Troubleshooting)

### 1. Trình duyệt không nhận micro hoặc báo lỗi quyền truy cập
- **Nguyên nhân**: Trình duyệt hiện đại (Chrome, Edge, Firefox) chỉ cho phép truy cập Web Audio / Microphone trên domain bảo mật: `http://localhost` hoặc các URL có giao thức `https://`.
- **Cách xử lý**: Hãy truy cập bằng `http://localhost:3000` (không dùng địa chỉ IP nội bộ như `http://192.168.x.x:3000` trừ khi có HTTPS hoặc thiết lập cờ ngoại lệ trong `chrome://flags/#unsafely-treat-insecure-origin-as-secure`).

### 2. Lỗi kết nối cơ sở dữ liệu (`ConnectionRefusedError` hoặc cổng 5432)
- Kiểm tra xem container database đã khởi động chưa bằng lệnh:
  ```bash
  docker compose ps
  ```
- Nếu cổng `5432` bị trùng với PostgreSQL đã cài sẵn trên máy của bạn, hãy đổi cổng ánh xạ trong `docker-compose.yml` (ví dụ `"5433:5432"`) và cập nhật lại `DATABASE_URL` trong file `apps/api/.env`.

### 3. Lỗi `ModuleNotFoundError: No module named 'app'` khi chạy test hoặc script
- Chạy thông qua module Python hoặc khai báo `PYTHONPATH`:
  ```bash
  # Khi chạy test:
  cd apps/api && python -m pytest tests/test_rag_units.py

  # Khi chạy script:
  PYTHONPATH=apps/api apps/api/.venv/bin/python scripts/sync_clean_museum_kb.py
  ```

### 4. Quá giới hạn API (Rate limit) của Groq hoặc OpenRouter
- Với Groq: Kiểm tra mức sử dụng TPM/RPM trên [Groq Dashboard](https://console.groq.com).
- Với OpenRouter: Hệ thống đã cấu hình sẵn cơ chế tự động thử lại (fallback) nếu model embedding gặp trục trặc. Đảm bảo API Key của bạn còn hoạt động.

### 5. AI không phát ra tiếng
- Kiểm tra xem Edge-TTS có kết nối được máy chủ Microsoft không; nếu mạng chặn, hệ thống sẽ tự động chuyển sang Web Speech API trên trình duyệt. Hãy kiểm tra âm lượng loa và thiết bị đầu ra được chọn trên trình duyệt.
