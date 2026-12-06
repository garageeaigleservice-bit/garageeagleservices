"""EAGLE SERVICES — fabrique de l'application Flask."""
import os
import re
import secrets
import sqlite3
import threading
import time
import traceback

from flask import Flask, Response, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from . import backup as B
from . import db as D
from .config import BACKUPS, STATIC
from .security import authenticate, hash_password, now_iso
from .util import ApiError

CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
       "frame-src 'self' blob:; object-src 'self' blob:; connect-src 'self'; font-src 'self' data:; base-uri 'self'; "
       "form-action 'self'; frame-ancestors 'self'")


def ensure_admin():
    conn = D.connect()
    if conn.execute("SELECT count(*) FROM users").fetchone()[0] == 0:
        env_pw = os.environ.get("EAGLE_ADMIN_PASSWORD")
        pw = env_pw or (secrets.token_urlsafe(12) + "Aa1!")
        rid = conn.execute("SELECT id FROM roles WHERE code='super_admin'").fetchone()[0]
        conn.execute("""INSERT INTO users(username,email,full_name,password_hash,role_id,must_change_password,password_changed_at)
                        VALUES('admin',NULL,'Administrateur',?,?,?,?)""", (hash_password(pw), rid, 0 if env_pw else 1, now_iso()))
        conn.commit()
        if not env_pw:
            bar = "=" * 64
            print(f"\n{bar}\n  EAGLE SERVICES — premier démarrage\n  Compte administrateur créé :\n"
                  f"     identifiant   : admin\n     mot de passe  : {pw}\n"
                  f"  (à changer à la première connexion)\n{bar}\n", flush=True)
    conn.close()


def _worker(app):
    """Tâches de fond : alertes + sauvegarde automatique quotidienne chiffrée."""
    from .api_core import refresh_notifications
    last_backup_check = 0
    while True:
        try:
            refresh_notifications()
            if time.time() - last_backup_check > 3600:
                last_backup_check = time.time()
                files = sorted(BACKUPS.glob("eagle-*.bak"))
                if not files or time.time() - files[-1].stat().st_mtime > 24 * 3600:
                    B.create()
        except Exception:
            traceback.print_exc()
        time.sleep(900)


def create_app(background=True):
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
    app.json.ensure_ascii = False
    app.json.sort_keys = False
    if os.environ.get("EAGLE_TRUST_PROXY") == "1":
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    D.init_db()
    ensure_admin()

    from . import api_core, api_crud, api_docs, api_tech, api_work  # noqa: F401  (l'ordre enregistre toutes les routes)
    app.teardown_appcontext(D.close_db)
    app.before_request(authenticate)
    for m in (api_core, api_crud, api_work, api_docs, api_tech):
        app.register_blueprint(m.bp)

    # ---- erreurs JSON ----------------------------------------------------- #
    @app.errorhandler(ApiError)
    def _api_error(e):
        body = {"error": e.message, "code": e.code}
        if e.fields:
            body["fields"] = e.fields
        return jsonify(body), e.status

    @app.errorhandler(sqlite3.IntegrityError)
    def _integrity(e):
        msg = str(e)
        if msg.startswith(("Suppression physique", "Le journal", "Un paiement", "Facture payée")):
            return jsonify({"error": msg, "code": "integrity"}), 409
        if "UNIQUE" in msg:
            return jsonify({"error": "Cette valeur existe déjà.", "code": "duplicate"}), 409
        return jsonify({"error": "Opération refusée : des données liées l'empêchent.", "code": "integrity"}), 409

    @app.errorhandler(sqlite3.DatabaseError)
    def _dberr(e):
        msg = str(e)
        if msg.startswith(("Suppression physique", "Le journal", "Un paiement", "Facture payée")):
            return jsonify({"error": msg, "code": "integrity"}), 409
        app.logger.error("DB error: %s", msg)
        return jsonify({"error": "Erreur de base de données", "code": "db"}), 500

    @app.errorhandler(HTTPException)
    def _http(e):
        if request.path.startswith("/api/"):
            return jsonify({"error": {404: "Ressource introuvable", 405: "Méthode non autorisée", 413: "Fichier trop volumineux"}.get(e.code, e.description), "code": "http"}), e.code
        return e

    @app.errorhandler(Exception)
    def _any(e):
        traceback.print_exc()
        return jsonify({"error": "Erreur interne du serveur", "code": "internal"}), 500

    # ---- en-têtes de sécurité -------------------------------------------- #
    @app.after_request
    def _headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.is_secure or os.environ.get("EAGLE_HTTPS") == "1":
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if resp.mimetype != "application/pdf" and not request.path.startswith("/v/"):
            resp.headers["Content-Security-Policy"] = CSP
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        elif request.path.startswith("/static/") or request.path in ("/", "/sw.js"):
            resp.headers["Cache-Control"] = "no-cache"
        return resp

    # ---- interface web (SPA / PWA) ---------------------------------------- #
    # index.html : scripts et styles versionnés (?v=…) pour qu'une mise à jour ne laisse jamais d'anciens fichiers en cache
    def _version():
        sha = os.environ.get("VERCEL_GIT_COMMIT_SHA") or os.environ.get("VERCEL_DEPLOYMENT_ID")
        if sha:
            return sha[:10]
        import hashlib
        h = hashlib.sha1()
        for f in sorted(STATIC.rglob("*.js")) + sorted(STATIC.rglob("*.css")):
            h.update(f.read_bytes())
        return h.hexdigest()[:10]
    ver = _version()
    index_html = re.sub(r'((?:src|href)="/static/[^"?]+\.(?:js|css))"', rf'\1?v={ver}"', (STATIC / "index.html").read_text(encoding="utf-8"))

    @app.get("/")
    def index():
        r = Response(index_html, mimetype="text/html")
        r.headers["Cache-Control"] = "no-cache"
        r.headers["ETag"] = f'"{ver}"'
        return r

    @app.get("/static/<path:path>")
    def static_files(path):
        return send_from_directory(STATIC, path)

    @app.get("/sw.js")
    def sw():
        r = send_from_directory(STATIC, "sw.js", mimetype="application/javascript")
        r.headers["Service-Worker-Allowed"] = "/"
        return r

    @app.get("/manifest.webmanifest")
    def manifest():
        return send_from_directory(STATIC, "manifest.webmanifest", mimetype="application/manifest+json")

    # ---- tâche planifiée Vercel (cron quotidien) : alertes + sauvegarde ----- #
    @app.get("/api/cron/daily")
    def cron_daily():
        secret = os.environ.get("CRON_SECRET")
        if not secret or request.headers.get("Authorization") != f"Bearer {secret}":
            return jsonify({"error": "Non autorisé"}), 401
        from .api_core import refresh_notifications
        refresh_notifications()
        D.commit()
        last = B.listing()
        made = None
        if not last or last[0]["created_at"][:10] < time.strftime("%Y-%m-%d"):
            made = B.create().name
        return jsonify({"ok": True, "backup": made})

    if background and os.environ.get("EAGLE_NO_WORKER") != "1":
        threading.Thread(target=_worker, args=(app,), daemon=True).start()
    return app


def main():
    app = create_app()
    host, port = os.environ.get("EAGLE_HOST", "127.0.0.1"), int(os.environ.get("EAGLE_PORT", 8000))
    print(f"EAGLE SERVICES → http://{host}:{port}", flush=True)
    app.run(host=host, port=port, threaded=True, debug=False)


if __name__ == "__main__":
    main()
