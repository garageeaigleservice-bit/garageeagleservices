"""Authentification (Argon2id + JWT + 2FA TOTP), RBAC, audit, limitation de débit."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta
from functools import wraps

import jwt
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from flask import g, request

from . import db as D
from .config import ACCESS_TTL, SECRET
from .util import ApiError

# --------------------------------------------------------------------------- #
#  Mots de passe : Argon2id
# --------------------------------------------------------------------------- #
_M, _T, _P = 65536, 3, 4


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    h = Argon2id(salt=salt, length=32, iterations=_T, lanes=_P, memory_cost=_M).derive(pw.encode())
    b = lambda x: base64.b64encode(x).decode()
    return f"argon2id$m={_M},t={_T},p={_P}${b(salt)}${b(h)}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, params, salt, h = stored.split("$")
        kv = dict(x.split("=") for x in params.split(","))
        salt, h = base64.b64decode(salt), base64.b64decode(h)
        got = Argon2id(salt=salt, length=len(h), iterations=int(kv["t"]), lanes=int(kv["p"]),
                       memory_cost=int(kv["m"])).derive(pw.encode())
        return hmac.compare_digest(got, h)
    except Exception:
        return False


DUMMY_HASH = hash_password("dummy-password-for-timing")


def check_password_policy(pw: str):
    if len(pw or "") < 10:
        raise ApiError("Le mot de passe doit contenir au moins 10 caractères", 422, "weak_password")
    classes = sum([any(c.islower() for c in pw), any(c.isupper() for c in pw),
                   any(c.isdigit() for c in pw), any(not c.isalnum() for c in pw)])
    if classes < 3:
        raise ApiError("Utilisez au moins 3 types de caractères (minuscules, majuscules, chiffres, symboles)",
                       422, "weak_password")


# --------------------------------------------------------------------------- #
#  TOTP (RFC 6238)
# --------------------------------------------------------------------------- #
def new_totp_secret():
    return base64.b32encode(os.urandom(20)).decode().rstrip("=")


def _hotp(secret, counter):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    h = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    o = h[-1] & 15
    return f"{(struct.unpack('>I', h[o:o + 4])[0] & 0x7fffffff) % 10**6:06d}"


def verify_totp(secret, code, window=1):
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit() or len(code) != 6:
        return False
    c = int(time.time() // 30)
    return any(hmac.compare_digest(_hotp(secret, c + i), code) for i in range(-window, window + 1))


# --------------------------------------------------------------------------- #
#  Jetons : access (JWT court) + refresh (opaque, haché en base, rotatif)
# --------------------------------------------------------------------------- #
def now_iso(dt=None):
    return (dt or datetime.utcnow()).strftime("%Y-%m-%d %H:%M:%S")


def make_access(user, sid):
    return jwt.encode({"sub": str(user["id"]), "sid": sid, "role": user["role_code"],
                       "iat": int(time.time()), "exp": int(time.time()) + ACCESS_TTL},
                      SECRET, algorithm="HS256")


def hash_refresh(tok):
    return hashlib.sha256(tok.encode() + SECRET).hexdigest()


def client_ip():
    return request.remote_addr or "?"


def create_session(user, refresh_ttl):
    sid = secrets.token_urlsafe(16)
    refresh = secrets.token_urlsafe(48)
    D.ex("INSERT INTO sessions(id,user_id,refresh_hash,user_agent,ip,created_at,last_used,expires_at) VALUES(?,?,?,?,?,?,?,?)",
         (sid, user["id"], hash_refresh(refresh), (request.user_agent.string or "")[:250], client_ip(),
          now_iso(), now_iso(), now_iso(datetime.utcnow() + timedelta(seconds=refresh_ttl))))
    return sid, refresh


def load_user(uid):
    u = D.one("""SELECT u.*, r.code role_code, r.name role_name FROM users u
                 JOIN roles r ON r.id=u.role_id WHERE u.id=?""", (uid,))
    if not u:
        return None
    u["perms"] = {r["code"] for r in D.q(
        "SELECT p.code FROM role_permissions rp JOIN permissions p ON p.id=rp.permission_id WHERE rp.role_id=?",
        (u["role_id"],))}
    return u


def public_user(u):
    return {"id": u["id"], "username": u["username"], "full_name": u["full_name"], "email": u["email"],
            "role": u["role_code"], "role_name": u["role_name"], "perms": sorted(u["perms"]),
            "employee_id": u["employee_id"], "trainee_id": u["trainee_id"],
            "totp_enabled": bool(u["totp_enabled"]), "must_change_password": bool(u["must_change_password"])}


PUBLIC_PATHS = {"/api/auth/login", "/api/auth/refresh", "/api/auth/forgot", "/api/auth/reset", "/api/health", "/api/cron/daily"}


def authenticate():
    """before_request : charge g.user depuis le JWT et vérifie que la session n'est pas révoquée."""
    g.user = None
    if not request.path.startswith("/api/") or request.path in PUBLIC_PATHS:
        return
    h = request.headers.get("Authorization", "")
    if not h.startswith("Bearer "):
        raise ApiError("Authentification requise", 401, "unauthenticated")
    try:
        claims = jwt.decode(h[7:], SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise ApiError("Session expirée", 401, "token_expired")
    except jwt.PyJWTError:
        raise ApiError("Jeton invalide", 401, "unauthenticated")
    s = D.one("SELECT * FROM sessions WHERE id=?", (claims["sid"],))
    if not s or s["revoked_at"] or s["expires_at"] < now_iso():
        raise ApiError("Session révoquée", 401, "token_expired")
    u = load_user(int(claims["sub"]))
    if not u or not u["is_active"]:
        raise ApiError("Compte désactivé", 401, "unauthenticated")
    u["sid"] = claims["sid"]
    g.user = u
    if u["must_change_password"] and not request.path.startswith("/api/auth/"):
        raise ApiError("Vous devez d'abord changer votre mot de passe", 403, "must_change_password")


# --------------------------------------------------------------------------- #
#  RBAC : contrôle serveur systématique
# --------------------------------------------------------------------------- #
def can(perm):
    return bool(g.user) and perm in g.user["perms"]


def need(*perms):
    """Toutes les permissions sont requises."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if not g.user:
                raise ApiError("Authentification requise", 401, "unauthenticated")
            missing = [p for p in perms if p not in g.user["perms"]]
            if missing:
                audit("access_denied", details={"path": request.path, "missing": missing})
                raise ApiError("Vous n'avez pas l'autorisation d'effectuer cette action", 403, "forbidden")
            return fn(*a, **kw)
        return wrapper
    return deco


def need_any(*perms):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if not g.user:
                raise ApiError("Authentification requise", 401, "unauthenticated")
            if not any(p in g.user["perms"] for p in perms):
                audit("access_denied", details={"path": request.path, "missing_any": list(perms)})
                raise ApiError("Vous n'avez pas l'autorisation d'effectuer cette action", 403, "forbidden")
            return fn(*a, **kw)
        return wrapper
    return deco


# --------------------------------------------------------------------------- #
#  Journal d'audit
# --------------------------------------------------------------------------- #
def audit(action, entity=None, entity_id=None, details=None, user=None):
    u = user or getattr(g, "user", None)
    try:
        D.ex("INSERT INTO audit_logs(user_id,username,action,entity,entity_id,details,ip) VALUES(?,?,?,?,?,?,?)",
             (u["id"] if u else None, u["username"] if u else None, action, entity,
              str(entity_id) if entity_id is not None else None,
              json.dumps(details, ensure_ascii=False, default=str) if details else None,
              client_ip() if request else None))
    except Exception:
        pass


# --------------------------------------------------------------------------- #
#  Limitation de débit (en mémoire, par IP)
# --------------------------------------------------------------------------- #
_hits = defaultdict(deque)


def rate_limit(key, limit, window):
    now = time.time()
    dq = _hits[key]
    while dq and dq[0] < now - window:
        dq.popleft()
    if len(dq) >= limit:
        raise ApiError("Trop de tentatives. Réessayez dans quelques minutes.", 429, "rate_limited")
    dq.append(now)
