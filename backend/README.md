# College Helpdesk Chatbot

FAQ chatbot using **TF-IDF + Logistic Regression** (per-FAQ answers) and a Flask API.

## Quick start

```bash
cd backend
pip install -r requirements.txt
cp .env.example .env
# Edit .env — set ADMIN_API_KEY if you use POST /api/admin/faq
python app.py
```

- **Flask UI:** http://127.0.0.1:5000  
- **Next.js UI:** run the `frontend` app separately; it proxies chat to Flask via `CHAT_BACKEND_URL`.

## Environment (`.env`)

| Variable | Purpose |
|----------|---------|
| `ADMIN_API_KEY` | Required for `POST /api/admin/faq`. Send `Authorization: Bearer <key>` or `X-Admin-Key: <key>`. |
| `CORS_ORIGINS` | Comma-separated origins allowed to call `/api/*` on Flask (default includes localhost Next + Flask). |
| `FLASK_DEBUG` | `1` / `true` for dev (default `1`). Use `0` for demos that should not expose the debugger. |
| `FLASK_HOST` | Default `0.0.0.0` (reliable for local Next + class demos). Use `127.0.0.1` if you want to block LAN access. |
| `FLASK_PORT` | Default `5000`. |
| `MIN_CONFIDENCE` | Min classifier probability (0–1) before the “please rephrase” fallback. Default `0.35`. |
| `RATE_LIMIT_WINDOW_SEC` | Sliding window for chat rate limit (default `60`). |
| `RATE_LIMIT_MAX` | Max `POST /api/chat` requests per IP per window (default `60`). |

Copy `backend/.env.example` to `backend/.env` and adjust.

## Features

- Seven intent families (admissions, exams, fees, facilities, clubs, faculty, general) with **one trained label per FAQ row** so answers match the question, not just the intent.
- **Thread-safe** training and inference (no reading pickles while they are being written).
- **Rate limiting** on `/api/chat` (in-memory; fine for class projects).
- **Restricted admin** FAQ endpoint when `ADMIN_API_KEY` is set.

## Project structure

```
backend/
├── app.py
├── nlp_engine.py
├── requirements.txt
├── .env.example
├── data/faqs.json
├── model/          # generated on first run
└── templates/
```

## API

### `POST /api/chat`

```json
{ "message": "Where is the library?" }
```

Response includes `answer`, `intent`, `confidence`, `response_time_ms`.

### `POST /api/admin/faq`

Headers: `Authorization: Bearer <ADMIN_API_KEY>` **or** `X-Admin-Key: <ADMIN_API_KEY>`  

Body: `{ "intent", "question", "answer" }`

Returns `503` if `ADMIN_API_KEY` is not set; `401` if the key is wrong or missing.

### `GET /api/health`

`{ "status": "ok" }`

## Extending FAQs

1. Edit `data/faqs.json` and restart the app (model reloads from disk on startup), or  
2. Use `/api/admin/faq` with a valid admin key (retrains automatically).

## Production note

Use a WSGI server (e.g. gunicorn) and `FLASK_DEBUG=0`, strong `ADMIN_API_KEY`, and tighter `CORS_ORIGINS`.
