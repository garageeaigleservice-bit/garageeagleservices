"""Utilitaires : erreurs API, validation, dates, montants, fichiers sécurisés."""
import base64
import hashlib
import hmac
import os
import re
import secrets
import shutil
import subprocess
import time
from datetime import date, datetime, timedelta

from flask import request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import MAX_UPLOAD, SECRET, UPLOADS


class ApiError(Exception):
    def __init__(self, message, status=400, code=None, fields=None):
        super().__init__(message)
        self.message, self.status, self.code, self.fields = message, status, code, fields


# --------------------------------------------------------------------------- #
#  Validation
# --------------------------------------------------------------------------- #
def F(type="str", req=False, max=500, choices=None, default=None, min=None):
    return dict(type=type, req=req, max=max, choices=choices, default=default, min=min)


_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def clean(data, spec, partial=False):
    """Valide et nettoie `data` selon `spec`. Ignore tout champ non déclaré."""
    out, errors = {}, {}
    data = data or {}
    for name, f in spec.items():
        if name not in data:
            if not partial and f["req"] and f["default"] is None:
                errors[name] = "Champ obligatoire"
            elif not partial and f["default"] is not None:
                out[name] = f["default"]
            continue
        v = data[name]
        if isinstance(v, str):
            v = v.strip()
        if v in (None, ""):
            if f["req"]:
                errors[name] = "Champ obligatoire"
            else:
                out[name] = f["default"]
            continue
        t = f["type"]
        try:
            if t == "str":
                v = str(v)
                if len(v) > f["max"]:
                    raise ValueError(f"{f['max']} caractères maximum")
            elif t == "int":
                v = int(float(v))
            elif t == "float":
                v = round(float(v), 4)
            elif t == "bool":
                v = 1 if v in (True, 1, "1", "true", "on") else 0
            elif t == "date":
                v = str(v)[:10]
                if not _DATE.match(v):
                    raise ValueError("Date invalide (AAAA-MM-JJ)")
                datetime.strptime(v, "%Y-%m-%d")
            elif t == "email":
                v = str(v).lower()
                if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
                    raise ValueError("Adresse e-mail invalide")
            elif t == "id":
                v = int(v)
            if f["min"] is not None and t in ("int", "float") and v < f["min"]:
                raise ValueError(f"Valeur minimale : {f['min']}")
            if f["choices"] and v not in f["choices"]:
                raise ValueError("Valeur non autorisée")
            out[name] = v
        except (ValueError, TypeError) as e:
            errors[name] = str(e) if str(e) and "invalid literal" not in str(e) and "could not convert" not in str(e) else "Valeur invalide"
    if errors:
        raise ApiError("Certains champs sont invalides", 422, "validation", errors)
    return out


# --------------------------------------------------------------------------- #
#  Dates / montants
# --------------------------------------------------------------------------- #
def today():
    return date.today().isoformat()


def now():
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def add_months(iso, months):
    d = datetime.strptime(iso[:10], "%Y-%m-%d").date()
    m = d.month - 1 + int(months)
    y, m = d.year + m // 12, m % 12 + 1
    day = min(d.day, [31, 29 if y % 4 == 0 and (y % 100 != 0 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return date(y, m, day).isoformat()


def add_days(iso, days):
    return (datetime.strptime(iso[:10], "%Y-%m-%d").date() + timedelta(days=int(days))).isoformat()


def money(x):
    return round(float(x or 0) + 1e-9, 2)


def fmt_money(x, symbol="$"):
    s = f"{abs(money(x)):,.2f}".replace(",", " ").replace(".", ",")
    return f"{'-' if x < 0 else ''}{s} {symbol}"


def fmt_date(iso):
    if not iso:
        return ""
    try:
        return datetime.strptime(iso[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return iso


_U = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze",
      "treize", "quatorze", "quinze", "seize", "dix-sept", "dix-huit", "dix-neuf"]
_T = ["", "", "vingt", "trente", "quarante", "cinquante", "soixante"]


def _lt100(n):
    if n < 20:
        return _U[n]
    if n < 70:
        t, u = divmod(n, 10)
        return _T[t] + (" et un" if u == 1 else ("-" + _U[u] if u else ""))
    if n < 80:
        return "soixante" + (" et onze" if n == 71 else "-" + _U[n - 60])
    if n == 80:
        return "quatre-vingts"
    return "quatre-vingt-" + _U[n - 80]


def _lt1000(n):
    c, r = divmod(n, 100)
    if c == 0:
        return _lt100(r)
    s = "cent" if c == 1 else _U[c] + " cent"
    if r == 0:
        return s + ("s" if c > 1 else "")
    return s + " " + _lt100(r)


def int_to_words(n):
    if n == 0:
        return "zéro"
    parts = []
    for div, name in ((10**9, "milliard"), (10**6, "million")):
        q_, n = divmod(n, div)
        if q_:
            parts.append(_lt1000(q_) + " " + name + ("s" if q_ > 1 else ""))
    q_, n = divmod(n, 1000)
    if q_:
        parts.append(("mille" if q_ == 1 else _lt1000(q_) + " mille"))
    if n:
        parts.append(_lt1000(n))
    return " ".join(parts)


CURRENCY_WORDS = {"USD": ("dollars américains", "cents"), "CDF": ("francs congolais", "centimes"),
                  "FC": ("francs congolais", "centimes"), "EUR": ("euros", "centimes")}


def amount_in_words(amount, currency="USD"):
    amount = abs(money(amount))
    whole, cents = int(amount), int(round((amount - int(amount)) * 100))
    big, small = CURRENCY_WORDS.get(currency, (currency, "centimes"))
    s = int_to_words(whole) + " " + big
    if cents:
        s += " et " + int_to_words(cents) + " " + small
    return s[0].upper() + s[1:]


# --------------------------------------------------------------------------- #
#  Jetons signés (liens de partage, vérification QR, URLs de fichiers)
# --------------------------------------------------------------------------- #
def _ser(salt):
    return URLSafeTimedSerializer(SECRET, salt=salt)


def sign_token(payload, salt):
    return _ser(salt).dumps(payload)


def read_token(token, salt, max_age):
    try:
        return _ser(salt).loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None


def sign_file(name, ttl=3600):
    exp = int(time.time()) + ttl
    sig = hmac.new(SECRET, f"{name}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"/files/{name}?exp={exp}&sig={sig}"


def check_file_sig(name, exp, sig):
    try:
        if int(exp) < time.time():
            return False
    except (TypeError, ValueError):
        return False
    good = hmac.new(SECRET, f"{name}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    return hmac.compare_digest(good, sig or "")


def file_url(name):
    return sign_file(name) if name else None


def base_url():
    from .db import setting
    pub = setting("public_url", "").rstrip("/")
    return pub or request.host_url.rstrip("/")


# --------------------------------------------------------------------------- #
#  Upload sécurisé : extension + signature binaire + taille + antivirus optionnel
# --------------------------------------------------------------------------- #
MAGIC = {
    b"\xff\xd8\xff": ".jpg",
    b"\x89PNG\r\n\x1a\n": ".png",
    b"%PDF-": ".pdf",
}


def detect_ext(head):
    for sig, ext in MAGIC.items():
        if head.startswith(sig):
            return ext
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    return None


def save_upload(file_storage, allow_pdf=False):
    if file_storage is None or not file_storage.filename:
        raise ApiError("Aucun fichier reçu")
    data = file_storage.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise ApiError("Fichier trop volumineux (6 Mo maximum)", 413)
    ext = detect_ext(data[:16])
    declared = os.path.splitext(file_storage.filename)[1].lower().replace(".jpeg", ".jpg")
    if ext is None or (ext == ".pdf" and not allow_pdf):
        raise ApiError("Format non autorisé (JPG, PNG, WEBP" + (", PDF" if allow_pdf else "") + ")", 415)
    if declared and declared != ext:
        raise ApiError("L'extension ne correspond pas au contenu du fichier", 415)
    name = secrets.token_hex(16) + ext
    scanner = shutil.which("clamscan")
    if not scanner:
        from . import storage
        storage.put(name, data)
        return name
    path = UPLOADS / name
    path.write_bytes(data)
    if scanner:  # antivirus ClamAV si installé
        try:
            r = subprocess.run([scanner, "--no-summary", str(path)], capture_output=True, timeout=30)
            if r.returncode == 1:
                path.unlink(missing_ok=True)
                raise ApiError("Fichier rejeté par l'antivirus", 422)
        except subprocess.TimeoutExpired:
            pass
    if not path.exists():
        return name
    from . import storage
    if storage.D.IS_PG:
        storage.put(name, path.read_bytes())
        path.unlink(missing_ok=True)
    return name


def save_image_bytes(data):
    """Image déjà en mémoire (ex. téléchargée depuis un lien) → stockage sécurisé. Retourne le nom du fichier."""
    if len(data) > MAX_UPLOAD:
        raise ApiError("Image trop volumineuse (6 Mo maximum)", 413)
    ext = detect_ext(data[:16])
    if ext not in (".jpg", ".png", ".webp"):
        raise ApiError("Le lien ne pointe pas vers une image JPG, PNG ou WEBP", 415)
    name = secrets.token_hex(16) + ext
    from . import storage
    storage.put(name, data)
    return name


def save_data_url(data_url):
    """Signature manuscrite (canvas) → PNG sécurisé."""
    m = re.match(r"^data:image/png;base64,([A-Za-z0-9+/=]+)$", data_url or "")
    if not m:
        raise ApiError("Signature invalide")
    raw = base64.b64decode(m.group(1))
    if len(raw) > 400_000 or not raw.startswith(b"\x89PNG"):
        raise ApiError("Signature invalide")
    name = secrets.token_hex(16) + ".png"
    from . import storage
    storage.put(name, raw)
    return name
