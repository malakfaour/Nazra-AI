# Nazra — An AI That Describes the World Out Loud

**Nazra** (نظرة, "a look") is the name of the app and the project. The GitHub repo is [malakfaour/Nazra](https://github.com/malakfaour/Nazra) (renamed from `world-describer`; the old URL redirects). The detailed final plan is shared by the team as a document (add it to `docs/` when finalised). Design and colour palette: [docs/DESIGN.md](docs/DESIGN.md).

Course project: **Multimedia Database and Image Processing, Fall 2026 / 2027**
Faculty of Engineering and Technology, Department of Computer and Communication.

A voice assistant with eyes for blind and visually impaired people. A phone camera streams live video; the user asks a question out loud ("What's in front of me?", "What did that sign say?", "What was written on the door I just passed?") and hears a short, honest answer spoken back. The system remembers what it recently saw.

> **Important:** this is a helper, not a replacement for a white cane or guide dog. The assistant must **never** say something is "safe", and it must say "I'm not sure" when the evidence is weak.

---

## 1. Team

| Role in plan | Person | Owns |
|---|---|---|
| **Friend A** | **Nour Hamdan** | Flutter app (streaming, mic, TTS, accessibility), dashboard live view and Q&A history |
| **Friend B** | **Rana Harakeh** | Frame selection, OCR, YOLO, CLIP, PostgreSQL/pgvector, hybrid search, ingestion API, retention job, dashboard frame timeline, speed and search tests |
| **Friend C** | **Malak Faour** | FastAPI, Whisper, VLM, Q&A pipeline, EN/AR, safety layer, GPU budget, docker-compose and MediaMTX, accuracy testing |

> The project plan PDF calls Malak "Malak". In this README she is Friend C.
> The frame timeline was moved to Rana (Friend B) to lighten Nour (Friend A), who has Flutter plus the dashboard. Adjust if needed.

### Hardware

| Person | Machine | What it can run |
|---|---|---|
| Malak (C) | RTX 4050, 6 GB VRAM | Whisper + one quantized VLM together. Keep total under about **5.5 GB VRAM** (check with `nvidia-smi`). |
| Nour (A) | MX130, 2 GB | No AI models. Flutter, Android Studio, Node, Vite. RAM is the limit, not the GPU. Use a **real phone**, skip the emulator. |
| Rana (B) | MX130, 2 GB | YOLO nano, OCR, CLIP, Postgres, all on **CPU**. Process sampled frames, not every frame. Install Postgres natively if RAM is tight. |

The MX130 is treated as unusable for AI. Nour and Rana develop against **mocks of `/ask`**; only Malak's GPU runs Whisper and the VLM.

---

## 2. Architecture

| Flow | Path |
|---|---|
| Video in | Flutter app → (WebRTC) MediaMTX → Frame grabber (Rana) → CV + OCR + object labels (YOLO optional + CLIP) + CLIP embedding → JPEG on disk + Postgres / pgvector |
| Question in | Flutter app → (audio) FastAPI (Malak) → Whisper → translate / embed → hybrid search over Postgres / pgvector |
| Answer out | Retrieved frames → VLM (answers only from those frames) → safety filter → text answer → spoken by `flutter_tts` in the app |
| Dashboard | Web dashboard ← REST / WebSocket from FastAPI, plus live view from MediaMTX |

Audio goes to the server as a short recording and Whisper transcribes it there, so the app does not need on-device speech recognition. Kept frames are saved as JPEG files on disk (not inside the database); Postgres stores the file path, time, OCR text, objects and the CLIP embedding. See section 6b.

### Repository layout

```
/backend    FastAPI: /ask, /events, /health, Whisper, VLM, safety   (Malak)
/vision     Frame selection, OCR, YOLO, CLIP, ingestion, search     (Rana)
/app        Flutter Android app                                      (Nour)
/dashboard  Web dashboard (Vite)                                     (Nour + Rana timeline)
/infra      docker-compose.yml (MediaMTX, Postgres+pgvector)         (Malak)
.env.example  shared settings (copy to .env, never commit .env)
```

---

## 3. Agreed API (freeze in week 1)

| Endpoint | Owner | Purpose |
|---|---|---|
| `POST /ingest/frame` | Rana | Takes image, timestamp and device id. Returns frame id, OCR text, objects. |
| `POST /search` | Rana | Takes text, time range, k. Returns frames with scores. |
| `POST /ask` | Malak | Takes audio and language. Returns transcript, answer text, frame ids, confidence. |
| `GET /frames`, `GET /qa-history` | Rana / Malak | Used by the dashboard. |
| `WS /events` | Malak | Live status. |
| `GET /health` | Malak | Health check (not in the original table, used in the skeleton). |

FastAPI generates the OpenAPI spec (`/docs`, `/openapi.json`). Malak shares it in week 1 and everyone agrees to freeze it.

---

## 4. What each person installs

### Malak Faour (Friend C) — AI and backend
- Git, VS Code, Python 3.11, latest NVIDIA driver
- Docker Desktop with WSL2 (for MediaMTX, Postgres, compose)
- No Ollama. The VLM runs in Python through Hugging Face `transformers` (models download automatically on first use, no login needed)
- Python (in `backend/.venv`): `fastapi`, `uvicorn[standard]`, `pydantic`, `httpx`, `websockets`, `python-multipart`, `faster-whisper`, `torch` (CUDA build), `transformers`, `accelerate`, `bitsandbytes` (4-bit), `pillow`, `pytest`, `python-dotenv`
- A way for the phone to reach your PC: the same Wi-Fi or a phone hotspot is enough; Tailscale is only needed if they are on different networks

### Nour Hamdan (Friend A) — app and dashboard
- Git, VS Code, Flutter SDK, Android Studio (for the Android SDK), and a real Android phone with USB debugging
- Flutter packages: `flutter_webrtc`, `flutter_tts`, `record`, `dio`, `web_socket_channel`, `permission_handler`
- Node.js LTS and Vite for the dashboard, with **one** live player, either a WebRTC (WHEP) player or `hls.js` (pick one, not both), plain JS or React for the UI
- Test **Arabic TTS on the phone on day one**

### Rana Harakeh (Friend B) — vision and database
- Git, VS Code, Python 3.11
- Docker Desktop, **or** PostgreSQL 16 with the pgvector extension installed natively if RAM is tight (Docker image: `pgvector/pgvector:pg16`)
- Python: `opencv-python-headless`, `numpy`, `imagehash`, `ultralytics` (CPU torch), `easyocr` (or `paddleocr`), `open_clip_torch`, `psycopg[binary]`, `pgvector`, `fastapi`, `uvicorn`, `pytest` (optional: `sqlalchemy` + `alembic` for migrations, `apscheduler` for the retention job; a plain SQL file and a background loop are enough)
- Skip Tesseract unless EasyOCR turns out to be bad at Arabic (then install it with Arabic language data as a fallback)
- Recommended: FFmpeg (to pull frames from MediaMTX)

### Shared by everyone
Git + GitHub (one repo, branch per person), VS Code, Python 3.11 (Malak and Rana), `python-dotenv`, `pytest`.

---

## 5. Tools and hardware fit

Yes = works well · CPU / Light / Heavy / Tight = works with a caveat · No = do not run there · N/A = not that person's job

### Malak — AI and backend
| Tool | Used for | RTX 4050 6 GB | MX130 2 GB |
|---|---|---|---|
| FastAPI + Uvicorn | `/ask`, `/events`, `/health`, OpenAPI spec | Yes | Yes (Rana uses it for ingestion) |
| Pydantic | Request/response schemas | Yes | Yes |
| httpx | Calls Rana's `/search` from `/ask` | Yes | N/A |
| websockets | `WS /events` live status | Yes | N/A |
| python-multipart | Receives uploaded audio | Yes | N/A |
| faster-whisper | Speech to text EN/AR (small, then medium, `int8_float16`) | Yes (GPU) | CPU only, not needed |
| PyTorch (CUDA) | Runs models on GPU | Yes (GPU) | CPU build only |
| transformers | Loads and runs the VLM (Hugging Face) | Yes | N/A |
| bitsandbytes + accelerate | 4-bit quantization so the VLM fits in VRAM | Yes (GPU) | No |
| VLM from Hugging Face: `Qwen/Qwen3-VL-2B-Instruct` (primary), `Qwen/Qwen3-VL-4B-Instruct` (stretch), 4-bit | Answers from retrieved frames only | Yes, must share the 5.5 GB budget with Whisper (measure it) | No, use mock answers |
| Safety layer (code) | System prompt, banned-word filter, "I'm not sure" fallback | Yes | N/A |
| pytest, python-dotenv | Tests, 30-question accuracy test, `.env` | Yes | Yes |

### Rana — vision and database
| Tool | Used for | MX130 2 GB |
|---|---|---|
| OpenCV (headless) + NumPy | Frame handling, basic image processing | Yes |
| imagehash | Skip near-duplicate frames | Yes |
| Ultralytics YOLO (nano), optional | Coarse object detection; emits only a generic "person" label. Rana decides whether to keep it (see 6b) | CPU only, fine on sampled frames |
| EasyOCR (use this one, not PaddleOCR) | Text in frames, EN + AR | CPU only, slow but fine on sampled frames |
| Tesseract + Arabic data (only if EasyOCR is bad at Arabic) | Lighter OCR fallback | Yes (lightest) |
| open_clip_torch (CLIP) | Image/text embeddings for semantic search | CPU only, small model, one frame at a time |
| PostgreSQL 16 + pgvector | Frames, OCR text, objects, embeddings, vector search | Yes, install natively if RAM is tight |
| psycopg, pgvector (SQLAlchemy/Alembic optional) | DB access (and migrations if used) | Yes |
| Hybrid search (SQL) | Text match + vector similarity in one score | Yes |
| APScheduler (optional; a background loop also works) | Retention job deleting frames older than 4 hours | Yes |
| FastAPI + Uvicorn | `/ingest/frame`, `/search`, `/frames` | Yes |

### Nour — app and dashboard
| Tool | Used for | MX130 2 GB |
|---|---|---|
| Flutter SDK | Android app | Yes (needs RAM, not GPU) |
| Android Studio + SDK | Build tools, phone debugging | Heavy on RAM: use a real phone |
| flutter_webrtc | Streams phone camera to MediaMTX | Yes |
| record | Records the spoken question | Yes |
| flutter_tts | Speaks the answer; test Arabic on day one | Yes |
| dio | HTTP calls to `/ask` | Yes |
| web_socket_channel | Live status events | Yes |
| permission_handler | Camera and microphone permissions | Yes |
| Node.js LTS + Vite | Runs and builds the dashboard | Yes |
| hls.js or WebRTC player | Live view in the dashboard | Yes |
| Plain JS or React | Dashboard UI | Yes |

### Shared infrastructure
| Tool | Used for | Owner |
|---|---|---|
| MediaMTX | Receives the WebRTC stream and serves live view | Malak |
| Docker Desktop (WSL2) | Runs MediaMTX and Postgres via one compose file | Malak (Rana optional; Tight on low RAM) |
| docker-compose | Starts the whole system in one command | Malak |
| Same Wi-Fi or phone hotspot (Tailscale only if on different networks) | Lets the phone reach Malak's server | Malak |
| Git + GitHub, VS Code | Repo and editor | Everyone |
| Hugging Face | Where models are downloaded from | Malak, Rana (small models only) |

---

## 6. Phases

| When | Goal |
|---|---|
| Week 1 | **Contract.** OpenAPI spec and mock endpoints. Everyone sets up their environment. Nour streams a phone camera to MediaMTX. Rana saves a test image with OCR text to the DB. Malak runs Whisper and the VLM on her GPU and measures VRAM. |
| Weeks 2–3 | Each part works alone against mocks. |
| Week 4 | **Integration.** Phone → stream → DB → question → spoken answer. |
| Week 5 | Test and harden: latency, search quality, answer accuracy (~30 EN/AR test questions), safety wording, retention job. |
| Week 6 | Bonus and polish (proactive warnings, image enhancement), backup demo video, presentation. |

---

## 6b. Frame capture, storage and retention (Rana decides, these are the defaults)

- **Capture:** the phone streams continuous video (about 30 frames per second) to MediaMTX. The frame grabber takes about **1 frame per second** as a candidate (`FRAME_SAMPLE_INTERVAL_S`).
- **Filter:** drop blurry frames (sharpness score) and near-duplicates (imagehash). Only sharp, new frames go on to OCR, object labels and CLIP. Expect a few kept frames per minute. If the CPU falls behind, skip frames instead of queueing them.
- **Storage:** images are saved as compressed JPEG files (about 960 px on the long side, `FRAME_JPEG_MAX_SIDE`) in `FRAME_STORAGE_DIR`, plus a small thumbnail for the dashboard. They are **not** stored inside Postgres. The database row keeps the file path, timestamp, OCR text, objects and the CLIP embedding. `GET /frames/{id}/image` reads the file.
- **Why we need the images at all:** the VLM answers from the actual frames at question time, and the dashboard timeline shows thumbnails.
- **Retention:** a background job deletes files and rows older than `FRAME_RETENTION_HOURS` (default 4). 24 hours would take several GB for little benefit.
- **Objects (YOLO decision):** the spec requires spotting objects in each frame, but not specifically with YOLO. The COCO-pretrained YOLO nano has no door, stairs or sign class. Keep YOLO nano for coarse labels and the generic "person" label, and add CLIP zero-shot labels (compare each frame with a list of about 50 words such as door, stairs, crosswalk, sign, chair) for the rest. If time or CPU is short, drop YOLO first and use CLIP labels only.

## 7. Rules

**Repository**
- One Git repo with `/backend`, `/vision`, `/app`, `/dashboard`, `/infra`, and a shared `.env.example`.
- Branch per person, pull requests into `main`. Docs go in this README from day one.

**Safety**
- System prompt says "describe only what's visible".
- A post-filter blocks "safe", "clear" and "no danger".
- A score threshold triggers "I'm not sure".

**Privacy / ground rules**
- No face recognition. YOLO emits only a generic "person" label.
- A retention job deletes frames (files and database rows) older than `FRAME_RETENTION_HOURS` (default 4 hours). Keep only what you need.
- Test only with people who agree.

---

## 8. Where to get the models

| Source | How |
|---|---|
| Hugging Face (huggingface.co) | Source for every model we use. faster-whisper (Whisper) and transformers (VLM) download from here automatically on first use; files are cached in `C:\Users\<you>\.cache\huggingface` |

---

## 9. Malak's step-by-step

> If you start with just one thing, do steps 1 and 2. They tell you quickly whether the GPU setup works.

**Day 1 — environment**
1. Update the NVIDIA driver, run `nvidia-smi` to confirm the GPU is visible.
2. Install Git, VS Code, Python 3.11, Docker Desktop (WSL2 backend).
3. Create the shared GitHub repo with `/backend /vision /app /dashboard /infra`, invite Nour and Rana.
4. Create a venv and install fastapi, uvicorn[standard], pydantic, httpx, python-multipart, websockets, faster-whisper, pytest, python-dotenv, plus PyTorch with CUDA (pytorch.org selector).

**Day 2 — test Whisper**
5. 20-line script: transcribe one English and one Arabic clip with faster-whisper (`small`, then `medium`, `compute_type="int8_float16"`).
6. Record time taken and VRAM used (`nvidia-smi`) for each.

**Day 3 — test VLMs**
7. `pip install -r requirements.txt` (adds transformers, accelerate, bitsandbytes, pillow). Then `pip install torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124` (Qwen3-VL needs torchvision, matching torch 2.6.0+cu124). Candidate VLMs from Hugging Face: `Qwen/Qwen3-VL-2B-Instruct` and `Qwen/Qwen3-VL-4B-Instruct` (no login needed). They download automatically when `test_vlm.py` first runs.
8. Prepare ~10 test images: a sign, a door, a product label, a street scene, some with Arabic text.
9. Ask each model the same questions in English and Arabic. Note quality, speed, VRAM; pick one.
10. Run Whisper and the VLM together; confirm total stays under ~5.5 GB.

**Days 4–5 — contract and skeleton**
11. FastAPI skeleton with `/ask`, `/events`, `/health` returning mock data; let FastAPI generate the OpenAPI spec.
12. `/infra/docker-compose.yml` with MediaMTX and Postgres (`pgvector/pgvector:pg16`).
13. Send the spec to Nour and Rana and agree to freeze it.

**Weeks 2–3 — pipeline**
14. `/ask`: receive audio → transcribe → detect language → call Rana's `/search` (mock until ready) → build prompt from retrieved frames only → call VLM → return answer.
15. Safety layer: system prompt, banned-word post-filter ("safe", "clear", "no danger"), "I'm not sure" fallback on low search scores.
16. Arabic: pass language to Whisper, answer in the user's language, translate the question to English for CLIP search.

**Weeks 4–5**
17. Integrate with the app and DB, run the ~30-question accuracy test, record results for the presentation.
18. One-command startup script; record a backup demo video.

---

## 10. Deliverables

- Code in Git with this README.
- Short presentation: design, technology stack, what we built and learned.
- Test results: speed, search quality, answer accuracy, feedback.
- Live demo followed by questions for each member.
- Team responsibilities (section 1).
- Bonus: proactive warnings (e.g. closed door ahead); image pre-processing for blurry/dark frames.

---

## 10b. How to run (current state: mock API + infra)

**Infra (MediaMTX + Postgres/pgvector)** — from `/infra`, Docker Desktop running:
```
copy ..\.env.example ..\.env
docker compose --env-file ../.env up -d
docker compose ps
```
Before the phone can stream, set `webrtcAdditionalHosts` in `infra/mediamtx.yml` to the address the phone uses to reach Malak's PC (Tailscale or hotspot IP). Phone publishes (WHIP) to `http://<ip>:8889/phone/whip`; RTSP for the frame grabber is `rtsp://<ip>:8554/phone`.

**Backend (mock data)** — from `/backend`, venv active:
```
pip install -r requirements.txt
python -m pytest -q
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
Interactive docs: http://localhost:8000/docs. The frozen-candidate spec is `docs/openapi.json` (REST only; `WS /events` is documented in `app/main.py`: messages `{type, stage, ts, detail}`, stages `transcribing`, `searching`, `answering`, `done`, `idle`).

**Mock `/ask`** (Nour: use this from the app now):
```
curl -F "audio=@q.wav" -F "language=en" http://<ip>:8000/ask
```
returns `{transcript, language, answer, frame_ids, confidence}`.

## 10c. Real pipeline (Malak) and proposed `/search` contract

Backend modules (`backend/app/`): `stt.py` (faster-whisper), `search.py` (client for Rana's `/search`), `vlm.py` (Hugging Face transformers, 4-bit), `safety.py` (system prompt, banned-word filter, mixed-script check, "I'm not sure"), `routing.py` (now vs. memory questions), `pipeline.py` (ties them together).

**Two kinds of question.** `routing.py` sends questions about the present ("What's in front of me?", "ماذا يوجد أمامي؟", "Qu'y a-t-il devant moi ?") to the newest `NOW_FRAMES` frames from the last `NOW_WINDOW_S` seconds, using `/search` with `start` set. There is no score threshold here, because CLIP similarity to such a question is meaningless. If no frame is recent, the answer is "I'm not sure". Memory questions ("the door I just passed", any past-tense cue) and questions with no cue use hybrid search and `SEARCH_MIN_SCORE`.

**Mixed-script check.** The 2B model sometimes leaks Chinese or English words into Arabic answers ("ولا有任何 نص", "مirror"). In the Day 3 benchmark that was 9 of 18 Arabic answers. `safety.problem()` flags any CJK/Cyrillic/Thai/Hangul text, Latin words in Arabic answers, and Arabic words in English/French answers. Words that appear in the frames' OCR text or in the question are allowed, so signs can still be quoted exactly. A flagged answer is retried once with a "write every word in <language>" note, then replaced by "I'm not sure".

Test the real pipeline without Rana's service: put images in `backend/test_images/` (git-ignored, they may contain people), then in `.env` set `MOCK=0` and `MOCK_SEARCH=1`, run uvicorn, and POST a recorded question to `/ask`.

Benchmarks (Day 2/3), from `/backend`:
```
python test_whisper.py clips/en.m4a clips/ar.m4a --models small medium
python test_vlm.py --models Qwen/Qwen3-VL-2B-Instruct Qwen/Qwen3-VL-4B-Instruct
```

**Proposed contract for Rana's `POST /search` (to agree and freeze):**
```
request : {"text": str, "start": iso|null, "end": iso|null, "k": int}
response: {"frames": [{"id": int, "timestamp": iso, "score": 0..1, "ocr_text": str,
                        "objects": [str], "image_url": "/frames/42/image"}]}
```
Plus `GET /frames/{id}/image` returning the JPEG bytes (needed so the VLM can see the frame). `score` must be a 0-1 hybrid score; below `SEARCH_MIN_SCORE` (default 0.25) the assistant answers "I'm not sure".

## 10d. UI design

Figma mockups for the Flutter app and the dashboard, plus accessibility rules and colour tokens: see [docs/DESIGN.md](docs/DESIGN.md).

## 11. Decisions and open items

- **Simplified (not needed):** WhisperFlow, Ollama, Tailscale (unless different networks), Tesseract, PaddleOCR (use EasyOCR), SQLAlchemy/Alembic and APScheduler (optional), using both hls.js and a WebRTC player (pick one), Docker for Rana (native Postgres is fine).

- **Final stack decision (Nov 5):** speech to text = **faster-whisper** (Whisper models from Hugging Face; start with `small`, also try `medium` and `large-v3-turbo` for Arabic). Vision-language model = **Hugging Face `transformers`**, 4-bit, `Qwen/Qwen3-VL-2B-Instruct` first, `Qwen/Qwen3-VL-4B-Instruct` as a stretch. **No Ollama.** WhisperFlow was rejected: it is a streaming speech-to-text library (cannot describe images), defaults to an English-only model, and we do not need streaming because the app sends a short recording.
- **Model choice is settled by measurement, not opinion:** run `test_whisper.py` and `test_vlm.py`, compare Arabic and English quality, speed and VRAM, then keep the best that fits under 5.5 GB total. Gemma 3 4B is only a backup (needs a Hugging Face login and license acceptance).
- **Why the VLM can be small:** Rana's OCR and object labels already read text and name objects; both are passed to the VLM together with the frames.
- **VRAM:** Qwen3-VL-4B in 4-bit may be too big next to Whisper (one article estimates 4-5 GB, not yet measured). Start with the 2B model. Fallback if bitsandbytes will not install on Windows: `VLM_QUANT=none` with the 2B model in fp16 and Whisper on CPU (`WHISPER_DEVICE=cpu`).

- **Whisper size vs VRAM:** start with `small`; `medium` plus a 3–4 GB VLM may exceed the 5.5 GB budget. Decide after measuring (step 10).
- **Translation for CLIP search:** Whisper can translate Arabic speech straight to English (`task="translate"`), which may remove the need for a separate translation model.
- **WHIP:** `flutter_webrtc` has no built-in publisher for MediaMTX; Nour sends the SDP offer to MediaMTX's WHIP endpoint (`/<path>/whip`) herself. Prove this in week 1.
- **Ports:** Malak's FastAPI and Rana's FastAPI are separate services; agree on ports in `.env.example`.
