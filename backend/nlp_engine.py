"""
NLP Engine for College Helpdesk Chatbot
Uses TF-IDF + Logistic Regression as described in the PRD.
"""

from __future__ import annotations

import json
import os
import pickle
import re
import threading
from collections import Counter

import nltk
from nltk.corpus import stopwords
from nltk.stem import PorterStemmer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import train_test_split

MODEL_DIR = os.path.join(os.path.dirname(__file__), "model")
os.makedirs(MODEL_DIR, exist_ok=True)

VECTORIZER_PATH = os.path.join(MODEL_DIR, "vectorizer.pkl")
CLASSIFIER_PATH = os.path.join(MODEL_DIR, "classifier.pkl")
RESPONSES_PATH = os.path.join(MODEL_DIR, "responses.pkl")

# Serialize training, loading, and inference so pickles are never read mid-write.
_engine_lock = threading.RLock()

stemmer = PorterStemmer()


def _ensure_nltk() -> None:
    try:
        nltk.data.find("corpora/stopwords")
    except LookupError:
        nltk.download("stopwords", quiet=True)
    try:
        nltk.data.find("tokenizers/punkt")
    except LookupError:
        nltk.download("punkt", quiet=True)


_ensure_nltk()
stop_words = set(stopwords.words("english"))


def _min_confidence() -> float:
    return float(os.environ.get("MIN_CONFIDENCE", "0.35"))


# ─── TEXT PREPROCESSING ───────────────────────────────────────────────────────


def preprocess(text: str) -> str:
    """Lowercase → keep Unicode letters/numbers → remove punctuation → stopwords → stem."""
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text).strip()
    tokens = text.split()
    tokens = [stemmer.stem(t) for t in tokens if t not in stop_words]
    return " ".join(tokens)


# ─── DATA AUGMENTATION ────────────────────────────────────────────────────────

PARAPHRASE_TEMPLATES = [
    "{q}",
    "I want to know about {q}",
    "Can you tell me {q}",
    "Please help me with {q}",
    "I have a question about {q}",
    "What is the information on {q}",
]


def augment_samples(question: str, faq_index: int, n: int = 5):
    """Simple augmentation by wrapping in templates. Label = FAQ row index (one answer per row)."""
    samples = []
    for tmpl in PARAPHRASE_TEMPLATES[:n]:
        text = tmpl.format(q=question.lower().rstrip("?"))
        samples.append((text, faq_index))
    return samples


# ─── TRAINING ─────────────────────────────────────────────────────────────────


def _train_impl(faq_path: str | None = None) -> float:
    """Train and persist; caller must hold _engine_lock."""
    if faq_path is None:
        faq_path = os.path.join(os.path.dirname(__file__), "data", "faqs.json")

    with open(faq_path, encoding="utf-8") as f:
        faqs = json.load(f)

    faq_answers: list[str] = []
    faq_intents: list[str] = []
    X_raw: list[str] = []
    y: list[int] = []

    for idx, item in enumerate(faqs):
        question = item["question"]
        faq_answers.append(item["answer"])
        faq_intents.append(item["intent"])

        for text, label in augment_samples(question, idx):
            X_raw.append(preprocess(text))
            y.append(label)

    vectorizer = TfidfVectorizer(ngram_range=(1, 2), max_features=5000)
    X = vectorizer.fit_transform(X_raw)

    counts = Counter(y)
    # Stratify only when every class has enough samples for a hold-out split.
    use_stratify = len(y) >= 10 and min(counts.values()) >= 2

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=0.2,
        random_state=42,
        stratify=y if use_stratify else None,
    )
    clf = LogisticRegression(max_iter=300, C=5, solver="lbfgs")
    clf.fit(X_train, y_train)

    y_pred = clf.predict(X_test)
    acc = accuracy_score(y_test, y_pred)
    print(f"[NLP Engine] Accuracy: {acc:.3f}")
    print(classification_report(y_test, y_pred))

    bundle = {"answers": faq_answers, "intents": faq_intents}
    with open(VECTORIZER_PATH, "wb") as f:
        pickle.dump(vectorizer, f)
    with open(CLASSIFIER_PATH, "wb") as f:
        pickle.dump(clf, f)
    with open(RESPONSES_PATH, "wb") as f:
        pickle.dump(bundle, f)

    print("[NLP Engine] Model saved.")
    return acc


def train(faq_path: str | None = None) -> float:
    """Train TF-IDF + Logistic Regression model and persist to disk (thread-safe)."""
    with _engine_lock:
        return _train_impl(faq_path)


# ─── INFERENCE ────────────────────────────────────────────────────────────────


class ChatbotEngine:
    def __init__(self):
        self.faq_answers: list[str] = []
        self.faq_intents: list[str] = []
        self.vectorizer = None
        self.clf = None
        self._load()

    def _load(self):
        with _engine_lock:
            if not os.path.exists(CLASSIFIER_PATH):
                print("[NLP Engine] No model found. Training now...")
                _train_impl()

            with open(VECTORIZER_PATH, "rb") as f:
                self.vectorizer = pickle.load(f)
            with open(CLASSIFIER_PATH, "rb") as f:
                self.clf = pickle.load(f)
            with open(RESPONSES_PATH, "rb") as f:
                bundle = pickle.load(f)

            if (
                isinstance(bundle, dict)
                and "answers" in bundle
                and isinstance(bundle["answers"], list)
            ):
                self.faq_answers = bundle["answers"]
                self.faq_intents = bundle["intents"]
            else:
                print("[NLP Engine] Old response format detected. Retraining for per-FAQ answers...")
                _train_impl()
                with open(VECTORIZER_PATH, "rb") as f:
                    self.vectorizer = pickle.load(f)
                with open(CLASSIFIER_PATH, "rb") as f:
                    self.clf = pickle.load(f)
                with open(RESPONSES_PATH, "rb") as f:
                    bundle = pickle.load(f)
                self.faq_answers = bundle["answers"]
                self.faq_intents = bundle["intents"]

        print("[NLP Engine] Model loaded.")

    def predict(self, user_input: str) -> dict:
        """Return predicted intent, confidence, and answer for the best-matching FAQ row."""
        with _engine_lock:
            processed = preprocess(user_input)
            vec = self.vectorizer.transform([processed])
            faq_idx = int(self.clf.predict(vec)[0])
            proba = float(self.clf.predict_proba(vec).max())

            intent = (
                self.faq_intents[faq_idx]
                if 0 <= faq_idx < len(self.faq_intents)
                else "unknown"
            )
            answer = (
                self.faq_answers[faq_idx]
                if 0 <= faq_idx < len(self.faq_answers)
                else "I'm not sure about that. Please contact the helpdesk directly."
            )

            min_conf = _min_confidence()
            if proba < min_conf:
                answer = (
                    "I'm not sure I understood your question. Could you rephrase it? "
                    "You can ask about admissions, exams, fees, facilities, clubs, or faculty."
                )

        return {"intent": intent, "confidence": round(proba, 3), "answer": answer}


if __name__ == "__main__":
    train()
