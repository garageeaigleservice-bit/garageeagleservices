import pytest
from server import db as D

ITEMS = [{"kind": "piece", "description": "Filtre à huile", "qty": 2, "unit_price": 10}, {"kind": "main_oeuvre", "description": "Vidange", "qty": 1, "unit_price": 20}]

@pytest.fixture(scope="module")
def cid(admin):
    return admin.post("/api/clients", {"name": "Client Test", "kind": "particulier", "phone": "+243810000000"}).json["id"]

def inv(a, cid, **kw):
    r = a.post("/api/invoices", {"client_id": cid, "items": ITEMS, **kw}); assert r.status_code == 201, r.json; return r.json

# ---------------- Authentification ----------------
def test_login_wrong_password_and_lockout(client, make_user):
    make_user("lockme", "secretaire")
    from tests.conftest import Api
    a = Api(client)
    for _ in range(5):
        assert a.login("lockme", "mauvais").status_code in (401, 423)
    assert a.login("lockme", "User@Test2026x").status_code == 423  # verrouillé même avec le bon mot de passe

def test_requires_auth(client):
    assert client.get("/api/clients").status_code == 401

def test_refresh_requires_csrf_header_and_rotates(client):
    from tests.conftest import Api, PW
    c = client.application.test_client()
    r = c.post("/api/auth/login", json={"identifier": "admin", "password": PW}); assert r.status_code == 200
    assert c.post("/api/auth/refresh").status_code in (400, 401, 403)           # sans X-Requested-With
    r1 = c.post("/api/auth/refresh", headers={"X-Requested-With": "EagleApp"}); assert r1.status_code == 200
    assert "access_token" in r1.json

# ---------------- RBAC ----------------
def test_rbac_server_side(make_user):
    meca = make_user("meca1", "mecanicien")
    assert meca.get("/api/users").status_code == 403
    assert meca.get("/api/audit").status_code == 403
    assert meca.post("/api/invoices", {"items": ITEMS}).status_code == 403
    assert meca.get("/api/cash").status_code == 403

def test_secretary_cannot_close_cash_or_cancel(make_user, admin, cid):
    sec = make_user("sec1", "secretaire")
    assert sec.post("/api/cash/close", {"date": "2020-01-01", "counted_balance": 0}).status_code == 403
    i = inv(admin, cid)
    assert sec.post(f"/api/invoices/{i['id']}/cancel", {"reason": "test"}).status_code == 403

# ---------------- Règles financières ----------------
def test_totals_and_numbering(admin, cid):
    a, b = inv(admin, cid), inv(admin, cid)
    assert a["subtotal"] == 40 and a["number"] != b["number"]

def test_overpayment_rejected_and_paid_flow(admin, cid):
    i = inv(admin, cid)
    assert admin.post(f"/api/invoices/{i['id']}/payments", {"amount": i["total"] + 100, "method": "Espèces"}).status_code == 422
    r = admin.post(f"/api/invoices/{i['id']}/payments", {"amount": i["total"], "method": "Espèces"}); assert r.status_code == 201
    assert r.json["balance"] == 0

def test_paid_invoice_cannot_be_deleted(admin, cid):
    i = inv(admin, cid)
    admin.post(f"/api/invoices/{i['id']}/payments", {"amount": 10, "method": "Mobile money"})
    assert admin.delete(f"/api/invoices/{i['id']}", {"reason": "essai"}).status_code == 409

def test_db_triggers_block_physical_delete_and_audit_edit(app, admin, cid):
    i = inv(admin, cid)
    admin.post(f"/api/invoices/{i['id']}/payments", {"amount": 5, "method": "Espèces"})
    import sqlite3
    with app.app_context():
        for sql in ("DELETE FROM invoices WHERE id=%d" % i["id"], "DELETE FROM payments WHERE invoice_id=%d" % i["id"],
                    "DELETE FROM audit_logs", "UPDATE audit_logs SET action='x'",
                    "UPDATE invoices SET total=1 WHERE id=%d" % i["id"], "UPDATE payments SET amount=999 WHERE invoice_id=%d" % i["id"]):
            with pytest.raises(sqlite3.DatabaseError):
                D.ex(sql); D.commit()
            D.get_db().rollback() if hasattr(D, "get_db") else None

def test_discount_above_threshold_needs_approval(admin, make_user, cid):
    sec = make_user("sec2", "secretaire")
    i = inv(sec, cid, discount_type="percent", discount_value=30)
    assert i["discount_status"] == "pending"
    assert admin.post(f"/api/invoices/{i['id']}/payments", {"amount": 1, "method": "Espèces"}).status_code == 409
    assert sec.post(f"/api/invoices/{i['id']}/approve-discount").status_code == 403
    assert admin.post(f"/api/invoices/{i['id']}/approve-discount").status_code == 200
    assert admin.post(f"/api/invoices/{i['id']}/payments", {"amount": 1, "method": "Espèces"}).status_code == 201

def test_credit_note(admin, cid):
    i = inv(admin, cid)
    admin.post(f"/api/invoices/{i['id']}/payments", {"amount": i["total"], "method": "Espèces"})
    r = admin.post(f"/api/invoices/{i['id']}/credit-note", {"reason": "Erreur de facturation"})
    assert r.status_code in (200, 201), r.json

def test_cash_closing_blocks_cash_payments(admin, cid):
    from datetime import date
    day = date.today().isoformat()
    cash = admin.get("/api/cash").json
    exp = cash.get("expected_balance", cash.get("balance", 0)) if isinstance(cash, dict) else 0
    r = admin.post("/api/cash/close", {"date": day, "counted_balance": 0, "notes": "test écart"})
    assert r.status_code in (200, 201, 409), r.json
    i = inv(admin, cid)
    p = admin.post(f"/api/invoices/{i['id']}/payments", {"amount": 1, "method": "Espèces", "paid_at": day})
    assert p.status_code == 409 and p.json.get("code") in ("cash_closed", None)
    assert admin.post(f"/api/invoices/{i['id']}/payments", {"amount": 1, "method": "Mobile money", "paid_at": day}).status_code == 201

def test_xss_payload_stored_as_text(admin):
    r = admin.post("/api/clients", {"name": "<script>alert(1)</script>", "kind": "particulier", "phone": "+243810000001"})
    assert r.status_code == 201
    assert "text/html" not in admin.get("/api/clients").content_type

def test_sqli_in_search_is_harmless(admin):
    r = admin.get("/api/clients?q=' OR 1=1; DROP TABLE clients;--")
    assert r.status_code == 200
    assert admin.get("/api/clients").status_code == 200

def test_security_headers(client):
    r = client.get("/")
    assert "Content-Security-Policy" in r.headers and r.headers.get("X-Content-Type-Options") == "nosniff"
