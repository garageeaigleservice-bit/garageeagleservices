"""Sauvegardes automatiques chiffrées (AES-256-GCM) + vérification + restauration.

Archive : tar.gz( base SQLite cohérente + dossier uploads ) chiffrée avec une clé
dérivée du secret de l'application. Usage CLI :
    python -m server.backup create | list | verify <fichier> | restore <fichier>
"""
import gzip
import hashlib
import io
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from datetime import datetime

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import BACKUP_KEEP, BACKUPS, DB_PATH, SECRET, UPLOADS

MAGIC = b"EAGLEBK1"


def _key():
    return hashlib.sha256(b"eagle-backup|" + SECRET).digest()


# ---- Mode PostgreSQL (Vercel) : export JSON chiffré stocké dans la base --------- #
def _pg_dump():
    from . import db as D
    import base64
    import json
    tables = [r["table_name"] for r in D.q("""SELECT table_name FROM information_schema.tables
                 WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name <> 'stored_backups'""")]
    out = {"format": "eagle-pg-json-1", "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "tables": {}}
    for t in tables:
        rows = D.q(f'SELECT * FROM "{t}"')
        for r in rows:
            for k, v in r.items():
                if isinstance(v, (bytes, bytearray, memoryview)):
                    r[k] = {"b64": base64.b64encode(bytes(v)).decode()}
        out["tables"][t] = rows
    return gzip.compress(json.dumps(out, ensure_ascii=False, default=str).encode())


def _seal(raw):
    nonce = os.urandom(12)
    return MAGIC + nonce + AESGCM(_key()).encrypt(nonce, raw, MAGIC)


def _pg_create():
    from . import db as D
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"eagle-{stamp}.bak"
    D.ex("INSERT INTO stored_backups(name, data) VALUES(?,?) ON CONFLICT(name) DO NOTHING", (name, _seal(_pg_dump())))
    for r in D.q("SELECT name FROM stored_backups ORDER BY name DESC")[BACKUP_KEEP:]:
        D.ex("DELETE FROM stored_backups WHERE name=?", (r["name"],))
    D.commit()
    return BACKUPS / name


def materialize(name):
    """Mode PostgreSQL : copie la sauvegarde dans /tmp pour la vérifier ou la télécharger."""
    p = BACKUPS / name
    if _is_pg() and not p.exists():
        from . import db as D
        r = D.one("SELECT data FROM stored_backups WHERE name=?", (name,))
        if r:
            p.write_bytes(bytes(r["data"]))
    return p


def _is_pg():
    from . import db as D
    return D.IS_PG


def create():
    if _is_pg():
        return _pg_create()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    with tempfile.TemporaryDirectory() as tmp:
        snap = os.path.join(tmp, "eagle.db")
        src = sqlite3.connect(DB_PATH)
        dst = sqlite3.connect(snap)
        src.backup(dst)  # copie cohérente même base en cours d'utilisation
        dst.close()
        src.close()
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            tar.add(snap, arcname="eagle.db")
            if UPLOADS.exists():
                tar.add(UPLOADS, arcname="uploads")
        nonce = os.urandom(12)
        blob = MAGIC + nonce + AESGCM(_key()).encrypt(nonce, buf.getvalue(), MAGIC)
    path = BACKUPS / f"eagle-{stamp}.bak"
    path.write_bytes(blob)
    for old in sorted(BACKUPS.glob("eagle-*.bak"))[:-BACKUP_KEEP]:
        old.unlink(missing_ok=True)
    return path


def _open(path):
    raw = open(path, "rb").read()
    if not raw.startswith(MAGIC):
        raise ValueError("Fichier de sauvegarde invalide")
    nonce, ct = raw[8:20], raw[20:]
    return AESGCM(_key()).decrypt(nonce, ct, MAGIC)


def verify(path):
    """Déchiffre dans un dossier temporaire et lance PRAGMA integrity_check."""
    if _is_pg():
        import json
        data = json.loads(gzip.decompress(_open(materialize(os.path.basename(str(path))))))
        return {"integrity": data.get("format") == "eagle-pg-json-1", "tables": len(data["tables"]),
                "clients": len(data["tables"].get("clients", []))}
    data = _open(path)
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            tar.extractall(tmp, filter="data")
        conn = sqlite3.connect(os.path.join(tmp, "eagle.db"))
        ok = conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        tables = conn.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        clients = conn.execute("SELECT count(*) FROM clients").fetchone()[0]
        conn.close()
    return {"integrity": ok, "tables": tables, "clients": clients}


def restore(path):
    if _is_pg():
        raise RuntimeError("Mode PostgreSQL : restaurez depuis l'historique de la base (Neon → Restore).")
    data = _open(path)
    safety = BACKUPS / f"avant-restauration-{datetime.now():%Y%m%d-%H%M%S}.db"
    if DB_PATH.exists():
        shutil.copy2(DB_PATH, safety)
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            tar.extractall(tmp, filter="data")
        for ext in ("-wal", "-shm"):
            (DB_PATH.parent / f"{DB_PATH.name}{ext}").unlink(missing_ok=True)
        shutil.copy2(os.path.join(tmp, "eagle.db"), DB_PATH)
        up = os.path.join(tmp, "uploads")
        if os.path.isdir(up):
            shutil.copytree(up, UPLOADS, dirs_exist_ok=True)
    return str(safety)


def listing():
    if _is_pg():
        from . import db as D
        return [{"name": r["name"], "size": r["size"], "created_at": r["created_at"]} for r in
                D.q("SELECT name, octet_length(data) size, created_at FROM stored_backups ORDER BY name DESC")]
    out = []
    for p in sorted(BACKUPS.glob("eagle-*.bak"), reverse=True):
        st = p.stat()
        out.append({"name": p.name, "size": st.st_size,
                    "created_at": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")})
    return out


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "create":
        print("Sauvegarde créée :", create())
    elif cmd == "list":
        for b in listing():
            print(b["created_at"], b["size"], b["name"])
    elif cmd == "verify":
        print(verify(sys.argv[2]))
    elif cmd == "restore":
        print("Base précédente conservée dans :", restore(sys.argv[2]))
        print("Restauration terminée. Redémarrez le serveur.")
    else:
        print(__doc__)
