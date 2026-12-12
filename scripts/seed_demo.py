"""Creates a demo user with ~3 months of realistic data.  Usage:  python -m scripts.seed_demo
Login: demo@smartspend.ai / Demo@12345"""
import random
from datetime import date, timedelta

from app import models as m
from app.database import SessionLocal
from app.routers.auth import DEFAULT_CATEGORIES
from app.security import hash_password

EMAIL = "demo@smartspend.ai"


def main():
    rnd = random.Random(42)
    with SessionLocal() as db:
        if db.query(m.User).filter_by(email=EMAIL).first():
            print("Demo user already exists:", EMAIL)
            return
        u = m.User(email=EMAIL, full_name="Demo User", password_hash=hash_password("Demo@12345"), currency="INR")
        db.add(u); db.flush()
        cats = {}
        for n, c in DEFAULT_CATEGORIES:
            cat = m.Category(user_id=u.id, name=n, color=c); db.add(cat); db.flush(); cats[n] = cat.id
        spend = {"Food & Dining": (150, 700, 30), "Transport": (60, 400, 18), "Shopping": (400, 3000, 6),
                 "Bills & Utilities": (300, 2000, 4), "Entertainment": (200, 900, 6), "Health": (200, 1500, 2),
                 "Education": (500, 2500, 1)}
        notes = {"Food & Dining": ["Swiggy dinner", "Groceries", "Cafe coffee", "Lunch"], "Transport": ["Uber ride", "Metro card", "Fuel"],
                 "Shopping": ["Amazon order", "Clothes"], "Bills & Utilities": ["Electricity bill", "Mobile recharge", "Internet"],
                 "Entertainment": ["Movie tickets", "Netflix", "Games"], "Health": ["Pharmacy"], "Education": ["Online course"]}
        today = date.today()
        for back in range(3):
            y, mo = today.year, today.month - back
            while mo <= 0:
                y, mo = y - 1, mo + 12
            db.add(m.Income(user_id=u.id, source="Salary", amount=60000, date=date(y, mo, 1)))
            db.add(m.Income(user_id=u.id, source="Freelance", amount=rnd.choice([5000, 8000, 12000]), date=date(y, mo, min(15, today.day) if back == 0 else 15)))
            db.add(m.Expense(user_id=u.id, category_id=cats["Rent"], amount=18000, date=date(y, mo, 2), description="House rent", payment_method="Bank transfer"))
            last = min(28, today.day if back == 0 else 28)
            for cat, (lo, hi, n) in spend.items():
                for _ in range(n if back else max(1, n * last // 30)):
                    db.add(m.Expense(user_id=u.id, category_id=cats[cat], amount=rnd.randint(lo, hi),
                                     date=date(y, mo, rnd.randint(3, max(3, last))), description=rnd.choice(notes[cat]),
                                     payment_method=rnd.choice(["UPI", "Card", "Cash"])))
        db.add(m.Budget(user_id=u.id, year=today.year, month=today.month, amount=45000, alert_threshold=80))
        db.add(m.Budget(user_id=u.id, year=today.year, month=today.month, category_id=cats["Food & Dining"], amount=9000, alert_threshold=80))
        db.add(m.Budget(user_id=u.id, year=today.year, month=today.month, category_id=cats["Entertainment"], amount=2500, alert_threshold=75))
        db.commit()
        print("Seeded demo user:", EMAIL, "/ Demo@12345")


if __name__ == "__main__":
    main()
