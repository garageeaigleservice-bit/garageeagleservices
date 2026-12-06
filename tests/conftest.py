import os, sys, pathlib, tempfile
_tmp = tempfile.mkdtemp(prefix="eagle-test-")
os.environ["EAGLE_DATA"] = _tmp
os.environ["EAGLE_NO_WORKER"] = "1"
os.environ["EAGLE_ONLINE_DECODE"] = "0"
os.environ["EAGLE_ADMIN_PASSWORD"] = "Admin@Test2026x"
os.environ["EAGLE_SECRET"] = "test-secret-" + "x" * 32
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pytest

PW = "Admin@Test2026x"

@pytest.fixture(scope="session")
def app():
    from server.app import create_app
    return create_app(background=False)

@pytest.fixture(scope="session")
def client(app):
    return app.test_client()

class Api:
    def __init__(self, c): self.c, self.h = c, {}
    def login(self, ident, pw):
        r = self.c.post("/api/auth/login", json={"identifier": ident, "password": pw})
        if r.status_code == 200 and "access_token" in (r.json or {}):
            self.h = {"Authorization": "Bearer " + r.json["access_token"]}
        return r
    def __getattr__(self, m):
        if m in ("get", "post", "put", "delete"):
            return lambda p, body=None, **kw: getattr(self.c, m)(p, json=body, headers=self.h, **kw)
        raise AttributeError(m)

@pytest.fixture(scope="session")
def admin(client):
    a = Api(client); r = a.login("admin", PW); assert r.status_code == 200, r.json; return a

@pytest.fixture(scope="session")
def make_user(admin, client):
    roles = {r["code"]: r["id"] for r in admin.get("/api/roles/options").json["items"]}
    def mk(username, role):
        r = admin.post("/api/users", {"username": username, "full_name": username.title(), "role_id": roles[role], "password": "User@Test2026x", "email": f"{username}@t.cd"})
        assert r.status_code in (200, 201), r.json
        from server import db as D
        with client.application.app_context():
            D.ex("UPDATE users SET must_change_password=0 WHERE username=?", (username,)); D.commit()
        a = Api(client); assert a.login(username, "User@Test2026x").status_code == 200; return a
    return mk
