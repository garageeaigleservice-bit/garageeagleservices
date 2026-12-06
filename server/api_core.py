"""API cœur : authentification, utilisateurs, rôles/permissions, paramètres, audit,
recherche globale, notifications, fichiers, sauvegardes."""
import base64
import mimetypes
import re
import secrets
import smtplib
from datetime import datetime, timedelta
from email.message import EmailMessage

from flask import Blueprint, g, jsonify, make_response, request, send_from_directory

from . import backup as B
from . import db as D
from .config import (ACCESS_TTL, LOCK_MINUTES, MAX_FAILED, REFRESH_TTL, SECURE_COOKIES, UPLOADS)
from .security import (DUMMY_HASH, audit, can, check_password_policy, client_ip, create_session,
                       hash_password, hash_refresh, load_user, make_access, need, need_any, new_totp_secret,
                       now_iso, public_user, rate_limit, verify_password, verify_totp)
from .util import (ApiError, F, check_file_sig, clean, file_url, save_upload, today)

bp = Blueprint("core", __name__)
COOKIE = "eagle_rt"


def _set_cookie(resp, sid, refresh):
    resp.set_cookie(COOKIE, f"{sid}.{refresh}", max_age=REFRESH_TTL, httponly=True,
                    samesite="Strict", secure=SECURE_COOKIES, path="/api/auth")
    return resp


def _auth_response(user, sid, refresh):
    resp = make_response(jsonify({"access_token": make_access(user, sid), "expires_in": ACCESS_TTL,
                                  "user": public_user(user)}))
    return _set_cookie(resp, sid, refresh)


def _history(uid, ident, ok, reason=None):
    D.ex("INSERT INTO login_history(user_id,identifier,success,reason,ip,user_agent) VALUES(?,?,?,?,?,?)",
         (uid, ident[:120], 1 if ok else 0, reason, client_ip(), (request.user_agent.string or "")[:250]))


# --------------------------------------------------------------------------- #
#  Santé
# --------------------------------------------------------------------------- #
@bp.get("/api/health")
def health():
    return {"status": "ok", "time": now_iso()}


# --------------------------------------------------------------------------- #
#  Connexion
# --------------------------------------------------------------------------- #
@bp.post("/api/auth/login")
def login():
    rate_limit("login:" + client_ip(), 25, 600)
    d = request.get_json(silent=True) or {}
    ident = (d.get("identifier") or "").strip().lower()
    pw = d.get("password") or ""
    if not ident or not pw:
        raise ApiError("Identifiant et mot de passe requis", 422)
    u = D.one("SELECT * FROM users WHERE lower(username)=? OR lower(email)=?", (ident, ident))
    if not u:
        verify_password(pw, DUMMY_HASH)  # temps constant : n'indique pas si le compte existe
        _history(None, ident, False, "inconnu")
        raise ApiError("Identifiants incorrects", 401, "bad_credentials")
    if u["locked_until"] and u["locked_until"] > now_iso():
        _history(u["id"], ident, False, "verrouillé")
        raise ApiError(f"Compte verrouillé après trop d'échecs. Réessayez dans {LOCK_MINUTES} minutes.", 423, "locked")
    if not verify_password(pw, u["password_hash"]):
        fails = u["failed_attempts"] + 1
        lock = now_iso(datetime.utcnow() + timedelta(minutes=LOCK_MINUTES)) if fails >= MAX_FAILED else None
        D.ex("UPDATE users SET failed_attempts=?, locked_until=? WHERE id=?", (0 if lock else fails, lock, u["id"]))
        _history(u["id"], ident, False, "mot de passe")
        D.commit()
        raise ApiError("Identifiants incorrects", 401, "bad_credentials")
    if not u["is_active"]:
        _history(u["id"], ident, False, "désactivé")
        D.commit()
        raise ApiError("Ce compte est désactivé", 403, "disabled")
    if u["totp_enabled"]:
        code = d.get("code")
        if not code:
            return jsonify({"need_2fa": True}), 200
        if not verify_totp(u["totp_secret"], code):
            fails = u["failed_attempts"] + 1
            lock = now_iso(datetime.utcnow() + timedelta(minutes=LOCK_MINUTES)) if fails >= MAX_FAILED else None
            D.ex("UPDATE users SET failed_attempts=?, locked_until=? WHERE id=?", (0 if lock else fails, lock, u["id"]))
            _history(u["id"], ident, False, "code 2FA")
            D.commit()
            raise ApiError("Code de vérification incorrect", 401, "bad_2fa")
    D.ex("UPDATE users SET failed_attempts=0, locked_until=NULL, last_login=? WHERE id=?", (now_iso(), u["id"]))
    user = load_user(u["id"])
    sid, refresh = create_session(user, REFRESH_TTL)
    _history(u["id"], ident, True)
    audit("login", "users", u["id"], user=user)
    return _auth_response(user, sid, refresh)


@bp.post("/api/auth/refresh")
def refresh():
    if request.headers.get("X-Requested-With") != "EagleApp":  # protection CSRF
        raise ApiError("Requête refusée", 403)
    raw = request.cookies.get(COOKIE, "")
    if "." not in raw:
        raise ApiError("Non connecté", 401, "unauthenticated")
    sid, tok = raw.split(".", 1)
    s = D.one("SELECT * FROM sessions WHERE id=?", (sid,))
    if not s or s["revoked_at"] or s["expires_at"] < now_iso():
        raise ApiError("Session expirée", 401, "unauthenticated")
    if s["refresh_hash"] != hash_refresh(tok):
        # réutilisation d'un ancien jeton : on révoque la session par précaution
        D.ex("UPDATE sessions SET revoked_at=? WHERE id=?", (now_iso(), sid))
        D.commit()
        raise ApiError("Session invalide", 401, "unauthenticated")
    user = load_user(s["user_id"])
    if not user or not user["is_active"]:
        raise ApiError("Compte désactivé", 401, "unauthenticated")
    new_tok = secrets.token_urlsafe(48)
    D.ex("UPDATE sessions SET refresh_hash=?, last_used=?, ip=? WHERE id=?",
         (hash_refresh(new_tok), now_iso(), client_ip(), sid))
    return _auth_response(user, sid, new_tok)


@bp.post("/api/auth/logout")
def logout():
    if g.user:
        D.ex("UPDATE sessions SET revoked_at=? WHERE id=?", (now_iso(), g.user["sid"]))
        audit("logout", "users", g.user["id"])
    else:
        raw = request.cookies.get(COOKIE, "")
        if "." in raw:
            D.ex("UPDATE sessions SET revoked_at=? WHERE id=?", (now_iso(), raw.split(".", 1)[0]))
    resp = make_response(jsonify({"ok": True}))
    resp.delete_cookie(COOKIE, path="/api/auth")
    return resp


@bp.post("/api/auth/logout-all")
def logout_all():
    D.ex("UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now_iso(), g.user["id"]))
    audit("logout_all", "users", g.user["id"])
    resp = make_response(jsonify({"ok": True}))
    resp.delete_cookie(COOKIE, path="/api/auth")
    return resp


@bp.get("/api/auth/me")
def me():
    return public_user(g.user)


@bp.post("/api/auth/change-password")
def change_password():
    d = request.get_json(silent=True) or {}
    if not verify_password(d.get("current") or "", g.user["password_hash"]):
        raise ApiError("Mot de passe actuel incorrect", 422, "bad_credentials")
    check_password_policy(d.get("new"))
    if d["new"] == d["current"]:
        raise ApiError("Le nouveau mot de passe doit être différent", 422)
    D.ex("UPDATE users SET password_hash=?, must_change_password=0, password_changed_at=? WHERE id=?",
         (hash_password(d["new"]), now_iso(), g.user["id"]))
    D.ex("UPDATE sessions SET revoked_at=? WHERE user_id=? AND id!=? AND revoked_at IS NULL",
         (now_iso(), g.user["id"], g.user["sid"]))
    audit("password_changed", "users", g.user["id"])
    return {"ok": True}


@bp.get("/api/auth/sessions")
def my_sessions():
    rows = D.q("""SELECT id, user_agent, ip, created_at, last_used, expires_at FROM sessions
                  WHERE user_id=? AND revoked_at IS NULL AND expires_at>? ORDER BY last_used DESC""",
               (g.user["id"], now_iso()))
    for r in rows:
        r["current"] = r["id"] == g.user["sid"]
    return {"items": rows}


@bp.delete("/api/auth/sessions/<sid>")
def revoke_session(sid):
    D.ex("UPDATE sessions SET revoked_at=? WHERE id=? AND user_id=?", (now_iso(), sid, g.user["id"]))
    audit("session_revoked", "sessions", sid)
    return {"ok": True}


@bp.get("/api/auth/history")
def my_history():
    return {"items": D.q("SELECT success, reason, ip, user_agent, created_at FROM login_history WHERE user_id=? "
                         "ORDER BY id DESC LIMIT 30", (g.user["id"],))}


# --- 2FA ------------------------------------------------------------------- #
def _qr_data_uri(text):
    from reportlab.graphics import renderSVG
    from reportlab.graphics.barcode import qr
    from reportlab.graphics.shapes import Drawing
    w = qr.QrCodeWidget(text)
    b = w.getBounds()
    size = 220
    d = Drawing(size, size, transform=[size / (b[2] - b[0]), 0, 0, size / (b[3] - b[1]), 0, 0])
    d.add(w)
    return "data:image/svg+xml;base64," + base64.b64encode(renderSVG.drawToString(d).encode()).decode()


@bp.post("/api/auth/2fa/setup")
def twofa_setup():
    if g.user["totp_enabled"]:
        raise ApiError("La double authentification est déjà active", 409)
    secret = new_totp_secret()
    D.ex("UPDATE users SET totp_secret=? WHERE id=?", (secret, g.user["id"]))
    uri = f"otpauth://totp/EAGLE%20SERVICES:{g.user['username']}?secret={secret}&issuer=EAGLE%20SERVICES&digits=6&period=30"
    return {"secret": secret, "uri": uri, "qr": _qr_data_uri(uri)}


@bp.post("/api/auth/2fa/enable")
def twofa_enable():
    d = request.get_json(silent=True) or {}
    if not g.user["totp_secret"] or not verify_totp(g.user["totp_secret"], d.get("code")):
        raise ApiError("Code incorrect. Vérifiez l'heure de votre téléphone.", 422, "bad_2fa")
    D.ex("UPDATE users SET totp_enabled=1 WHERE id=?", (g.user["id"],))
    audit("2fa_enabled", "users", g.user["id"])
    return {"ok": True}


@bp.post("/api/auth/2fa/disable")
def twofa_disable():
    d = request.get_json(silent=True) or {}
    if not verify_password(d.get("password") or "", g.user["password_hash"]) or \
            not verify_totp(g.user["totp_secret"] or "", d.get("code")):
        raise ApiError("Mot de passe ou code incorrect", 422)
    D.ex("UPDATE users SET totp_enabled=0, totp_secret=NULL WHERE id=?", (g.user["id"],))
    audit("2fa_disabled", "users", g.user["id"])
    return {"ok": True}


# --- Réinitialisation ------------------------------------------------------ #
def _send_mail(to, subject, body):
    import os
    host = os.environ.get("EAGLE_SMTP_HOST")
    if not host:
        print(f"[MAIL non envoyé — SMTP non configuré] À: {to}\nObjet: {subject}\n{body}\n", flush=True)
        return False
    msg = EmailMessage()
    msg["From"] = os.environ.get("EAGLE_SMTP_FROM", "no-reply@eagle-services.local")
    msg["To"], msg["Subject"] = to, subject
    msg.set_content(body)
    with smtplib.SMTP(host, int(os.environ.get("EAGLE_SMTP_PORT", 587)), timeout=15) as s:
        s.starttls()
        if os.environ.get("EAGLE_SMTP_USER"):
            s.login(os.environ["EAGLE_SMTP_USER"], os.environ.get("EAGLE_SMTP_PASS", ""))
        s.send_message(msg)
    return True


def _make_reset(uid, created_by=None, minutes=30):
    tok = secrets.token_urlsafe(32)
    D.ex("INSERT INTO password_resets(user_id,token_hash,expires_at,created_by) VALUES(?,?,?,?)",
         (uid, hash_refresh(tok), now_iso(datetime.utcnow() + timedelta(minutes=minutes)), created_by))
    return tok


@bp.post("/api/auth/forgot")
def forgot():
    rate_limit("forgot:" + client_ip(), 5, 900)
    ident = ((request.get_json(silent=True) or {}).get("identifier") or "").strip().lower()
    u = D.one("SELECT * FROM users WHERE (lower(username)=? OR lower(email)=?) AND is_active=1", (ident, ident)) if ident else None
    if u:
        tok = _make_reset(u["id"])
        link = f"{D.setting('public_url') or request.host_url.rstrip('/')}/#/reset?token={tok}"
        if u["email"]:
            _send_mail(u["email"], "EAGLE SERVICES — Réinitialisation du mot de passe",
                       f"Bonjour {u['full_name']},\n\nCliquez sur ce lien (valable 30 minutes) :\n{link}\n\n"
                       "Si vous n'êtes pas à l'origine de cette demande, ignorez ce message.")
        else:
            print(f"[RESET] {u['username']} : {link}", flush=True)
        audit("password_reset_requested", "users", u["id"], user=load_user(u["id"]))
    return {"ok": True, "message": "Si le compte existe, un lien de réinitialisation a été envoyé."}


@bp.post("/api/auth/reset")
def reset():
    rate_limit("reset:" + client_ip(), 10, 900)
    d = request.get_json(silent=True) or {}
    r = D.one("SELECT * FROM password_resets WHERE token_hash=?", (hash_refresh(d.get("token") or ""),))
    if not r or r["used_at"] or r["expires_at"] < now_iso():
        raise ApiError("Lien invalide ou expiré", 400, "bad_token")
    check_password_policy(d.get("password"))
    D.ex("UPDATE users SET password_hash=?, must_change_password=0, failed_attempts=0, locked_until=NULL, "
         "password_changed_at=? WHERE id=?", (hash_password(d["password"]), now_iso(), r["user_id"]))
    D.ex("UPDATE password_resets SET used_at=? WHERE id=?", (now_iso(), r["id"]))
    D.ex("UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now_iso(), r["user_id"]))
    audit("password_reset_done", "users", r["user_id"], user=load_user(r["user_id"]))
    return {"ok": True}


# --------------------------------------------------------------------------- #
#  Utilisateurs
# --------------------------------------------------------------------------- #
USER_SPEC = {"username": F(req=True, max=40), "full_name": F(req=True, max=120), "email": F("email", max=120),
             "role_id": F("id", req=True), "employee_id": F("id"), "trainee_id": F("id"),
             "is_active": F("bool", default=1)}


def _user_row(u):
    return {k: u[k] for k in ("id", "username", "full_name", "email", "role_id", "role_name", "role_code",
                              "employee_id", "trainee_id", "is_active", "totp_enabled", "last_login",
                              "locked_until", "created_at")}


def _is_super(role_id):
    return D.val("SELECT code FROM roles WHERE id=?", (role_id,)) == "super_admin"


@bp.get("/api/users")
@need("users.manage")
def users_list():
    rows = D.q("""SELECT u.*, r.name role_name, r.code role_code FROM users u JOIN roles r ON r.id=u.role_id
                  ORDER BY u.full_name""")
    return {"items": [_user_row(r) for r in rows]}


@bp.post("/api/users")
@need("users.manage")
def users_create():
    d = request.get_json(silent=True) or {}
    data = clean(d, USER_SPEC)
    if not re.match(r"^[a-zA-Z0-9_.-]{3,40}$", data["username"]):
        raise ApiError("Identifiant invalide (3 à 40 caractères : lettres, chiffres, . _ -)", 422, "validation",
                       {"username": "Identifiant invalide"})
    if _is_super(data["role_id"]) and g.user["role_code"] != "super_admin":
        raise ApiError("Seul un super administrateur peut créer un super administrateur", 403)
    if D.one("SELECT id FROM users WHERE lower(username)=?", (data["username"].lower(),)):
        raise ApiError("Cet identifiant existe déjà", 422, "validation", {"username": "Déjà utilisé"})
    if data.get("email") and D.one("SELECT id FROM users WHERE lower(email)=?", (data["email"],)):
        raise ApiError("Cet e-mail existe déjà", 422, "validation", {"email": "Déjà utilisé"})
    temp = d.get("password") or (secrets.token_urlsafe(9) + "Aa1!")
    check_password_policy(temp)
    uid = D.ex("""INSERT INTO users(username,email,full_name,password_hash,role_id,employee_id,trainee_id,is_active,
                  must_change_password,password_changed_at) VALUES(?,?,?,?,?,?,?,?,1,?)""",
               (data["username"], data.get("email"), data["full_name"], hash_password(temp), data["role_id"],
                data.get("employee_id"), data.get("trainee_id"), data["is_active"], now_iso()))
    audit("user_created", "users", uid, {"username": data["username"], "role_id": data["role_id"]})
    return {"id": uid, "temp_password": temp}, 201


@bp.put("/api/users/<int:uid>")
@need("users.manage")
def users_update(uid):
    u = D.one("SELECT * FROM users WHERE id=?", (uid,))
    if not u:
        raise ApiError("Utilisateur introuvable", 404)
    data = clean(request.get_json(silent=True) or {}, {k: v for k, v in USER_SPEC.items() if k != "username"}, partial=True)
    if (_is_super(u["role_id"]) or ("role_id" in data and _is_super(data["role_id"]))) and g.user["role_code"] != "super_admin":
        raise ApiError("Seul un super administrateur peut modifier ce compte", 403)
    if uid == g.user["id"] and (data.get("is_active") == 0 or ("role_id" in data and data["role_id"] != u["role_id"])):
        raise ApiError("Vous ne pouvez pas désactiver ou rétrograder votre propre compte", 422)
    if data:
        D.ex(f"UPDATE users SET {', '.join(k + '=?' for k in data)} WHERE id=?", (*data.values(), uid))
        if data.get("is_active") == 0:
            D.ex("UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now_iso(), uid))
    audit("user_updated", "users", uid, data)
    return {"ok": True}


@bp.post("/api/users/<int:uid>/<action>")
@need("users.manage")
def users_action(uid, action):
    u = D.one("SELECT * FROM users WHERE id=?", (uid,))
    if not u:
        raise ApiError("Utilisateur introuvable", 404)
    if _is_super(u["role_id"]) and g.user["role_code"] != "super_admin":
        raise ApiError("Action réservée au super administrateur", 403)
    out = {"ok": True}
    if action == "unlock":
        D.ex("UPDATE users SET failed_attempts=0, locked_until=NULL WHERE id=?", (uid,))
    elif action == "disable-2fa":
        D.ex("UPDATE users SET totp_enabled=0, totp_secret=NULL WHERE id=?", (uid,))
    elif action == "revoke-sessions":
        D.ex("UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now_iso(), uid))
    elif action == "reset-link":
        tok = _make_reset(uid, g.user["id"], 60)
        out["link"] = f"{D.setting('public_url') or request.host_url.rstrip('/')}/#/reset?token={tok}"
    else:
        raise ApiError("Action inconnue", 404)
    audit("user_" + action.replace("-", "_"), "users", uid)
    return out


# --------------------------------------------------------------------------- #
#  Rôles & permissions
# --------------------------------------------------------------------------- #
@bp.get("/api/roles")
@need_any("users.manage", "roles.manage")
def roles_list():
    roles = D.q("SELECT * FROM roles ORDER BY id")
    for r in roles:
        r["perms"] = [x["code"] for x in D.q(
            "SELECT p.code FROM role_permissions rp JOIN permissions p ON p.id=rp.permission_id WHERE rp.role_id=?", (r["id"],))]
        r["users"] = D.val("SELECT count(*) FROM users WHERE role_id=?", (r["id"],), 0)
    return {"roles": roles, "permissions": D.q("SELECT code,label,module FROM permissions ORDER BY id")}


@bp.get("/api/roles/options")
@need_any("users.manage", "roles.manage")
def roles_options():
    return {"items": D.q("SELECT id, code, name FROM roles ORDER BY id")}


@bp.put("/api/roles/<int:rid>/permissions")
@need("roles.manage")
def roles_set_perms(rid):
    role = D.one("SELECT * FROM roles WHERE id=?", (rid,))
    if not role:
        raise ApiError("Rôle introuvable", 404)
    if role["code"] == "super_admin":
        raise ApiError("Le rôle Super Administrateur ne peut pas être restreint", 422)
    perms = (request.get_json(silent=True) or {}).get("perms", [])
    valid = {r["code"] for r in D.q("SELECT code FROM permissions")}
    perms = [p for p in perms if p in valid]
    D.ex("DELETE FROM role_permissions WHERE role_id=?", (rid,))
    for p in perms:
        D.ex("INSERT INTO role_permissions SELECT ?, id FROM permissions WHERE code=?", (rid, p))
    audit("role_permissions_changed", "roles", rid, {"role": role["code"], "count": len(perms)})
    return {"ok": True}


# --------------------------------------------------------------------------- #
#  Paramètres du garage
# --------------------------------------------------------------------------- #
def _settings_payload():
    s = D.all_settings()
    for k in ("logo", "stamp", "signature"):
        s[k + "_url"] = file_url(s.get(k)) if s.get(k) else None
    return s


@bp.get("/api/settings")
def settings_get():
    return _settings_payload()


@bp.put("/api/settings")
@need("settings.manage")
def settings_put():
    d = request.get_json(silent=True) or {}
    import json as _json
    for k, v in d.items():
        if k in ("logo", "stamp", "signature") or k not in D.DEFAULT_SETTINGS:
            continue
        v = v if isinstance(v, str) else _json.dumps(v, ensure_ascii=False)
        if k == "tva_rate" or k == "discount_threshold" or k == "proforma_validity_days":
            try:
                float(v)
            except ValueError:
                raise ApiError(f"Valeur numérique attendue pour {k}", 422)
        if k in ("maintenance_rules", "label_sizes"):
            try:
                _json.loads(v)
            except ValueError:
                raise ApiError(f"{k} : JSON invalide", 422)
        D.set_setting(k, v)
    audit("settings_updated", "settings", None, {"keys": [k for k in d if k in D.DEFAULT_SETTINGS]})
    return _settings_payload()


@bp.post("/api/settings/upload/<which>")
@need("settings.manage")
def settings_upload(which):
    if which not in ("logo", "stamp", "signature"):
        raise ApiError("Type inconnu", 404)
    name = save_upload(request.files.get("file"))
    D.set_setting(which, name)
    audit("settings_" + which, "settings", None)
    return _settings_payload()


# --------------------------------------------------------------------------- #
#  Téléversement générique & fichiers signés
# --------------------------------------------------------------------------- #
@bp.post("/api/upload")
@need_any("clients.write", "vehicles.write", "workorders.write", "workorders.progress", "trainees.write",
          "staff.write", "payments.write", "expenses.write", "diagnostics.write")
def upload():
    name = save_upload(request.files.get("file"), allow_pdf=True)
    return {"file": name, "url": file_url(name)}


@bp.get("/files/<name>")
def files(name):
    if not re.match(r"^[a-f0-9]{32}\.(jpg|png|webp|pdf)$", name) or \
            not check_file_sig(name, request.args.get("exp"), request.args.get("sig")):
        raise ApiError("Fichier introuvable", 404)
    from . import storage
    data = storage.get(name)
    if data is None:
        raise ApiError("Fichier introuvable", 404)
    resp = make_response(data)
    resp.mimetype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    resp.headers["Cache-Control"] = "private, max-age=300"
    resp.headers["Content-Disposition"] = "inline"
    return resp


# --------------------------------------------------------------------------- #
#  Journal d'audit
# --------------------------------------------------------------------------- #
@bp.get("/api/audit")
@need("audit.read")
def audit_list():
    a = request.args
    where, args = ["1=1"], []
    if a.get("user"):
        where.append("username=?"), args.append(a["user"])
    if a.get("action"):
        where.append("action LIKE ?"), args.append("%" + a["action"] + "%")
    if a.get("entity"):
        where.append("entity=?"), args.append(a["entity"])
    if a.get("q"):
        where.append("(details LIKE ? OR entity_id LIKE ? OR username LIKE ?)"), args.extend(["%" + a["q"] + "%"] * 3)
    if a.get("from"):
        where.append("date(created_at)>=?"), args.append(a["from"])
    if a.get("to"):
        where.append("date(created_at)<=?"), args.append(a["to"])
    page, per = max(int(a.get("page", 1)), 1), min(int(a.get("per", 40)), 200)
    total = D.val(f"SELECT count(*) FROM audit_logs WHERE {' AND '.join(where)}", args, 0)
    rows = D.q(f"SELECT * FROM audit_logs WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ? OFFSET ?",
               (*args, per, (page - 1) * per))
    return {"items": rows, "total": total, "page": page, "pages": max(1, -(-total // per))}


@bp.get("/api/audit/logins")
@need("audit.read")
def login_history():
    rows = D.q("""SELECT h.*, u.username FROM login_history h LEFT JOIN users u ON u.id=h.user_id
                  ORDER BY h.id DESC LIMIT 100""")
    return {"items": rows}


# --------------------------------------------------------------------------- #
#  Recherche globale
# --------------------------------------------------------------------------- #
@bp.get("/api/search")
def search():
    term = (request.args.get("q") or "").strip()
    if len(term) < 2:
        return {"items": []}
    like = f"%{term}%"
    out = []

    def add(perm, sql, args, mapper):
        if can(perm):
            out.extend(mapper(r) for r in D.q(sql, args))

    add("clients.read", "SELECT id,name,phone,code FROM clients WHERE deleted_at IS NULL AND (name LIKE ? OR phone LIKE ? OR code LIKE ? OR email LIKE ?) LIMIT 5",
        (like,) * 4, lambda r: dict(type="Client", title=r["name"], sub=r["phone"] or r["code"], link=f"#/clients/{r['id']}"))
    add("vehicles.read", "SELECT v.id,v.brand,v.model,v.plate,c.name cn FROM vehicles v JOIN clients c ON c.id=v.client_id WHERE v.deleted_at IS NULL AND (v.plate LIKE ? OR v.vin LIKE ? OR v.brand LIKE ? OR v.model LIKE ?) LIMIT 5",
        (like,) * 4, lambda r: dict(type="Véhicule", title=f"{r['plate']} · {r['brand']} {r['model'] or ''}", sub=r["cn"], link=f"#/vehicles/{r['id']}"))
    add("invoices.read", "SELECT i.id,i.number,i.total,c.name cn FROM invoices i JOIN clients c ON c.id=i.client_id WHERE i.deleted_at IS NULL AND (i.number LIKE ? OR c.name LIKE ?) LIMIT 5",
        (like, like), lambda r: dict(type="Facture", title=r["number"], sub=r["cn"], link=f"#/invoices?open={r['id']}"))
    add("proformas.read", "SELECT p.id,p.number,c.name cn FROM proformas p JOIN clients c ON c.id=p.client_id WHERE p.deleted_at IS NULL AND (p.number LIKE ? OR c.name LIKE ?) LIMIT 5",
        (like, like), lambda r: dict(type="Pro forma", title=r["number"], sub=r["cn"], link=f"#/proformas?open={r['id']}"))
    if can("workorders.read"):
        add("workorders.read", "SELECT w.id,w.number,v.plate FROM work_orders w JOIN vehicles v ON v.id=w.vehicle_id WHERE w.deleted_at IS NULL AND (w.number LIKE ? OR v.plate LIKE ?) LIMIT 5",
            (like, like), lambda r: dict(type="Intervention", title=r["number"], sub=r["plate"], link=f"#/workorders/{r['id']}"))
    add("maintenance.read", "SELECT m.id,m.number,v.plate FROM maintenance_records m JOIN vehicles v ON v.id=m.vehicle_id WHERE m.deleted_at IS NULL AND (m.number LIKE ? OR v.plate LIKE ?) LIMIT 4",
        (like, like), lambda r: dict(type="Fiche d'entretien", title=r["number"], sub=r["plate"], link=f"#/maintenance?open={r['id']}"))
    add("diagnostics.read", "SELECT d.id,d.number,v.plate FROM diagnostics d JOIN vehicles v ON v.id=d.vehicle_id WHERE d.deleted_at IS NULL AND (d.number LIKE ? OR v.plate LIKE ?) LIMIT 4",
        (like, like), lambda r: dict(type="Diagnostic", title=r["number"], sub=r["plate"], link=f"#/diagnostics?open={r['id']}"))
    add("stock.read", "SELECT id,name,sku FROM stock_items WHERE deleted_at IS NULL AND (name LIKE ? OR sku LIKE ?) LIMIT 4",
        (like, like), lambda r: dict(type="Pièce", title=r["name"], sub=r["sku"], link="#/stock"))
    return {"items": out}


# --------------------------------------------------------------------------- #
#  Notifications
# --------------------------------------------------------------------------- #
def refresh_notifications():
    """Recalcule les alertes (entretiens, stock, impayés, remises, véhicules prêts)."""
    t = today()
    soon = (datetime.now() + timedelta(days=14)).strftime("%Y-%m-%d")
    want = {}
    for v in D.q("""SELECT v.id, v.plate, v.brand, v.model, v.mileage, v.next_service_date nd, v.next_service_km nk, c.name cn
                    FROM vehicles v JOIN clients c ON c.id=v.client_id WHERE v.deleted_at IS NULL
                    AND ((v.next_service_date IS NOT NULL AND v.next_service_date<=?)
                      OR (v.next_service_km IS NOT NULL AND v.mileage IS NOT NULL AND v.next_service_km - v.mileage <= 500))""", (soon,)):
        late = (v["nd"] and v["nd"] < t) or (v["nk"] and v["mileage"] and v["mileage"] >= v["nk"])
        want[f"maint:{v['id']}"] = dict(kind="entretien", level="danger" if late else "warning",
            title=("Entretien en retard — " if late else "Entretien à prévoir — ") + v["plate"],
            body=f"{v['brand']} {v['model'] or ''} · {v['cn']} · échéance {v['nd'] or '—'} / {v['nk'] or '—'} km",
            link=f"#/vehicles/{v['id']}", perm="maintenance.read")
    for s in D.q("SELECT id,name,qty,min_qty,unit FROM stock_items WHERE deleted_at IS NULL AND min_qty>0 AND qty<=min_qty"):
        want[f"stock:{s['id']}"] = dict(kind="stock", level="danger" if s["qty"] <= 0 else "warning",
            title=f"Stock faible — {s['name']}", body=f"Il reste {s['qty']:g} {s['unit']} (seuil {s['min_qty']:g})",
            link="#/stock", perm="stock.read")
    for i in D.q("""SELECT i.id,i.number,i.balance,i.due_date,c.name cn FROM invoices i JOIN clients c ON c.id=i.client_id
                    WHERE i.deleted_at IS NULL AND i.kind='facture' AND i.status IN ('emise','partielle')
                    AND i.due_date IS NOT NULL AND i.due_date<?""", (t,)):
        want[f"inv:{i['id']}"] = dict(kind="impayé", level="warning", title=f"Facture en retard — {i['number']}",
            body=f"{i['cn']} · solde {i['balance']:,.2f} · échue le {i['due_date']}",
            link=f"#/invoices?open={i['id']}", perm="invoices.read")
    for i in D.q("SELECT id,number,discount_amount FROM invoices WHERE deleted_at IS NULL AND discount_status='pending' AND status!='annulee'"):
        want[f"disc:{i['id']}"] = dict(kind="validation", level="info", title=f"Remise à autoriser — {i['number']}",
            body=f"Remise de {i['discount_amount']:,.2f} en attente de validation", link=f"#/invoices?open={i['id']}",
            perm="discounts.approve")
    for w in D.q("""SELECT w.id,w.number,v.plate,c.name cn FROM work_orders w JOIN vehicles v ON v.id=w.vehicle_id
                    JOIN clients c ON c.id=w.client_id WHERE w.deleted_at IS NULL AND w.status='termine'"""):
        want[f"ready:{w['id']}"] = dict(kind="livraison", level="success", title=f"Véhicule prêt — {w['plate']}",
            body=f"{w['cn']} · {w['number']} à livrer", link=f"#/workorders/{w['id']}", perm="workorders.read")
    keep = (" AND key NOT IN (%s)" % ",".join("?" * len(want))) if want else ""
    D.ex("UPDATE notifications SET active=0 WHERE active=1 AND (key LIKE 'maint:%' OR key LIKE 'stock:%' OR "
         "key LIKE 'inv:%' OR key LIKE 'disc:%' OR key LIKE 'ready:%')" + keep, tuple(want))
    for k, n in want.items():
        D.ex("""INSERT INTO notifications(key,kind,level,title,body,link,perm,active) VALUES(?,?,?,?,?,?,?,1)
                ON CONFLICT(key) DO UPDATE SET level=excluded.level, title=excluded.title, body=excluded.body, active=1""",
             (k, n["kind"], n["level"], n["title"], n["body"], n["link"], n["perm"]))
    D.commit()


@bp.get("/api/notifications")
@need("notifications.read")
def notifications():
    refresh_notifications()
    rows = D.q("""SELECT n.*, (SELECT 1 FROM notification_reads r WHERE r.notification_id=n.id AND r.user_id=?) read
                  FROM notifications n WHERE n.active=1 ORDER BY n.id DESC LIMIT 200""", (g.user["id"],))
    rows = [r for r in rows if not r["perm"] or r["perm"] in g.user["perms"]]
    for r in rows:
        r["read"] = bool(r["read"])
    return {"items": rows, "unread": sum(1 for r in rows if not r["read"])}


@bp.post("/api/notifications/read")
@need("notifications.read")
def notifications_read():
    ids = (request.get_json(silent=True) or {}).get("ids")
    if ids is None:
        ids = [r["id"] for r in D.q("SELECT id FROM notifications WHERE active=1")]
    for i in ids:
        D.ex("INSERT OR IGNORE INTO notification_reads(notification_id,user_id) VALUES(?,?)", (int(i), g.user["id"]))
    return {"ok": True}


# --------------------------------------------------------------------------- #
#  Sauvegardes
# --------------------------------------------------------------------------- #
@bp.get("/api/backups")
@need("backup.manage")
def backups_list():
    return {"items": B.listing()}


@bp.post("/api/backups")
@need("backup.manage")
def backups_create():
    D.commit()
    p = B.create()
    audit("backup_created", "backups", p.name)
    return {"name": p.name}


@bp.post("/api/backups/<name>/verify")
@need("backup.manage")
def backups_verify(name):
    if not re.match(r"^eagle-[0-9-]+\.bak$", name):
        raise ApiError("Nom invalide", 400)
    try:
        res = B.verify(B.materialize(name))
    except Exception as e:  # noqa
        raise ApiError(f"Sauvegarde illisible : {e}", 422)
    audit("backup_verified", "backups", name, res)
    return res


@bp.get("/api/backups/<name>/download")
@need("backup.manage")
def backups_download(name):
    if not re.match(r"^eagle-[0-9-]+\.bak$", name):
        raise ApiError("Nom invalide", 400)
    audit("backup_downloaded", "backups", name)
    B.materialize(name)
    return send_from_directory(B.BACKUPS, name, as_attachment=True)
