import os
import secrets
import sqlite3
import json
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, request, session
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from analyzers import ai_reviewer, static_analyzer

load_dotenv()
app = Flask(__name__, static_folder="static", static_url_path="")
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
MAX_CHARS = 20000
LANGUAGES = {"python", "javascript", "typescript", "java", "c", "cpp", "go", "php"}
RANK = {"error": 0, "warning": 1, "info": 2}
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATABASE = DATA_DIR / "code_diagnostics.db"
MAX_UPLOAD_BYTES = 1024 * 1024
TEXT_EXTENSIONS = {
    "py": "python", "js": "javascript", "jsx": "javascript", "ts": "typescript",
    "tsx": "typescript", "java": "java", "c": "c", "h": "c", "cpp": "cpp",
    "cc": "cpp", "hpp": "cpp", "go": "go", "php": "php", "html": "javascript",
    "css": "javascript", "json": "javascript", "txt": "python", "md": "python",
    "sql": "python", "yaml": "python", "yml": "python", "xml": "python",
}


@contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db():
    with get_db() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS histories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                filename TEXT,
                language TEXT NOT NULL,
                code TEXT NOT NULL,
                summary TEXT,
                score INTEGER,
                findings TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
        """)


@app.before_request
def ensure_database():
    init_db()


def current_user_id():
    return session.get("user_id")


def require_login():
    if not current_user_id():
        return jsonify(error="Please sign in first."), 401
    return None


@app.get("/")
def index():
    if not current_user_id():
        return redirect("/login")
    return app.send_static_file("index.html")


@app.get("/login")
def login_page():
    if current_user_id():
        return redirect("/")
    return app.send_static_file("login.html")


@app.post("/api/register")
def register():
    body = request.get_json(silent=True) or {}
    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        return jsonify(error="Enter a valid email address."), 400
    if len(password) < 8:
        return jsonify(error="Password must be at least 8 characters."), 400
    with get_db() as db:
        if db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone():
            return jsonify(error="An account with this email already exists."), 409
        cursor = db.execute(
            "INSERT INTO users (email, password_hash, created_at) VALUES (?, ?, ?)",
            (email, generate_password_hash(password), datetime.now(timezone.utc).isoformat()),
        )
        user_id = cursor.lastrowid
    session.clear()
    session["user_id"] = user_id
    session["email"] = email
    return jsonify(email=email)


@app.post("/api/login")
def login():
    body = request.get_json(silent=True) or {}
    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))
    with get_db() as db:
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify(error="Email or password is incorrect."), 401
    session.clear()
    session["user_id"] = user["id"]
    session["email"] = user["email"]
    return jsonify(email=user["email"])


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/me")
def me():
    user_id = current_user_id()
    if not user_id:
        return jsonify(authenticated=False)
    return jsonify(authenticated=True, email=session.get("email"))


@app.get("/api/health")
def health():
    return jsonify(ai_reviewer.provider_info())


@app.post("/api/upload")
def upload():
    denied = require_login()
    if denied:
        return denied
    uploaded = request.files.get("file")
    if not uploaded or not uploaded.filename:
        return jsonify(error="Choose a file to upload."), 400
    filename = secure_filename(uploaded.filename)
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in TEXT_EXTENSIONS:
        return jsonify(error="Unsupported file type. Upload a source code or text file."), 400
    content = uploaded.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        return jsonify(error="File is too large. The limit is 1 MB."), 413
    try:
        code = content.decode("utf-8")
    except UnicodeDecodeError:
        return jsonify(error="The file must be UTF-8 text."), 400
    if len(code) > MAX_CHARS:
        code = code[:MAX_CHARS]
    return jsonify(code=code, filename=filename, language=TEXT_EXTENSIONS[extension])


@app.get("/api/history")
def history():
    denied = require_login()
    if denied:
        return denied
    with get_db() as db:
        rows = db.execute(
            "SELECT id, filename, language, summary, score, created_at "
            "FROM histories WHERE user_id = ? ORDER BY created_at DESC LIMIT 100",
            (current_user_id(),),
        ).fetchall()
    return jsonify(items=[
        {
            "id": row["id"],
            "filename": row["filename"],
            "language": row["language"],
            "summary": row["summary"],
            "score": row["score"],
            "created_at": row["created_at"],
        }
        for row in rows
    ])


@app.get("/api/history/<int:history_id>")
def history_detail(history_id):
    denied = require_login()
    if denied:
        return denied
    with get_db() as db:
        row = db.execute(
            "SELECT * FROM histories WHERE id = ? AND user_id = ?",
            (history_id, current_user_id()),
        ).fetchone()
    if not row:
        return jsonify(error="History item not found."), 404
    return jsonify(
        id=row["id"],
        filename=row["filename"],
        language=row["language"],
        code=row["code"],
        summary=row["summary"],
        score=row["score"],
        findings=json.loads(row["findings"]),
        created_at=row["created_at"],
    )


@app.delete("/api/history/<int:history_id>")
def delete_history(history_id):
    denied = require_login()
    if denied:
        return denied
    with get_db() as db:
        db.execute(
            "DELETE FROM histories WHERE id = ? AND user_id = ?",
            (history_id, current_user_id()),
        )
    return jsonify(ok=True)


@app.post("/api/analyze")
def analyze():
    denied = require_login()
    if denied:
        return denied
    body = request.get_json(silent=True) or {}
    code = body.get("code", "")
    language = body.get("language", "python")
    filename = str(body.get("filename", "")).strip() or None
    use_ai = bool(body.get("use_ai", True))
    if not code.strip():
        return jsonify(error="Paste some code to analyze."), 400
    if len(code) > MAX_CHARS:
        return jsonify(error=f"Code is too long. The limit is {MAX_CHARS} characters."), 400
    if language not in LANGUAGES:
        return jsonify(error="Unsupported language."), 400

    findings = static_analyzer.analyze(code, language)
    summary, score, notice = "", None, None
    if use_ai:
        try:
            result = ai_reviewer.review(code, language)
            summary, score = result["summary"], result["score"]
            findings += result["issues"]
        except ai_reviewer.AIUnavailable as e:
            notice = str(e)
        except Exception as e:  # network or provider failure should not break the page
            notice = f"AI review failed: {e}"

    findings.sort(key=lambda f: (f["line"], RANK[f["severity"]]))
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in RANK}
    with get_db() as db:
        db.execute(
            "INSERT INTO histories "
            "(user_id, filename, language, code, summary, score, findings, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                current_user_id(),
                filename,
                language,
                code,
                summary,
                score,
                json.dumps(findings),
                datetime.now(timezone.utc).isoformat(),
            )
        )
    return jsonify(findings=findings, counts=counts, summary=summary, score=score,
                   notice=notice, ai=ai_reviewer.provider_info() if use_ai else None)


if __name__ == "__main__":
    app.run(debug=True, port=int(os.getenv("PORT", 5000)))
