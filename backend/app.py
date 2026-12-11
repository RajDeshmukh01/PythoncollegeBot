"""
College Helpdesk Chatbot — Flask Backend
Run: python app.py
"""

import os
import time
from collections import defaultdict

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request
from flask_cors import CORS

from nlp_engine import ChatbotEngine, train

load_dotenv()


def _parse_cors_origins() -> list[str]:
    raw = os.environ.get(
        "CORS_ORIGINS",
        "http://127.0.0.1:3000,http://localhost:3000,"
        "http://127.0.0.1:5000,http://localhost:5000",
    )
    return [o.strip() for o in raw.split(",") if o.strip()]


app = Flask(__name__, template_folder="templates", static_folder="static")
CORS(app, resources={r"/api/*": {"origins": _parse_cors_origins()}})

engine = ChatbotEngine()

# Simple in-memory rate limit (fine for class demos; use Redis etc. in production).
_rate_window_sec = int(os.environ.get("RATE_LIMIT_WINDOW_SEC", "60"))
_rate_max = int(os.environ.get("RATE_LIMIT_MAX", "60"))
_rate_buckets: dict[str, list[float]] = defaultdict(list)


def _client_ip() -> str:
    return request.headers.get("X-Forwarded-For", request.remote_addr or "unknown").split(",")[0].strip()


def _rate_limited() -> bool:
    now = time.time()
    ip = _client_ip()
    bucket = _rate_buckets[ip]
    bucket[:] = [t for t in bucket if now - t < _rate_window_sec]
    if len(bucket) >= _rate_max:
        return True
    bucket.append(now)
    return False


def _admin_key_configured() -> bool:
    return bool(os.environ.get("ADMIN_API_KEY", "").strip())


def _admin_authorized() -> bool:
    key = os.environ.get("ADMIN_API_KEY", "").strip()
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:].strip() == key
    return request.headers.get("X-Admin-Key", "").strip() == key


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/chat", methods=["POST"])
def chat():
    """
    POST /api/chat
    Body: { "message": "user query text" }
    """
    if _rate_limited():
        return jsonify({"error": "Too many requests. Please wait a moment and try again."}), 429

    data = request.get_json(silent=True)
    if not data or not str(data.get("message", "")).strip():
        return jsonify({"error": "Empty message"}), 400

    user_message = str(data["message"]).strip()[:500]

    start = time.perf_counter()
    result = engine.predict(user_message)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 1)

    return jsonify(
        {
            "answer": result["answer"],
            "intent": result["intent"],
            "confidence": result["confidence"],
            "response_time_ms": elapsed_ms,
        }
    )


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


@app.route("/api/admin/faq", methods=["POST"])
def add_faq():
    """
    POST /api/admin/faq
    Header: Authorization: Bearer <ADMIN_API_KEY>  OR  X-Admin-Key: <ADMIN_API_KEY>
    Body: { "intent": "...", "question": "...", "answer": "..." }
    """
    if not _admin_key_configured():
        return jsonify(
            {
                "error": "ADMIN_API_KEY is not set. Add it to backend/.env (see .env.example) "
                "to enable this endpoint."
            }
        ), 503

    if not _admin_authorized():
        return jsonify(
            {
                "error": "Invalid or missing admin credentials. "
                "Send Authorization: Bearer <key> or X-Admin-Key: <key>."
            }
        ), 401

    import json

    data = request.get_json(silent=True)
    required = {"intent", "question", "answer"}
    if not data or not required.issubset(data):
        return jsonify({"error": f"Required fields: {required}"}), 400

    faq_path = os.path.join(os.path.dirname(__file__), "data", "faqs.json")
    with open(faq_path, encoding="utf-8") as f:
        faqs = json.load(f)

    faqs.append(
        {
            "intent": data["intent"],
            "question": data["question"],
            "answer": data["answer"],
        }
    )

    with open(faq_path, "w", encoding="utf-8") as f:
        json.dump(faqs, f, indent=2, ensure_ascii=False)

    acc = train(faq_path)
    engine._load()

    return jsonify({"message": "FAQ added and model retrained.", "accuracy": acc})


if __name__ == "__main__":
    debug = os.environ.get("FLASK_DEBUG", "1").strip().lower() in ("1", "true", "yes")
    # 0.0.0.0 accepts IPv4 connections to 127.0.0.1 and avoids some localhost/IPv6 mismatches in class setups.
    host = os.environ.get("FLASK_HOST", "0.0.0.0")
    port = int(os.environ.get("FLASK_PORT", "5000"))
    app.run(debug=debug, host=host, port=port)
