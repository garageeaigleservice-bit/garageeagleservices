"""Configuration centrale d'EAGLE SERVICES."""
import os
import pathlib
import secrets

BASE = pathlib.Path(__file__).resolve().parent.parent
ON_VERCEL = bool(os.environ.get("VERCEL"))
DATABASE_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or ""
# Vercel : système de fichiers en lecture seule sauf /tmp (éphémère) — données durables dans PostgreSQL
DATA = pathlib.Path(os.environ.get("EAGLE_DATA") or ("/tmp/eagle-data" if ON_VERCEL else BASE / "data"))
DB_PATH = DATA / "eagle.db"
UPLOADS = DATA / "uploads"
BACKUPS = DATA / "backups"
STATIC = BASE / "static"

for _d in (DATA, UPLOADS, BACKUPS):
    _d.mkdir(parents=True, exist_ok=True)

ACCESS_TTL = int(os.environ.get("EAGLE_ACCESS_TTL", 15 * 60))          # 15 min
REFRESH_TTL = int(os.environ.get("EAGLE_REFRESH_TTL", 7 * 24 * 3600))  # 7 jours
SECURE_COOKIES = os.environ.get("EAGLE_HTTPS", "0") == "1"
MAX_UPLOAD = 6 * 1024 * 1024
MAX_FAILED = 5
LOCK_MINUTES = 15
BACKUP_KEEP = int(os.environ.get("EAGLE_BACKUP_KEEP", 14))


def _load_secret() -> bytes:
    env = os.environ.get("EAGLE_SECRET")
    if env:
        return env.encode()
    f = DATA / "secret.key"
    if not f.exists():
        f.write_text(secrets.token_hex(48))
        try:
            os.chmod(f, 0o600)
        except OSError:
            pass
    return f.read_text().strip().encode()


SECRET = _load_secret()
