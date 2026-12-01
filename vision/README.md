# Vision service (Rana): frames, OCR, search

Everything in this folder runs on the CPU. It receives frames, decides which ones to keep, reads the text in them,
labels what is in them, stores them, and finds them again when a question comes in.

```
phone -> MediaMTX --RTSP--> grabber.py --POST /ingest/frame--> api.py (port 8001)
                                                                 |  frame_filter.py  drop blurry / duplicate frames
                                                                 |  analyzer.py      OCR (EN + AR), CLIP embedding, object labels
                                                                 |  store.py         Postgres + pgvector, JPEG files on disk
Malak's /ask  ------------POST /search------------------------->|  search.py        hybrid score 0-1
                                                                 |  retention.py     deletes frames older than 4 h
```

## Files

| File | What it does |
|---|---|
| `api.py` | FastAPI app: `/ingest/frame`, `/search`, `/frames`, `/frames/{id}/image`, `/health` |
| `analyzer.py` | EasyOCR (English reader + Arabic reader, merged), CLIP embedding and zero-shot object labels |
| `frame_filter.py` | Blur check (Laplacian variance) and near-duplicate check (perceptual hash) |
| `search.py` | Hybrid ranking: CLIP similarity + fuzzy match on OCR text and labels |
| `store.py`, `schema.sql` | Postgres access and the `frames` table |
| `tts.py` / `supertonic_helper.py` | Supertonic (or Piper) text to speech behind `POST /tts` |
| `retention.py` | Background job that deletes rows and files older than `FRAME_RETENTION_HOURS` |
| `grabber.py` | Reads the RTSP stream (or a video file) at about 1 frame per second and posts frames to the API |
| `evaluate.py`, `label_probs.py` | Speed and search-quality tests; label tuning helper |
| `eval/questions.csv`, `results/` | The test questions and the saved results |
| `test_*.py` | 41 automated tests |
| `samples/` | Test images (git-ignored: they may contain people) |

## Set up (Windows, PowerShell)

Needs Python 3.11, Docker Desktop, and FFmpeg (`winget install -e --id Gyan.FFmpeg`, then restart the terminal).

```powershell
copy .env.example .env                                   # once, from the repo root
cd infra
docker compose --env-file ../.env up -d postgres         # Postgres 16 + pgvector
cd ..\vision
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt                          # large: PyTorch comes with easyocr / open_clip
```

The first run downloads the OCR and CLIP models (about 0.7 GB, cached afterwards).

From the repository root, `./scripts/start.ps1` starts MediaMTX, PostgreSQL, the Vision API,
the frame grabber, and the backend together. The grabber waits for a phone WHIP stream; it
does not activate the camera. Use `./scripts/memory-status.ps1` to check the development
pipeline without displaying saved images or OCR text. Live Description separately sends
frames to the backend for immediate answers. Its answers do not by themselves indicate
that Visual Memory is recording; saving requires the WHIP stream and the grabber.

## Run

From `/vision` with the venv active:

```powershell
uvicorn api:create_app --factory --host 0.0.0.0 --port 8001   # models load at start, about 1 minute
python grabber.py                                              # rtsp://localhost:8554/phone (from .env)
python grabber.py --source rtsp://<pc-ip>:8554/phone           # phone streaming to Malak's MediaMTX
python grabber.py --source samples/door.mp4                    # test with a video file
python -m pytest -q                                            # 41 tests
python evaluate.py                                             # speed + search quality (API must be running)
python label_probs.py                                          # CLIP label probabilities per sample image
```

Interactive API docs: http://localhost:8001/docs

## API

| Endpoint | Input | Output |
|---|---|---|
| `POST /ingest/frame` | multipart: `image`, `timestamp` (ISO, optional), `device_id` (default `phone`) | `{stored, reason, frame_id, ocr_text, objects}`. `reason` is `ok`, `blurry`, `duplicate` or `busy`; `frame_id` is `null` when not stored |
| `POST /search` | `{text, start, end, k, order, text_original}` (`start`, `end`, `order`, `text_original` optional) | `{frames: [{id, timestamp, score, ocr_text, objects, image_url}]}`, best first |
| `GET /frames/{id}/image` | `?thumb=1` for the thumbnail | the JPEG (404 if deleted by the retention job) |
| `GET /frames` | `start`, `end`, `limit` (default 50) | newest captured first, including `saved_at`, for the dashboard timeline |
| `GET /health` | | `{"status": "ok"}` |

`text_original` is the question as spoken (e.g. Arabic): `text` (English) is used for CLIP, and both are matched against
the OCR text (the better one counts). Missing or equal to `text`: nothing changes.

`/search` with a blank `text`, or `"order": "recent"`, returns the newest `k` frames with score 1.0 (for questions about
what is in front of the user right now).

## Text to speech

`POST /tts` with `{"text": "...", "language": "en" | "ar"}` returns a WAV (`audio/wav`), made on the laptop so the phone
needs no installed voice. Send it only text that already passed the safety filter. Max 1000 characters; longer answers are
split into chunks of at most 200 characters (sentence, then clause, then word boundaries) and spoken in order, so nothing
is cut off. Without the voice files it answers 503 and the rest of the API is unaffected.

**Supertonic 3 (default, `TTS_ENGINE=supertonic`).** English, Arabic and 29 more languages. Put the model in `models/supertonic`
(not in git): `onnx/` (the `*.onnx`, `tts.json`, `unicode_indexer.json` files) and `voice_styles/` (`M1.json` ...).
```powershell
git clone https://github.com/supertone-inc/supertonic D:\projects\supertonic
cd D:\projects\supertonic
python -m pip install huggingface_hub
hf download supertone-oss-archive/supertonic-3 --revision aafc6e32416a594460b32413efc49d7fe4ce6d46 --local-dir assets
xcopy assets\onnx D:\projects\Nazra-AI\models\supertonic\onnx\ /E /I
xcopy assets\voice_styles D:\projects\Nazra-AI\models\supertonic\voice_styles\ /E /I
```
The vision venv needs only `numpy` and `onnxruntime` (already there). `TTS_VOICE` (default `M1`), `TTS_SPEED` (1.05) and
`TTS_STEPS` (8) are optional. Weights: OpenRAIL-M license; `supertonic_helper.py` is the MIT sample code, unchanged.

**Piper (`TTS_ENGINE=piper`).** `pip install piper-tts`, then
`python -m piper.download_voices en_US-lessac-medium ar_JO-kareem-medium` inside `models\piper` (`TTS_VOICES_DIR`).

Voices load once at start-up. Quick check from PowerShell (Arabic text must be UTF-8 bytes, so use the Python or
`Invoke-RestMethod` form, not `curl.exe -d`):
```powershell
$b = @{ text = "I saw the chair twenty nine minutes ago"; language = "en" } | ConvertTo-Json
Invoke-RestMethod -Uri http://localhost:8001/tts -Method Post -ContentType "application/json" -Body ([Text.Encoding]::UTF8.GetBytes($b)) -OutFile hello.wav
```

## How it works

- **Capture.** `grabber.py` asks FFmpeg for about one frame per second. Only the newest frame is kept while the API is
  busy, so a slow CPU skips frames instead of building a queue. If the stream is not up yet it retries every 3 s.
- **Filter.** A frame is dropped if it is blurry (sharpness below `FRAME_MIN_SHARPNESS`) or resembles the immediately
  preceding saved frame within `FRAME_DUP_MAX_AGE_S` (20 seconds). Revisiting an earlier scene is retained, and an
  unchanged scene is saved periodically. Failed database inserts do not advance the duplicate filter.
- **OCR.** Small images are enlarged to at least 640 px first. English comes from an English-only reader and Arabic from
  an Arabic+English reader; English results lying on an Arabic line, and low-confidence ones, are dropped (the English
  reader reads Arabic as Latin junk, and the mixed reader confuses Latin letters with Arabic look-alikes).
- **Labels.** CLIP zero-shot over `door, stairs, sign, person, car, table, chair, window, elevator, bottle, product label,
  street`, plus never-reported "distractor" labels (wall, name plate, dark room, ...) so a picture that fits none of
  them is not forced onto one. A label is stored only if CLIP is at least `LABEL_MIN_PROB` (0.6) sure.
- **Storage.** A JPEG (longest side `FRAME_JPEG_MAX_SIDE`, 960 px) and a thumbnail go to `FRAME_STORAGE_DIR`; the row in
  Postgres holds path, time, OCR text, labels and the 512-number CLIP embedding. No face recognition anywhere.
- **Search score** (0 to 1) = `1 - (1 - 0.7 * clip) * (1 - 0.9 * text)`. `clip` is the CLIP text-to-image similarity,
  rescaled; `text` is the share of the query's content words found, with fuzzy matching so OCR slips such as `D0 NOT ENTFR`
  still match, in the OCR text and labels. A perfect visual match alone scores 0.7, an exact text match alone 0.9.
- **Retention.** Every 5 minutes, rows and files older than `FRAME_RETENTION_HOURS` (4) are deleted. Age counts from when
  the server stored the frame, not from the phone's clock, and only files inside the frame folder are ever removed.

## Settings (all optional, in `.env`)

| Setting | Default | Meaning |
|---|---|---|
| `FRAME_SAMPLE_INTERVAL_S` | 1 | seconds between frames taken from the stream |
| `FRAME_JPEG_MAX_SIDE` | 960 | longest side of stored images |
| `FRAME_STORAGE_DIR` | `./data/frames` | where JPEGs go (relative to the repo root) |
| `FRAME_RETENTION_HOURS` / `RETENTION_INTERVAL_S` | 4 / 300 | retention limit / how often the job runs |
| `TTS_ENGINE` / `TTS_SUPERTONIC_DIR` / `TTS_VOICES_DIR` | supertonic / `models/supertonic` / `models/piper` | text to speech engine and where its files are (from the repo root) |
| `FRAME_MIN_SHARPNESS` | 60 | frames below this are `blurry` |
| `FRAME_DUP_DISTANCE` / `FRAME_DUP_MAX_AGE_S` | 6 / 20 | duplicate sensitivity / maximum seconds to suppress an unchanged scene |
| `FRAME_SEND_MAX_AGE_S` | 30 | discard queued frames older than this before upload |
| `MEMORY_RELEVANCE_MIN_SCORE` | 0.25 | candidate threshold before Gemini verifies newest object sightings |
| `LABEL_MIN_PROB` | 0.6 | minimum CLIP confidence to store an object label |
| `SEARCH_CLIP_LOW` / `SEARCH_CLIP_HIGH` | 0.15 / 0.33 | CLIP similarity range mapped to 0..1 |
| `SEARCH_CLIP_STRENGTH` / `SEARCH_TEXT_STRENGTH` | 0.7 / 0.9 | maximum score from the visual / text evidence |
| `SEARCH_CANDIDATES` | 300 | frames ranked per search |
| `SEARCH_MIN_SCORE` | 0.25 (shared file) | below this the assistant says "I'm not sure". **Test data suggests 0.5** |

## Test results (6-7 November 2026)

Rana's laptop, CPU only. 14 images from `samples/` (signs, doors, stairs, product labels, English, Arabic and bilingual
text, a dark scene, a blurry one) and 34 questions in `eval/questions.csv` (19 English, 10 Arabic, 5 that nothing in the
images answers). Saved run: `results/search_20261106-235821.*`.

| Measure | Result |
|---|---|
| Images stored | 13 of 14 (the deliberately blurry one was rejected) |
| Time per stored frame (filter + OCR + CLIP + DB) | average 7.0 s, maximum 11.2 s |
| `/search` time | average 132 ms, 95th percentile 207 ms |
| Right image first | 96.6 % |
| Right image in top 3 | 96.6 % |
| Questions with no answer correctly below the threshold ("I'm not sure") | 100 % at `SEARCH_MIN_SCORE=0.5` (40 % at 0.25) |

How the tests changed the design:
- A dark door plaque was labelled `elevator` at 0.88 by CLIP, which made "Where is the elevator?" score 0.93. Fixed with
  distractor labels and the 0.6 label floor (`label_probs.py` prints the numbers used).
- Correct answers all scored at least 0.555 and the highest wrong one 0.42, so a threshold of 0.5 separates them.
- OCR on a small bilingual sign went from `Jg ~JI €9149 ... ممنوع الدخسول` to `DO NOT ENTER AUTHORIZED VEHICLES ONLY ممنوع الدخول`
  after dropping English junk on Arabic lines and enlarging small images.

Limits to know about:
- Very small text is not read (the word INGREDIENTS on a 367 px bottle label); that question scores low, so the assistant
  says "I'm not sure" rather than guessing.
- Speed depends on image size and on how busy the laptop is: the small samples took roughly 1-10 s per frame across
  runs (average 4.4 s on a quiet run, 7.0 s on the saved one), and the 894 px image 11-13 s. Phone frames (960 px)
  are at the slow end. Two OCR readers run on every kept frame, which is the main cost.
- The test set is small (14 images, one run). Thresholds were tuned on it, so re-run `evaluate.py` with real phone
  photos before the demo.
- The duplicate filter's memory is per device and resets when the server restarts.
