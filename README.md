# Nazra — An AI That Describes the World Out Loud

**Nazra** (نظرة, "a look") is the name of the app and the project. The GitHub repo is [malakfaour/Nazra-AI](https://github.com/malakfaour/Nazra-AI) (renamed from `world-describer`; the old URL redirects). The detailed final plan is shared by the team as a document (add it to `docs/` when finalised). Design and colour palette: [docs/DESIGN.md](docs/DESIGN.md).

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
| **Friend C** | **Malak Faour** | FastAPI, Whisper, vision model (Gemini API), Q&A pipeline, EN/AR, safety layer, docker-compose and MediaMTX, accuracy testing |

> The project plan PDF calls Malak "Malak". In this README she is Friend C.
> The frame timeline was moved to Rana (Friend B) to lighten Nour (Friend A), who has Flutter plus the dashboard. Adjust if needed.

### Hardware

| Person | Machine | What it can run |
|---|---|---|
| Malak (C) | RTX 4050, 6 GB VRAM | Backend + Whisper small on the **CPU**. The vision model runs in the cloud (Gemini), so the GPU is only needed for the optional offline fallback (section 10e). |
| Nour (A) | MX130, 2 GB | No AI models. Flutter, Android Studio, Node, Vite. RAM is the limit, not the GPU. Use a **real phone**, skip the emulator. |
| Rana (B) | MX130, 2 GB | YOLO nano, OCR, CLIP, Postgres, all on **CPU**. Process sampled frames, not every frame. Install Postgres natively if RAM is tight. |

The MX130 is treated as unusable for AI. Nour and Rana develop against **mocks of `/ask`**. Whisper runs on Malak's PC; the vision model is Google's Gemini API.

---

## 2. Architecture

| Flow | Path |
|---|---|
| Video in | Flutter app → (WebRTC) MediaMTX → Frame grabber (Rana) → CV + OCR + object labels (YOLO optional + CLIP) + CLIP embedding → JPEG on disk + Postgres / pgvector |
| Question in | Flutter app → (audio) FastAPI (Malak) → Whisper → translate / embed → hybrid search over Postgres / pgvector |
| Answer out | Retrieved frames → vision model, Gemini API (answers only from those frames) → safety filter → text answer → spoken by `flutter_tts` in the app |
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

Per-part docs: [vision/README.md](vision/README.md) (Rana: frames, OCR, search, retention, tests and results).

---

## 3. Agreed API (freeze in week 1)

| Endpoint | Owner | Purpose |
|---|---|---|
| `POST /ingest/frame` | Rana | Takes image, timestamp and device id. Returns frame id, OCR text, objects. |
| `POST /search` | Rana | Takes text, time range, k. Returns frames with scores. |
| `POST /ask` | Malak | Takes audio and language. Returns transcript, answer text, frame ids, confidence. |
| `GET /frames`, `GET /qa-history` | Rana / Malak | Used by the dashboard. |
| `GET /memory/summary`, `GET /frames/{id}/image?thumb=true` | Malak | App home memory card and answer/history thumbnails (proxied from the vision service; faces already blurred). |
| `WS /events` | Malak | Live status. |
| `GET /health` | Malak | Health check (not in the original table, used in the skeleton). |

FastAPI generates the OpenAPI spec (`/docs`, `/openapi.json`). Malak shares it in week 1 and everyone agrees to freeze it.

---

## 4. What each person installs

### Malak Faour (Friend C) — AI and backend
- Git, VS Code, Python 3.11
- Docker Desktop with WSL2 (for MediaMTX, Postgres, compose)
- A **Gemini API key** from https://aistudio.google.com/apikey, pasted into `.env` as `GEMINI_API_KEY` (never commit it)
- Python (in `backend/.venv`, `pip install -r requirements.txt`): `fastapi`, `uvicorn[standard]`, `pydantic`, `httpx`, `websockets`, `python-multipart`, `faster-whisper`, `pillow`, `pytest`, `python-dotenv`. **No PyTorch needed.**
- Optional offline fallback only: NVIDIA driver, PyTorch with CUDA and `requirements-local.txt` (section 10e)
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
| faster-whisper (`small`, `int8`) | Speech to text EN/AR + translation to English for search | Yes (**CPU**, 0.45 GB) | CPU only, not needed |
| Gemini API (`gemini-3.5-flash-lite`) via httpx | Vision model: answers from retrieved frames only | Yes (cloud, needs internet + API key) | N/A |
| Optional fallback: PyTorch + transformers + `Qwen/Qwen3-VL-2B-Instruct` 4-bit | Offline vision model (section 10e) | Yes (GPU, ~9 GB disk) | No |
| Safety layer (code) | System prompt, banned-word filter, mixed-script check, "I'm not sure" fallback | Yes | N/A |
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
| Hugging Face | Where Whisper (Malak) and CLIP / OCR models (Rana) are downloaded from | Malak, Rana |
| Google AI Studio | Gemini API key for the vision model | Malak |

---

## 6. Phases

| When | Goal |
|---|---|
| Week 1 | **Contract.** OpenAPI spec and mock endpoints. Everyone sets up their environment. Nour streams a phone camera to MediaMTX. Rana saves a test image with OCR text to the DB. Malak runs Whisper (CPU) and the Gemini vision model and measures speed and answer quality. |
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
- **Faces are blurred** before anything is stored or sent to the cloud: in `/ingest/frame` before OCR, CLIP and saving (vision), and in the backend before a phone photo goes to Gemini or history. Detector: OpenCV YuNet (`assets/face_detection_yunet_2023mar.onnx`, 0.23 MB, MIT); each face box is padded 25%, pixelated and blurred. Without the model the system fails closed: frames are dropped (`reason: "privacy"`) and photos get HTTP 503, so no unblurred face is ever kept.
- A retention job deletes frames (files and database rows) older than `FRAME_RETENTION_HOURS` (default 4 hours). Keep only what you need.
- Test only with people who agree.
- **Cloud vision model:** at question time only the 1-3 retrieved frames (downscaled JPEG) and the question text are sent to Google's Gemini API; nothing is sent while just streaming. On the free tier, Google's terms allow prompts and images to be used to improve its products (and seen by human reviewers); a billing-enabled project does not. Check the current terms, avoid filming faces where possible, and ask the instructor whether this is acceptable.

---

## 8. Where to get the models

| Source | How |
|---|---|
| Hugging Face (huggingface.co) | Whisper (and Rana's CLIP model) download from here automatically on first use; files are cached in `C:\Users\<you>\.cache\huggingface` |
| Google AI Studio (aistudio.google.com) | Gemini API key. The vision model runs on Google's servers, nothing to download. |

---

## 9. Malak's step-by-step

> Since Nov 6 the vision model is the Gemini API and Whisper runs on the CPU, so no GPU setup is needed. Steps marked (fallback) only matter for the offline option in section 10e.

**Day 1 — environment**
1. (fallback) Update the NVIDIA driver, run `nvidia-smi` to confirm the GPU is visible.
2. Install Git, VS Code, Python 3.11, Docker Desktop (WSL2 backend).
3. Create the shared GitHub repo with `/backend /vision /app /dashboard /infra`, invite Nour and Rana.
4. Create a venv in `backend/` and `pip install -r requirements.txt` (no PyTorch).

**Day 2 — test Whisper**
5. Record one English and one Arabic question into `backend/clips/`, then `python test_whisper.py clips/en.m4a clips/ar.m4a` (Whisper `small` on the CPU; prints transcript, English translation and timings).
6. Only if the Arabic transcript is poor: add `--models small large-v3-turbo` (~1.6 GB more) and compare.

**Day 3 — test the vision model**
7. Create a Gemini API key at https://aistudio.google.com/apikey and put it in `.env` (`GEMINI_API_KEY=...`, `VLM_PROVIDER=gemini`).
8. Prepare ~10 test images: a sign, a door, a product label, a street scene, some with Arabic text.
9. `python test_vlm.py`: asks the same questions in English and Arabic for every image and saves `results/vlm_results_<date>-<time>.csv`. Rate each answer (0/1/2).
10. Compare with the earlier local Qwen3-VL-2B run (`results/vlm_results.csv`, Nov 5) for the test-results slide.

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

## 10c. Real pipeline (Malak) and the `/search` contract

Backend modules (`backend/app/`): `stt.py` (faster-whisper), `search.py` (client for Rana's `/search`), `vlm.py` (Gemini API by default, local Hugging Face model as fallback), `safety.py` (system prompt, banned-word filter, mixed-script check, "I'm not sure"), `routing.py` (now vs. memory questions), `pipeline.py` (ties them together).

**Two kinds of question.** `routing.py` sends questions about the present ("What's in front of me?", "ماذا يوجد أمامي؟", "Qu'y a-t-il devant moi ?") to the newest `NOW_FRAMES` frames from the last `NOW_WINDOW_S` seconds, using `/search` with `order: "recent"` and `start` set. There is no score threshold here, because CLIP similarity to such a question is meaningless. This includes "What can you see?", "Can you see a chair?", "Is there…?" and "Que vois-tu ?". If no frame is recent, the camera is not sending, and the answer says so: "I can't see anything right now. Please check that the camera is on." Before searching, chatter sentences ("Hello, how are you?", "blah blah") and repeated sentences are dropped from the search text (`routing.search_query`), because they pull the CLIP score down. Memory questions ("the door I just passed", any past-tense cue) and questions with no cue use hybrid search and `SEARCH_MIN_SCORE`.

**Visual Memory runtime.** Run `./scripts/start.ps1` from the repository root to start MediaMTX,
PostgreSQL, the Vision API, the frame grabber, and the backend. `./scripts/memory-status.ps1`
checks their local status and reports the latest saved observation without printing its
content. The phone must actively publish its authorized WHIP camera stream. Live Description
also sends individual frames directly to the backend for immediate speech; that path does not
save Visual Memory. Capture & Answer analyzes its captured photo without adding it to memory.

For "one minute ago", the backend searches around the query time minus 60 seconds with a
45-second tolerance on each side. Longer explicit durations use a tolerance of 5% of the
duration, bounded to 45–120 seconds. The returned frames are ordered by distance from the
requested time. "Earlier today" and "yesterday" use Lebanon calendar boundaries converted
to UTC. Object last-seen questions combine recent and semantic candidates, then verify the
newest plausible images with Gemini before answering in the past tense. The default four-hour
retention means yesterday normally has no saved images; the answer says so rather than
inventing a scene. These queries require the Vision API and PostgreSQL to be reachable.

**Cannot reach the vision model or Rana's search** (no internet, bad key, rate limit, her laptop or Tailscale down): the answer is "Sorry, I can't answer right now. Please try again in a moment." (EN/AR/FR) and `WS /events` sends stage `error`, so the user always hears something instead of the app getting an HTTP 500. One automatic retry on Gemini HTTP 429/500/503.

**Silent recording** (button pressed, nothing said): the answer is "I didn't hear a question. Please try again." and nothing is searched. Without this, a blank question would reach `/search`, which treats blank text as "newest frames", and the assistant would describe the last view unasked.

**Startup and history.** With `MOCK=0`, Whisper loads in the background at startup (`WHISPER_PRELOAD=1`, about 7 s), so the first question is no slower than the rest. `GET /qa-history` is kept in `QA_HISTORY_FILE` (default `backend/data/qa_history.jsonl`, git-ignored) and survives restarts; entries older than `FRAME_RETENTION_HOURS` are dropped, like the frames. CORS is on (`CORS_ORIGINS`, default `*`) so a browser dashboard can read `/qa-history`.

**Mixed-script check.** The local 2B model sometimes leaks Chinese or English words into Arabic answers ("ولا有任何 نص", "مirror"). In the Day 3 benchmark that was 9 of 18 Arabic answers. `safety.problem()` flags any CJK/Cyrillic/Thai/Hangul text, Latin words in Arabic answers, and Arabic words in English/French answers. Words that appear in the frames' OCR text or in the question are allowed, so signs can still be quoted exactly. A flagged answer is retried once with a "write every word in <language>" note, then replaced by "I'm not sure".

Test the real pipeline without Rana's service: put images in `backend/test_images/` (git-ignored, they may contain people), then in `.env` set `MOCK=0` and `MOCK_SEARCH=1`, run uvicorn, and POST a recorded question to `/ask`.

Benchmarks (Day 2/3), from `/backend`:
```
python test_whisper.py clips/en.m4a clips/ar.m4a
python test_vlm.py                      # Gemini (needs GEMINI_API_KEY)
python test_vlm.py --provider local     # offline fallback, see 10e
```

**`/search` contract (Rana's service, implemented, see [vision/README.md](vision/README.md)):**
```
request : {"text": str (English), "start": iso|null, "end": iso|null, "k": int, "order": "score"|"recent"}
response: {"frames": [{"id": int, "timestamp": iso, "score": 0..1, "ocr_text": str,
                        "objects": [str], "image_url": "/frames/42/image"}]}   best first
```
`order: "recent"` (or a blank `text`) returns the newest `k` frames in the time window with score 1.0. `/ask` always sends English `text`: for Arabic and French questions that is Whisper's English translation, because CLIP works in English. For memory questions it also sends `text_original`, the question as spoken, which Rana matches against the OCR text too (keeping the better score), so an Arabic question can find an Arabic sign. `NOW_WINDOW_S` is 60 s because the grabber needs about 12 s per frame (up to ~50 s for text pages) and stamps frames with the capture time. `GET /frames/{id}/image` returns the JPEG the vision model looks at. Below `SEARCH_MIN_SCORE` (default 0.5, tuned by Rana: right answers scored at least 0.555, the highest wrong one 0.42) the assistant answers "I'm not sure" without calling the vision model.

**Run against the real search:** start Rana's service (`uvicorn api:create_app --factory --host 0.0.0.0 --port 8001` in `/vision`), then in `.env` set `MOCK=0`, `MOCK_SEARCH=0` and `SEARCH_URL=http://localhost:8001` (or the address of the PC running it).

## 10d. UI design

Figma mockups for the Flutter app and the dashboard, plus accessibility rules and colour tokens: see [docs/DESIGN.md](docs/DESIGN.md).

## 10e. Optional offline fallback: local vision model

The default is Gemini. If there is no internet at the demo, the same pipeline can run the vision model locally on the RTX 4050 (`VLM_PROVIDER=local`). This costs about **9 GB of disk** (PyTorch ~4.4 GB + `Qwen/Qwen3-VL-2B-Instruct` ~4.3 GB) and was measured on Nov 5 at 1–7 s per answer, with weak Arabic (9 of 18 answers mixed in other scripts before the check).

```
pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124
pip install -r requirements-local.txt
```
Then in `.env`: `VLM_PROVIDER=local` (the model downloads on first use). Install it only if you need it; recording a backup demo video is cheaper.

## 11. Decisions and open items

- **Simplified (not needed):** WhisperFlow, Ollama, Tailscale (unless different networks), Tesseract, PaddleOCR (use EasyOCR), SQLAlchemy/Alembic and APScheduler (optional), using both hls.js and a WebRTC player (pick one), Docker for Rana (native Postgres is fine).

- **Stack change (Nov 6): cloud vision model.** The vision model is now the **Gemini API** (`gemini-3.5-flash-lite`, `VLM_PROVIDER=gemini`) instead of a local model, to save about 8.5 GB of disk (PyTorch + Qwen3-VL-2B) and for better Arabic and text reading. Whisper `small` stays local and runs on the CPU. Trade-offs: needs internet and an API key during the demo, and frames leave the PC (see Rules → Privacy). The local Qwen3-VL-2B path stays in the code as an optional fallback (10e). The 4B model was dropped earlier (8.9 GB download).
- **Final stack decision (Nov 5, updated Nov 6):** speech to text = **faster-whisper** `small` on the CPU (try `large-v3-turbo` only if Arabic is poor). Vision model = Gemini API. **No Ollama.** WhisperFlow was rejected: it is a streaming speech-to-text library (cannot describe images), defaults to an English-only model, and we do not need streaming because the app sends a short recording.
- **Measure, then present:** run `test_whisper.py` and `test_vlm.py`, and compare Gemini with the Nov 5 local Qwen3-VL-2B results (quality, speed, Arabic) in the test results.
- **Why the VLM can be small:** Rana's OCR and object labels already read text and name objects; both are passed to the VLM together with the frames.
- **Whisper on CPU:** `small` with `int8` takes a few seconds for a short question and needs no GPU. Set `WHISPER_DEVICE=cuda` only if it is too slow (that needs the CUDA libraries, e.g. from the PyTorch install).
- **Translation for CLIP search:** Whisper can translate Arabic speech straight to English (`task="translate"`), which may remove the need for a separate translation model.
- **WHIP:** `flutter_webrtc` has no built-in publisher for MediaMTX; Nour sends the SDP offer to MediaMTX's WHIP endpoint (`/<path>/whip`) herself. Prove this in week 1.
- **Ports:** Malak's FastAPI and Rana's FastAPI are separate services; agree on ports in `.env.example`.
