"""Fails (exit 1) if anything that looks like a real API key / private key is inside the project files.
Run before every commit/push:  python -m scripts.check_secrets      (also runs in GitHub Actions)"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {".git", "node_modules", ".venv", "dist", "__pycache__", ".pytest_cache"}
SKIP_FILES = {".env"}                              # real .env is git-ignored; checked separately below
PATTERNS = {
    "Google/Gemini API key (AIza...)": re.compile(r"AIza[0-9A-Za-z_\-]{35}"),
    "Google AI Studio key (AQ....)": re.compile(r"\bAQ\.[0-9A-Za-z_\-]{30,}"),
    "OpenAI-style key (sk-...)": re.compile(r"\bsk-[A-Za-z0-9]{32,}"),
    "Private key block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
ALLOW = ("AQ.Ab8RN6FAKEKEYFORTESTSONLY",)           # obviously fake key used in unit tests
bad = []
for f in ROOT.rglob("*"):
    if not f.is_file() or SKIP_DIRS & set(f.parts) or f.name in SKIP_FILES or f.suffix in {".png", ".zip", ".docx", ".pptx", ".db", ".jpg"}:
        continue
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        continue
    for name, pat in PATTERNS.items():
        for m in pat.finditer(text):
            if not any(a in m.group(0) for a in ALLOW):
                bad.append(f"{f.relative_to(ROOT)}: {name}")
gi = (ROOT / ".gitignore").read_text() if (ROOT / ".gitignore").exists() else ""
if not re.search(r"(?m)^\.env\s*$", gi):
    bad.append(".gitignore: '.env' is not ignored!")
if bad:
    print("SECRET SCAN FAILED:\n  " + "\n  ".join(sorted(set(bad))))
    sys.exit(1)
print("Secret scan passed: no API keys or private keys in project files; .env is git-ignored.")
