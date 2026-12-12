"""Retrieval-Augmented Generation (RAG) layer.

Two corpora are searched with BM25 (pure Python, no external vector DB, deterministic, works offline):
  1. KNOWLEDGE BASE  - markdown files in app/data/knowledge, chunked by heading.
  2. USER DOCUMENTS  - the *authenticated user's own* last-90-day transactions rendered as short text lines.
The user corpus is built from a query filtered by user_id, so one user's data can never be retrieved for another.
retrieve() returns the hits AND a human-readable trace that explains each step (shown in the UI)."""
import math
import re
from collections import Counter
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from sqlalchemy.orm import Session

from .. import models as m

KB_DIR = Path(__file__).resolve().parent.parent / "data" / "knowledge"
STOP = set("a an the is are was were to of in on for and or my me i it this that what how why do does did can with at by from be as about much more less".split())


def tokenize(text: str) -> list[str]:
    toks = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in STOP:
            continue
        for suf in ("ing", "es", "s"):  # crude stemming: dining->din, foods->food
            if w.endswith(suf) and len(w) - len(suf) >= 3:
                w = w[: -len(suf)]
                break
        toks.append(w)
    return toks


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tokens = [tokenize(d) for d in docs]
        self.n = len(docs)
        self.avg = (sum(len(t) for t in self.tokens) / self.n) if self.n else 0
        df: Counter = Counter()
        for t in self.tokens:
            df.update(set(t))
        self.idf = {w: math.log(1 + (self.n - c + 0.5) / (c + 0.5)) for w, c in df.items()}

    def scores(self, query: str) -> list[float]:
        q = tokenize(query)
        out = []
        for toks in self.tokens:
            tf = Counter(toks)
            dl = len(toks) or 1
            s = 0.0
            for w in q:
                if w in tf:
                    f = tf[w]
                    s += self.idf.get(w, 0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / (self.avg or 1)))
            out.append(s)
        return out


@lru_cache
def load_kb() -> list[dict]:
    chunks = []
    for path in sorted(KB_DIR.glob("*.md")):
        title, buf = None, []
        for line in path.read_text(encoding="utf-8").splitlines() + ["# __end__"]:
            if line.startswith("# "):
                if title and buf:
                    chunks.append({"source": path.name, "title": title, "text": " ".join(buf).strip()})
                title, buf = line[2:].strip(), []
            elif line.strip():
                buf.append(line.strip())
    return chunks


def user_documents(db: Session, user_id: int, days: int = 90) -> list[dict]:
    since = date.today() - timedelta(days=days)
    docs = []
    for e in (db.query(m.Expense).filter(m.Expense.user_id == user_id, m.Expense.date >= since)
              .order_by(m.Expense.date.desc()).limit(500)):
        cat = e.category.name if e.category else "Uncategorized"
        docs.append({"kind": "expense", "id": e.id, "date": e.date.isoformat(), "amount": float(e.amount),
                     "text": f"{e.date.isoformat()} expense {cat} {e.description} {float(e.amount):.2f}"})
    for i in (db.query(m.Income).filter(m.Income.user_id == user_id, m.Income.date >= since)
              .order_by(m.Income.date.desc()).limit(200)):
        docs.append({"kind": "income", "id": i.id, "date": i.date.isoformat(), "amount": float(i.amount),
                     "text": f"{i.date.isoformat()} income {i.source} {float(i.amount):.2f}"})
    return docs


def _top(bm: BM25, items: list[dict], query: str, k: int) -> list[dict]:
    if not items:
        return []
    scored = sorted(zip(bm.scores(query), items), key=lambda x: -x[0])
    return [{**it, "score": round(s, 3)} for s, it in scored[:k] if s > 0]


def retrieve(db: Session, user_id: int, query: str, k_kb: int = 2, k_user: int = 5) -> dict:
    kb = load_kb()
    kb_hits = _top(BM25([c["title"] + " " + c["text"] for c in kb]), kb, query, k_kb)
    udocs = user_documents(db, user_id)
    user_hits = _top(BM25([d["text"] for d in udocs]), udocs, query, k_user)
    fallback = False
    if not user_hits:  # generic question ("give me suggestions"): fall back to the largest recent expenses
        exp_docs = sorted((d for d in udocs if d["kind"] == "expense"), key=lambda d: -d["amount"])
        user_hits = [{**d, "score": 0.0} for d in exp_docs[:k_user]]
        fallback = bool(user_hits)
    trace = [
        f"1. Query tokenised -> {tokenize(query)}",
        f"2. Knowledge base: {len(kb)} chunks ranked with BM25 -> {len(kb_hits)} selected "
        f"({', '.join(h['title'] for h in kb_hits) or 'none'})",
        f"3. Your transactions: {len(udocs)} records of the last 90 days (only user_id={user_id}'s rows) "
        f"ranked with BM25 -> {len(user_hits)} selected" + (" (no keyword match, used largest expenses)" if fallback else ""),
        "4. Selected snippets + live totals from the finance tools are inserted into the LLM prompt as context",
    ]
    return {"kb": kb_hits, "user": user_hits, "trace": trace}
