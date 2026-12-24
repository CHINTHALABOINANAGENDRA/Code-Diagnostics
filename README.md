# Code Diagnostics (Automated code diagnostics with AI)

Paste code, get line-by-line bugs, security problems and fix suggestions.

- **Backend:** Python + Flask
- **Frontend:** HTML, CSS, JavaScript (no build step)
- **Analysis:** two layers
  1. Rule checks. Python is parsed with the built-in `ast` module (Abstract Syntax Tree): unused imports, mutable default arguments, bare `except`, `eval`/`exec`, division by zero, unreachable code, shadowed built-ins, overly long or deeply nested functions. Other languages get pattern checks.
  2. AI review from a **free** model, merged into the same line-by-line view.

## Run it

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # Windows: copy .env.example .env
python app.py
```
Open http://localhost:5000

## Accounts, uploads, and history

- Sign in or create an account on the separate `/login` page before using the code workspace.
- Accounts and analysis history are stored locally in `data/code_diagnostics.db`.
- Uploaded source-code and text files can be loaded with the **Upload file** button.
- Each analysis is automatically saved to the signed-in user's private history. Open **History** in the code workspace to reopen or delete an entry.
- Upload access is limited to files explicitly selected by the user.
- Passwords are stored as salted hashes; never commit `.env` or `data/`.

## Choose a free AI model

**Option A: Ollama (default, fully local, no key)**
1. Install Ollama from https://ollama.com
2. `ollama pull qwen2.5-coder:3b` (use `qwen2.5-coder:1.5b` if your RAM is low, `qwen2.5-coder:7b` for better quality)

**Option B: Groq (free tier, needs a free API key)**
In `.env` set `AI_PROVIDER=groq` and `GROQ_API_KEY=...` (key from https://console.groq.com).

If the AI is unavailable, the app still returns the rule-based results and shows a notice.

## Structure
```
app.py                       Flask routes
analyzers/static_analyzer.py AST and pattern rules
analyzers/ai_reviewer.py     Ollama / Groq client, JSON parsing
static/                      index.html, style.css, app.js
```
