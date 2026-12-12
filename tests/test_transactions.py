from datetime import date

TODAY = date.today().isoformat()


def test_create_expense_and_list(client, auth, food_id):
    r = client.post("/api/expenses", headers=auth, json={"category_id": food_id, "amount": "250.50", "date": TODAY,
                                                         "description": "Lunch", "payment_method": "UPI"})
    assert r.status_code == 201
    assert r.json()["amount"] == 250.5 and r.json()["category_name"] == "Food & Dining"
    page = client.get("/api/expenses", headers=auth).json()
    assert page["total"] == 1 and page["total_amount"] == 250.5


def test_expense_validation(client, auth):
    assert client.post("/api/expenses", headers=auth, json={"amount": -5, "date": TODAY, "description": "x"}).status_code == 422
    assert client.post("/api/expenses", headers=auth, json={"amount": 5, "date": "not-a-date", "description": "x"}).status_code == 422
    assert client.post("/api/expenses", headers=auth, json={"amount": 5, "date": TODAY, "description": "x", "category_id": 9999}).status_code == 422


def test_update_expense(client, auth, food_id):
    e = client.post("/api/expenses", headers=auth, json={"category_id": food_id, "amount": 100, "date": TODAY, "description": "Tea"}).json()
    r = client.put(f"/api/expenses/{e['id']}", headers=auth, json={"amount": 120, "description": "Tea and snacks"})
    assert r.status_code == 200 and r.json()["amount"] == 120 and r.json()["description"] == "Tea and snacks"
    assert r.json()["category_id"] == food_id  # untouched field preserved


def test_delete_expense(client, auth):
    e = client.post("/api/expenses", headers=auth, json={"amount": 10, "date": TODAY, "description": "Gum"}).json()
    assert client.delete(f"/api/expenses/{e['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/expenses/{e['id']}", headers=auth).status_code == 404
    assert client.delete(f"/api/expenses/{e['id']}", headers=auth).status_code == 404


def test_expense_search_filter_pagination(client, auth, food_id):
    for i in range(12):
        client.post("/api/expenses", headers=auth, json={"category_id": food_id if i % 2 == 0 else None,
                                                         "amount": 10 + i, "date": TODAY, "description": f"Item {i} coffee" if i < 3 else f"Item {i}"})
    p1 = client.get("/api/expenses?page_size=5", headers=auth).json()
    assert p1["total"] == 12 and len(p1["items"]) == 5 and p1["pages"] == 3
    assert client.get("/api/expenses?search=coffee", headers=auth).json()["total"] == 3
    assert client.get(f"/api/expenses?category_id={food_id}", headers=auth).json()["total"] == 6
    assert client.get("/api/expenses?min_amount=20", headers=auth).json()["total"] == 2
    assert client.get("/api/expenses?sort=amount_desc&page_size=1", headers=auth).json()["items"][0]["amount"] == 21


def test_income_crud(client, auth):
    r = client.post("/api/income", headers=auth, json={"source": "Salary", "amount": 50000, "date": TODAY})
    assert r.status_code == 201
    iid = r.json()["id"]
    assert client.put(f"/api/income/{iid}", headers=auth, json={"amount": 55000}).json()["amount"] == 55000
    assert client.get("/api/income", headers=auth).json()["total_amount"] == 55000
    assert client.delete(f"/api/income/{iid}", headers=auth).status_code == 204
    assert client.get("/api/income", headers=auth).json()["total"] == 0


def test_user_data_isolation(client, auth, auth_bob, food_id):
    e = client.post("/api/expenses", headers=auth, json={"category_id": food_id, "amount": 99, "date": TODAY, "description": "Secret"}).json()
    i = client.post("/api/income", headers=auth, json={"source": "Salary", "amount": 100, "date": TODAY}).json()
    b = client.post("/api/budgets", headers=auth, json={"year": date.today().year, "month": date.today().month, "amount": 500}).json()
    # Bob cannot read, edit or delete Alice's rows -> 404 (does not reveal existence)
    assert client.get(f"/api/expenses/{e['id']}", headers=auth_bob).status_code == 404
    assert client.put(f"/api/expenses/{e['id']}", headers=auth_bob, json={"amount": 1}).status_code == 404
    assert client.delete(f"/api/expenses/{e['id']}", headers=auth_bob).status_code == 404
    assert client.delete(f"/api/income/{i['id']}", headers=auth_bob).status_code == 404
    assert client.put(f"/api/budgets/{b['id']}", headers=auth_bob, json={"amount": 1}).status_code == 404
    assert client.get("/api/expenses", headers=auth_bob).json()["total"] == 0
    assert client.get("/api/analytics/dashboard", headers=auth_bob).json()["summary"]["total_expenses"] == 0
    # Bob cannot attach his expense to Alice's category
    assert client.post("/api/expenses", headers=auth_bob, json={"category_id": food_id, "amount": 1, "date": TODAY, "description": "x"}).status_code == 422
    # Alice's data is intact
    assert client.get(f"/api/expenses/{e['id']}", headers=auth).status_code == 200
