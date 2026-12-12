"""Gemini connectivity doctor:  python -m scripts.check_gemini
Reads GEMINI_API_KEY / GEMINI_MODEL from .env, prints each step and the EXACT reason for any failure.
The key itself is never printed."""
import sys

from app.services import llm

r = llm.diagnose()
print("\nSmartSpend AI - Gemini check\n" + "-" * 40)
for st in r["steps"]:
    print(f"[{'OK' if st['ok'] else 'FAIL'}] {st['step']}: {st['detail']}")
if r.get("available_models"):
    print("Usable models:", ", ".join(r["available_models"]))
print("-" * 40)
if r["ok"]:
    print(f"SUCCESS - Gemini works with model '{r['model']}'. Set LLM_PROVIDER=gemini and restart the app.")
    sys.exit(0)
print("FAILED -", r.get("hint") or "see steps above")
sys.exit(1)
