"""Stockage des fichiers téléversés (logo, cachet, signatures, photos, justificatifs).

* Mode local (SQLite) : dossier data/uploads.
* Mode PostgreSQL (Vercel) : table stored_files — le disque de Vercel est éphémère.
  Les fichiers restent privés : ils ne sont servis que via les liens signés de /files/<nom>.
"""
import mimetypes
import re

from . import db as D
from .config import DATA, UPLOADS

_NAME = re.compile(r"^[a-f0-9]{32}\.(jpg|png|webp|pdf)$")
_CACHE = DATA / "filecache"


def valid(name):
    return bool(name and _NAME.match(name))


def put(name, data):
    if D.IS_PG:
        D.ex("INSERT INTO stored_files(name, mime, data) VALUES(?,?,?) ON CONFLICT(name) DO NOTHING",
             (name, mimetypes.guess_type(name)[0] or "application/octet-stream", data))
    else:
        (UPLOADS / name).write_bytes(data)


def get(name):
    if not valid(name):
        return None
    if D.IS_PG:
        r = D.one("SELECT data FROM stored_files WHERE name=?", (name,))
        return bytes(r["data"]) if r else None
    p = UPLOADS / name
    return p.read_bytes() if p.exists() else None


def remove(name):
    if not valid(name):
        return
    if D.IS_PG:
        D.ex("DELETE FROM stored_files WHERE name=?", (name,))
    else:
        (UPLOADS / name).unlink(missing_ok=True)


def local_path(name):
    """Chemin lisible par ReportLab (copie en cache /tmp en mode PostgreSQL)."""
    if not valid(name):
        return UPLOADS / "__absent__"
    if not D.IS_PG:
        return UPLOADS / name
    _CACHE.mkdir(parents=True, exist_ok=True)
    p = _CACHE / name
    if not p.exists():
        data = get(name)
        if data:
            p.write_bytes(data)
    return p
