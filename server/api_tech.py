"""Technique : diagnostic avancé (analyse croisée) et recherche de pièces exactes par VIN / châssis."""
import csv
import io
import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta
from urllib.parse import quote

from flask import Blueprint, g, request

from . import db as D
from . import techdata as T
from .api_crud import RES, Res, _row, _row_full, register
from .security import audit, can, need, need_any
from .util import ApiError, F, clean, file_url, fmt_date, save_image_bytes, today

bp = Blueprint("tech", __name__)
CATEGORIES = ["Filtres", "Lubrifiants", "Allumage", "Injection", "Capteurs", "Freinage", "Suspension", "Direction", "Distribution",
              "Refroidissement", "Électricité", "Embrayage", "Transmission", "Échappement", "Climatisation", "Pneumatiques", "Entretien", "Carrosserie"]


def _norm(s):
    """Clé de comparaison : majuscules, sans espaces ni tirets (1GD-FTV ≡ 1GDFTV)."""
    return re.sub(r"[\s\-]", "", (s or "").upper())


def _code(s):
    """Valeur stockée : majuscules sans espaces, tirets conservés (1GD-FTV)."""
    return re.sub(r"\s", "", (s or "").upper()) or None


# --------------------------------------------------------------------------- #
#  Modèles & codes (base du décodeur, enrichie par l'atelier)
# --------------------------------------------------------------------------- #
def vm_before(data, rid):
    for k in ("code_prefix", "vin_prefix"):
        if data.get(k):
            data[k] = _norm(data[k])
    if data.get("engine_code"):
        data["engine_code"] = _code(data["engine_code"])
    if rid is None:
        data.setdefault("source", "atelier")
        data["created_by"] = g.user["id"]
    if not data.get("code_prefix") and not data.get("vin_prefix") and rid is None:
        raise ApiError("Indiquez un code modèle (ex. KUN25) ou un préfixe VIN.", 422, "validation", {"code_prefix": "Code modèle ou préfixe VIN requis"})


Res("vmodels", "vehicle_models", "parts", {
    "code_prefix": F(max=20), "vin_prefix": F(max=17), "brand": F(req=True, max=60), "model": F(req=True, max=80), "generation": F(max=80),
    "year_from": F("int", min=1950), "year_to": F("int", min=1950), "engine_code": F(max=20),
    "fuel": F(choices=["Essence", "Diesel", "Hybride", "Électrique", "GPL"]), "notes": F(max=500)},
    "SELECT t.* FROM vehicle_models t", search=["t.code_prefix", "t.vin_prefix", "t.brand", "t.model", "t.engine_code"],
    order="t.brand, t.model, t.code_prefix", filters={"source": "t.source = {}"}, before=vm_before, label="Modèle", title="Modèles & codes",
    export=[("Code modèle", "code_prefix"), ("Préfixe VIN", "vin_prefix"), ("Marque", "brand"), ("Modèle", "model"), ("Génération", "generation"),
            ("Année début", "year_from"), ("Année fin", "year_to"), ("Moteur", "engine_code"), ("Carburant", "fuel"), ("Source", "source")])


def _models():
    return D.q("SELECT * FROM vehicle_models WHERE deleted_at IS NULL")


def learn_vehicle(vid):
    """Un véhicule avec VIN 17 caractères et code modèle/moteur renseignés apprend au décodeur son préfixe VIN (8 premiers caractères)."""
    v = D.one("SELECT * FROM vehicles WHERE id=?", (vid,))
    if not v or not v["vin"] or not (v["model_code"] or v["engine_code"]):
        return
    vin = T._clean_vin(v["vin"])
    if len(vin) != 17:
        return
    pref = vin[:8]
    cur = D.one("SELECT id FROM vehicle_models WHERE vin_prefix=? AND deleted_at IS NULL", (pref,))
    vals = (v["model_code"], v["brand"], v["model"] or "", v["engine_code"], v["fuel"])
    if cur:
        D.ex("UPDATE vehicle_models SET code_prefix=COALESCE(?,code_prefix), brand=?, model=?, engine_code=COALESCE(?,engine_code), fuel=COALESCE(?,fuel) WHERE id=?", (*vals, cur["id"]))
    else:
        D.ex("""INSERT INTO vehicle_models(vin_prefix,code_prefix,brand,model,engine_code,fuel,source,notes,created_by)
                VALUES(?,?,?,?,?,?,'atelier',?,?)""", (pref, *vals, f"Appris du véhicule {v['plate']}", g.user["id"] if g.get("user") else None))


# --------------------------------------------------------------------------- #
#  Décodage en ligne (base publique NHTSA vPIC) : modèle, série, moteur, cylindrée…
# --------------------------------------------------------------------------- #
NHTSA = "https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/{}?format=json"
FUEL_FR = {"gasoline": "Essence", "diesel": "Diesel", "electric": "Électrique", "flexible fuel vehicle (ffv)": "Essence",
           "liquefied petroleum gas (propane or lpg)": "GPL", "compressed natural gas (cng)": "GNV"}
_MEM = {}


def _online_enabled():
    return os.environ.get("EAGLE_ONLINE_DECODE", "1") != "0"


def online_lookup(vin):
    """Interroge la base NHTSA (gratuite, sans clé). Résultat mis en cache en base. None si indisponible."""
    if not _online_enabled() or len(vin) != 17:
        return None
    if vin in _MEM:
        return _MEM[vin]
    row = D.one("SELECT data FROM vin_cache WHERE vin=?", (vin,))
    if row:
        _MEM[vin] = json.loads(row["data"])
        return _MEM[vin]
    try:
        req = urllib.request.Request(NHTSA.format(vin), headers={"User-Agent": "EagleServices/1.0"})
        with urllib.request.urlopen(req, timeout=6) as r:
            raw = json.loads(r.read().decode("utf-8"))["Results"][0]
    except Exception:
        return None
    g_ = lambda k: (raw.get(k) or "").strip() or None   # noqa: E731
    errs = {c.strip() for c in (g_("ErrorCode") or "").split(",") if c.strip()}
    disp = g_("DisplacementL")
    try:
        disp = f"{float(disp):.1f} L" if disp else None
    except ValueError:
        pass
    series = g_("Series")
    code = None
    if series:
        m = re.match(r"^([A-Z]{2,4}\d{2,3}[A-Z]?)\b", series.split("/")[0].strip())
        code = m.group(1) if m else None
    out = dict(source="NHTSA vPIC", make=(g_("Make") or "").title() or None, model=g_("Model"), series=series, model_code=code,
               trim=g_("Trim"), year=int(g_("ModelYear")) if (g_("ModelYear") or "").isdigit() else None,
               engine_code=g_("EngineModel"), displacement=disp, cylinders=g_("EngineCylinders"),
               fuel=FUEL_FR.get((g_("FuelTypePrimary") or "").lower(), g_("FuelTypePrimary")), body=g_("BodyClass"),
               drive=g_("DriveType"), transmission=g_("TransmissionStyle"), power=g_("EngineHP"),
               plant=", ".join(x for x in (g_("PlantCity"), g_("PlantCountry")) if x) or None,
               # 14 = caractères non décodables, 5 = VIN incohérent : détails moteur peu fiables
               reliable=not ({"5", "14"} & errs), found=bool(g_("Model")))
    if out["make"]:
        D.ex("INSERT INTO vin_cache(vin, data) VALUES(?,?) ON CONFLICT(vin) DO NOTHING", (vin, json.dumps(out, ensure_ascii=False)))
    _MEM[vin] = out
    return out


def enrich_online(decoded):
    """Complète le décodage hors ligne avec la base en ligne, sans écraser ce que l'atelier a appris."""
    if not decoded or decoded.get("kind") != "vin" or not decoded.get("valid"):
        return decoded
    on = online_lookup(decoded["normalized"])
    if not on or not on.get("found"):
        return decoded
    decoded["online"] = on
    learned = bool(decoded.get("match"))
    if not decoded.get("brand") and on["make"]:
        decoded["brand"] = on["make"]
    if not decoded.get("model") and on["model"]:
        decoded["model"] = on["model"]
    if not decoded.get("year") and on["year"]:
        decoded["year"] = on["year"]
    if not learned:
        if not decoded.get("model_code") and on["model_code"]:
            decoded["model_code"] = on["model_code"]
        if on["reliable"]:
            if not decoded.get("engine_code") and on["engine_code"]:
                decoded["engine_code"] = on["engine_code"]
            if not decoded.get("fuel") and on["fuel"] in ("Essence", "Diesel", "Hybride", "Électrique", "GPL"):
                decoded["fuel"] = on["fuel"]
        else:
            decoded["warnings"].append("Décodage en ligne partiel : moteur et carburant à confirmer sur la plaque constructeur.")
    return decoded


@bp.get("/api/vin/decode")
@need_any("parts.read", "vehicles.read")
def vin_decode():
    vin = request.args.get("vin", "")
    out = enrich_online(T.decode(vin, _models()))
    same = D.q("""SELECT v.id, v.plate, v.brand, v.model, v.year, c.name client_name FROM vehicles v JOIN clients c ON c.id=v.client_id
                  WHERE v.deleted_at IS NULL AND REPLACE(REPLACE(UPPER(v.vin),' ',''),'-','')=? LIMIT 3""", (_norm(vin),)) if vin else []
    out["fleet"] = same
    return out


# --------------------------------------------------------------------------- #
#  Catalogue de pièces
# --------------------------------------------------------------------------- #
PART_SQL = """SELECT t.*, s.sku, s.qty stock_qty, s.min_qty stock_min, s.sale_price, s.unit, s.name stock_name,
  (SELECT count(*) FROM part_fitments f WHERE f.part_id=t.id) fitments_count
  FROM parts t LEFT JOIN stock_items s ON s.id=t.stock_item_id AND s.deleted_at IS NULL"""


def part_enrich(row):
    """Équivalences en texte (calculé en Python : SQL portable SQLite / PostgreSQL)."""
    row["crossrefs_text"] = " · ".join(f"{x['maker']} {x['ref']}" for x in D.q("SELECT maker, ref FROM part_crossrefs WHERE part_id=? ORDER BY maker", (row["id"],))) or None


def part_before(data, rid):
    if data.get("oem_ref"):
        data["oem_ref"] = data["oem_ref"].upper().strip()
    if rid is None:
        data["created_by"] = g.user["id"]
    if data.get("stock_item_id") and not D.one("SELECT id FROM stock_items WHERE id=? AND deleted_at IS NULL", (data["stock_item_id"],)):
        raise ApiError("Article de stock introuvable", 422, "validation", {"stock_item_id": "Article introuvable"})


def part_detail(row):
    row["crossrefs"] = D.q("SELECT id, maker, ref FROM part_crossrefs WHERE part_id=? ORDER BY maker", (row["id"],))
    row["fitments"] = D.q("""SELECT f.*, v.plate last_plate FROM part_fitments f LEFT JOIN vehicles v ON v.id=f.last_vehicle_id
                             WHERE f.part_id=? ORDER BY f.brand, f.model, f.model_code""", (row["id"],))


Res("parts", "parts", "parts", {
    "oem_ref": F(req=True, max=60), "name": F(req=True, max=160), "category": F(max=40), "part_brand": F(max=60),
    "stock_item_id": F("id"), "notes": F(max=1000), "photo": F(max=80)},
    PART_SQL, search=["t.oem_ref", "t.name", "t.part_brand", "s.sku"], files=("photo",),
    order="t.category, t.name", filters={"category": "t.category = {}"}, before=part_before, enrich=part_enrich, detail=part_detail, label="Pièce",
    title="Catalogue de pièces", export=[("Référence", "oem_ref"), ("Désignation", "name"), ("Catégorie", "category"), ("Marque pièce", "part_brand"),
                                          ("Équivalences", "crossrefs_text"), ("SKU stock", "sku"), ("En stock", "stock_qty"), ("Prix", "sale_price")])

FIT_SPEC = {"brand": F(max=60), "model": F(max=80), "model_code": F(max=20), "engine_code": F(max=20), "year_from": F("int", min=1950),
            "year_to": F("int", min=1950), "vin_prefix": F(max=17), "position": F(max=60), "qty": F("float", min=0), "notes": F(max=300)}


def _fit_clean(d):
    for k in ("model_code", "vin_prefix"):
        if d.get(k):
            d[k] = _norm(d[k])
    if d.get("engine_code"):
        d["engine_code"] = _code(d["engine_code"])
    if d.get("year_from") and d.get("year_to") and d["year_to"] < d["year_from"]:
        raise ApiError("L'année de fin précède l'année de début", 422, "validation", {"year_to": "Incohérent"})
    return d


@bp.post("/api/parts/<int:pid>/fitments")
@need("parts.write")
def fit_add(pid):
    _row(RES["parts"], pid)
    d = _fit_clean(clean(request.get_json(silent=True), FIT_SPEC))
    if not any(d.get(k) for k in ("brand", "model", "model_code", "engine_code", "vin_prefix")):
        d["notes"] = d.get("notes") or "Pièce universelle"
    cols = list(d) + ["part_id", "created_by"]
    fid = D.ex(f"INSERT INTO part_fitments({','.join(cols)}) VALUES({','.join('?' * len(cols))})", [*d.values(), pid, g.user["id"]])
    audit("fitment_added", "parts", pid, d)
    return {"id": fid}, 201


@bp.delete("/api/parts/<int:pid>/fitments/<int:fid>")
@need("parts.write")
def fit_del(pid, fid):
    D.ex("DELETE FROM part_fitments WHERE id=? AND part_id=?", (fid, pid))
    audit("fitment_deleted", "parts", pid, {"fitment": fid})
    return {"ok": True}


@bp.post("/api/parts/<int:pid>/crossrefs")
@need("parts.write")
def xref_add(pid):
    _row(RES["parts"], pid)
    d = clean(request.get_json(silent=True), {"maker": F(req=True, max=60), "ref": F(req=True, max=60)})
    xid = D.ex("INSERT INTO part_crossrefs(part_id,maker,ref) VALUES(?,?,?)", (pid, d["maker"], d["ref"].upper()))
    return {"id": xid}, 201


@bp.delete("/api/parts/<int:pid>/crossrefs/<int:xid>")
@need("parts.write")
def xref_del(pid, xid):
    D.ex("DELETE FROM part_crossrefs WHERE id=? AND part_id=?", (xid, pid))
    return {"ok": True}


@bp.get("/api/parts/meta")
@need("parts.read")
def parts_meta():
    used = [r["category"] for r in D.q("SELECT DISTINCT category FROM parts WHERE deleted_at IS NULL AND category IS NOT NULL")]
    return {"categories": list(dict.fromkeys(CATEGORIES + used)),
            "counts": {"parts": D.val("SELECT count(*) FROM parts WHERE deleted_at IS NULL", (), 0),
                       "fitments": D.val("SELECT count(*) FROM part_fitments", (), 0),
                       "models": D.val("SELECT count(*) FROM vehicle_models WHERE deleted_at IS NULL", (), 0),
                       "learned": D.val("SELECT count(*) FROM vehicle_models WHERE deleted_at IS NULL AND source='atelier'", (), 0)}}


# --------------------------------------------------------------------------- #
#  Recherche de pièces exactes
# --------------------------------------------------------------------------- #
LEVELS = {"exacte": "Exacte", "compatible": "Compatible", "probable": "Probable", "universelle": "Universelle"}


def vehicle_profile(args):
    """Profil technique : véhicule du parc et/ou VIN décodé, champs saisis prioritaires."""
    p = dict(brand=None, model=None, model_code=None, engine_code=None, year=None, vin=None, fuel=None, vehicle_id=None, plate=None)
    decoded = None
    v = None
    if args.get("vehicle_id"):
        v = D.one("SELECT * FROM vehicles WHERE id=? AND deleted_at IS NULL", (args["vehicle_id"],))
        if not v:
            raise ApiError("Véhicule introuvable", 404)
    elif args.get("vin") and len(_norm(args["vin"])) >= 8:   # le VIN saisi appartient-il à un véhicule du parc ?
        v = D.one("""SELECT * FROM vehicles WHERE deleted_at IS NULL AND REPLACE(REPLACE(UPPER(vin),' ',''),'-','')=? LIMIT 1""", (_norm(args["vin"]),))
    if v:
        p.update(vehicle_id=v["id"], plate=v["plate"], brand=v["brand"], model=v["model"], model_code=v["model_code"], engine_code=v["engine_code"],
                 year=v["year"], vin=v["vin"], fuel=v["fuel"], vehicle_has=dict(model_code=bool(v["model_code"]), engine_code=bool(v["engine_code"])))
    vin = args.get("vin") or p["vin"]
    if vin:
        decoded = enrich_online(T.decode(vin, _models()))
        p["vin"] = decoded["normalized"]
        if decoded.get("kind") == "frame":
            p["frame"] = re.sub(r"\s+", "-", (vin or "").strip().upper())
        for k in ("brand", "model", "model_code", "engine_code", "fuel"):
            if not p.get(k) and decoded.get(k):
                p[k] = decoded[k]
        if not p["year"] and decoded.get("year"):
            p["year"] = decoded["year"]
    for k in ("brand", "model", "model_code", "engine_code"):
        if args.get(k):
            p[k] = args[k]
    if args.get("year"):
        try:
            p["year"] = int(args["year"])
        except ValueError:
            pass
    if p["brand"]:
        p["brand"] = re.sub(r"\s*\(.*\)$", "", p["brand"])   # « Toyota (Thaïlande) » → « Toyota »
    p["model_code"] = _norm(p["model_code"]) or None
    p["engine_code"] = _code(p["engine_code"])
    return p, decoded


def _eq(a, b):
    return (a or "").strip().lower() == (b or "").strip().lower()


def match_fitment(f, p):
    """Retourne (niveau, score, raisons) ou None si incompatible."""
    reasons = []
    vin = _norm(p.get("vin"))
    if f["vin_prefix"]:
        if vin and len(vin) == 17:
            if vin.startswith(f["vin_prefix"]):
                return "exacte", 100, [f"Préfixe VIN {f['vin_prefix']} identique"]
            return None
        if not vin:
            reasons.append(f"Réservée aux VIN {f['vin_prefix']}…")
    if f["brand"] and p.get("brand") and not _eq(f["brand"], p["brand"]):
        return None
    if f["year_from"] and p.get("year") and p["year"] < f["year_from"]:
        return None
    if f["year_to"] and p.get("year") and p["year"] > f["year_to"]:
        return None
    if f["engine_code"] and p.get("engine_code") and _norm(f["engine_code"]) != _norm(p["engine_code"]):
        return None
    code_ok = bool(f["model_code"] and p.get("model_code") and p["model_code"].startswith(f["model_code"]))
    if f["model_code"] and p.get("model_code") and not code_ok:
        return None
    eng_ok = bool(f["engine_code"] and p.get("engine_code") and _norm(p["engine_code"]) == _norm(f["engine_code"]))
    model_ok = bool(f["model"] and p.get("model") and (f["model"].lower() in p["model"].lower() or p["model"].lower() in f["model"].lower()))
    if f["model"] and p.get("model") and not model_ok and not code_ok:
        return None
    year_txt = ""
    if p.get("year") and (f["year_from"] or f["year_to"]):
        year_txt = f"années {f['year_from'] or '…'}–{f['year_to'] or '…'}"
    if code_ok and eng_ok:
        level, score = "exacte", 92
        reasons.append(f"Code modèle {f['model_code']} et moteur {f['engine_code']}")
    elif code_ok:
        level, score = ("exacte", 88) if not f["engine_code"] else ("compatible", 75)
        reasons.append(f"Code modèle {f['model_code']}" + ("" if not f["engine_code"] else f" — moteur {f['engine_code']} à confirmer"))
    elif eng_ok and not f["model_code"] and not f["model"]:
        level, score = "compatible", 80
        reasons.append(f"Même moteur {f['engine_code']}")
    elif eng_ok and model_ok:
        level, score = "compatible", 78
        reasons.append(f"{f['model']} — moteur {f['engine_code']}")
    elif model_ok and not f["model_code"] and not f["engine_code"]:
        level, score = "compatible", 70
        reasons.append(f"{f['brand'] or ''} {f['model']}".strip())
    elif model_ok:
        level, score = "probable", 55
        reasons.append(f"{f['model']} — " + ("code modèle" if f["model_code"] else "moteur") + " à confirmer")
    elif not any(f[k] for k in ("brand", "model", "model_code", "engine_code", "vin_prefix")):
        level, score = "universelle", 35
        reasons.append("Pièce universelle")
    elif f["brand"] and not any(f[k] for k in ("model", "model_code", "engine_code")) and p.get("brand"):
        level, score = "probable", 45
        reasons.append(f"Toutes {f['brand']}")
    elif (f["model_code"] or f["engine_code"]) and not p.get("model_code") and not p.get("engine_code") and (model_ok or (f["brand"] and p.get("brand"))):
        level, score = "probable", 40
        reasons.append("Code modèle / moteur du véhicule inconnu : à confirmer")
    else:
        return None
    if year_txt:
        reasons.append(year_txt)
    if f["confirmed_count"]:
        score = min(score + min(8, 2 * f["confirmed_count"]), 99)
        reasons.append(f"Monté {f['confirmed_count']} fois à l'atelier")
    if f["position"]:
        reasons.append(f["position"])
    return level, score, reasons


def search_parts(p, category=None, term=None, categories=None, limit=60):
    w, a = ["t.deleted_at IS NULL"], []
    if category:
        w.append("t.category=?")
        a.append(category)
    if categories:
        w.append(f"t.category IN ({','.join('?' * len(categories))})")
        a.extend(categories)
    if term:
        w.append("(LOWER(t.name) LIKE ? OR LOWER(t.oem_ref) LIKE ? OR EXISTS(SELECT 1 FROM part_crossrefs x WHERE x.part_id=t.id AND LOWER(x.ref) LIKE ?))")
        a.extend([f"%{term.lower()}%"] * 3)
    parts = {r["id"]: r for r in D.q(f"{PART_SQL} WHERE {' AND '.join(w)}", a)}
    for r in parts.values():
        part_enrich(r)
    if not parts:
        return []
    fits = D.q(f"SELECT * FROM part_fitments WHERE part_id IN ({','.join('?' * len(parts))})", list(parts))
    best = {}
    for f in fits:
        m = match_fitment(f, p)
        if m and (f["part_id"] not in best or m[1] > best[f["part_id"]][1]):
            best[f["part_id"]] = (*m, f)
    out = []
    for pid, (level, score, reasons, f) in best.items():
        r = dict(parts[pid])
        r["photo_url"] = file_url(r.get("photo"))
        r.update(level=level, level_label=LEVELS[level], score=score, reasons=reasons, fitment_id=f["id"], fit_qty=f["qty"], fit_position=f["position"],
                 in_stock=bool(r.get("stock_qty") and r["stock_qty"] > 0))
        out.append(r)
    out.sort(key=lambda r: (-r["score"], not r["in_stock"], r["name"]))
    return out[:limit]


def fleet_history(p, exclude_vid=None):
    """Articles réellement posés sur des véhicules identiques (même code modèle, ou même marque/modèle/moteur)."""
    if p.get("model_code"):
        cond, a = "REPLACE(UPPER(v.model_code),'-','') LIKE ?", [p["model_code"][:5] + "%"]
    elif p.get("brand") and p.get("model"):
        cond, a = "LOWER(v.brand)=LOWER(?) AND LOWER(v.model)=LOWER(?)", [p["brand"], p["model"]]
        if p.get("engine_code"):
            cond += " AND (v.engine_code IS NULL OR v.engine_code=?)"
            a.append(p["engine_code"])
    else:
        return []
    a2 = [*a, exclude_vid or -1]
    rows = D.q(f"""SELECT s.id stock_item_id, s.name, s.sku, s.category, s.qty stock_qty, s.sale_price, count(*) uses, count(DISTINCT v.id) vehicles, max(d) last_used
        FROM (SELECT ii.stock_item_id sid, i.vehicle_id vid, i.issue_date d FROM invoice_items ii JOIN invoices i ON i.id=ii.invoice_id
                WHERE i.deleted_at IS NULL AND i.status!='annulee' AND i.kind='facture' AND ii.stock_item_id IS NOT NULL
              UNION ALL
              SELECT wp.stock_item_id, w.vehicle_id, SUBSTR(CAST(w.created_at AS TEXT),1,10) FROM work_order_parts wp JOIN work_orders w ON w.id=wp.work_order_id
                WHERE w.deleted_at IS NULL AND wp.stock_item_id IS NOT NULL) u
        JOIN vehicles v ON v.id=u.vid JOIN stock_items s ON s.id=u.sid
        WHERE {cond} AND v.id != ? GROUP BY s.id ORDER BY uses DESC, last_used DESC LIMIT 15""", a2)
    return rows


def external_links(p):
    """Catalogues d'origine (EPC) en ligne : schémas éclatés et références exactes pour la plupart des marques."""
    links = []
    vin = _norm(p.get("vin"))
    brand = (p.get("brand") or "").strip()
    frame = p.get("frame")
    if vin and len(vin) == 17:
        links.append(dict(kind="epc", label=f"Catalogue d'origine{' ' + brand if brand else ''} par VIN — schémas et références exactes",
                          source="Partsouq · 60+ marques", url=f"https://partsouq.com/en/catalogs/vin/{quote(vin)}/"))
        if brand.lower() in ("toyota", "lexus"):
            links.append(dict(kind="epc", label=f"Catalogue {brand} (recherche par VIN)", source="Partsouq",
                              url=f"https://partsouq.com/en/catalog/{brand.lower()}/search/{quote(vin)}"))
        links.append(dict(kind="info", label="Fiche technique complète du VIN", source="NHTSA vPIC",
                          url=f"https://vpic.nhtsa.dot.gov/decoder/Decoder?VIN={quote(vin)}"))
    elif frame or (vin and len(vin) >= 8):
        links.append(dict(kind="epc", label="Catalogue d'origine par numéro de châssis", source="Partsouq",
                          url=f"https://partsouq.com/en/search/all?q={quote(frame or vin)}"))
    links.append(dict(kind="epc", label="Catalogues constructeurs illustrés (70 marques)", source="7zap", url="https://7zap.com/en/catalog/cars/"))
    q = " ".join(x for x in (brand, p.get("model"), p.get("model_code"), p.get("engine_code")) if x)
    if q:
        links.append(dict(kind="web", label=f"Recherche web : pièces {q}", source="Google", url=f"https://www.google.com/search?q={quote(q + ' pièces référence OEM')}"))
    return links


# --------------------------------------------------------------------------- #
#  Photo d'une pièce depuis un lien web (image copiée d'un catalogue en ligne)
# --------------------------------------------------------------------------- #
def _public_host(host):
    import ipaddress
    import socket
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            return False
    return True


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlparse(newurl)
        if u.scheme not in ("http", "https") or not _public_host(u.hostname or ""):
            raise ApiError("Redirection refusée", 422)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def image_from_url(url):
    """Télécharge une image publique (protégé contre les adresses internes) et la stocke comme fichier privé."""
    u = urllib.parse.urlparse((url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname or not _public_host(u.hostname):
        raise ApiError("Lien d'image invalide : collez l'adresse complète (https://…) d'une image publique", 422, "validation", {"photo_link": "Lien invalide"})
    opener = urllib.request.build_opener(_SafeRedirect)
    req = urllib.request.Request(u.geturl(), headers={"User-Agent": "Mozilla/5.0 (EagleServices)", "Accept": "image/*"})
    try:
        with opener.open(req, timeout=10) as r:
            data = r.read(6 * 1024 * 1024 + 1)
    except ApiError:
        raise
    except Exception:
        raise ApiError("Impossible de télécharger l'image depuis ce lien (site inaccessible ou image protégée)", 422, "validation", {"photo_link": "Téléchargement impossible"})
    return save_image_bytes(data)


@bp.post("/api/parts/<int:pid>/photo-url")
@need("parts.write")
def part_photo_from_url(pid):
    if not D.one("SELECT id FROM parts WHERE id=? AND deleted_at IS NULL", (pid,)):
        raise ApiError("Pièce introuvable", 404)
    name = image_from_url((request.get_json(silent=True) or {}).get("url"))
    D.ex("UPDATE parts SET photo=? WHERE id=?", (name, pid))
    audit("part_photo", "parts", pid)
    return {"file": name, "url": file_url(name)}


PART_QUICK = {"oem_ref": F(req=True, max=40), "name": F(req=True, max=160), "category": F(max=40), "part_brand": F(max=60),
              "stock_item_id": F("int"), "notes": F(max=500), "scope": F(choices=["vin", "code", "model"]),
              "brand": F(max=60), "model": F(max=80), "model_code": F(max=20), "engine_code": F(max=20), "vin": F(max=24),
              "year_from": F("int", min=1950), "year_to": F("int", min=1950), "position": F(max=80), "qty": F("float", min=0),
              "photo": F(max=80), "photo_link": F(max=600)}


@bp.post("/api/parts/quick")
@need("parts.write")
def parts_quick():
    """Ajoute au catalogue une référence trouvée (catalogue constructeur) avec sa compatibilité pour ce véhicule."""
    d = clean(request.get_json(silent=True), PART_QUICK)
    ref = _code(d["oem_ref"]).upper()
    part = D.one("SELECT * FROM parts WHERE deleted_at IS NULL AND UPPER(REPLACE(oem_ref,' ',''))=?", (ref.replace(" ", ""),))
    photo = d.get("photo") or (image_from_url(d["photo_link"]) if d.get("photo_link") else None)
    created = False
    if not part:
        pid = D.ex("INSERT INTO parts(oem_ref,name,category,part_brand,stock_item_id,notes,photo,created_by) VALUES(?,?,?,?,?,?,?,?)",
                   (ref, d["name"], d.get("category"), d.get("part_brand") or d.get("brand"), d.get("stock_item_id"), d.get("notes"), photo, g.user["id"]))
        created = True
    else:
        pid = part["id"]
        if photo and not part["photo"]:
            D.ex("UPDATE parts SET photo=? WHERE id=?", (photo, pid))
    scope = d.get("scope") or ("vin" if d.get("vin") and len(_norm(d["vin"])) == 17 else "code" if d.get("model_code") else "model")
    fit = dict(brand=d.get("brand"), model=d.get("model"), year_from=d.get("year_from"), year_to=d.get("year_to"),
               position=d.get("position"), qty=d.get("qty"), source="catalogue")
    if scope == "vin":
        fit["vin_prefix"] = _norm(d.get("vin"))[:8]
    if scope in ("vin", "code"):
        fit["model_code"], fit["engine_code"] = d.get("model_code"), d.get("engine_code")
    fit = _fit_clean({k: v for k, v in fit.items() if v not in (None, "")})
    dup = D.one("""SELECT id FROM part_fitments WHERE part_id=? AND COALESCE(vin_prefix,'')=? AND COALESCE(model_code,'')=?
                   AND COALESCE(engine_code,'')=? AND COALESCE(model,'')=?""",
                (pid, fit.get("vin_prefix") or "", fit.get("model_code") or "", fit.get("engine_code") or "", fit.get("model") or ""))
    if not dup:
        cols = list(fit) + ["part_id", "created_by"]
        D.ex(f"INSERT INTO part_fitments({','.join(cols)}) VALUES({','.join('?' * len(cols))})", [*fit.values(), pid, g.user["id"]])
    audit("part_quick_added", "parts", pid, {"ref": ref, "scope": scope, "created": created})
    return {"id": pid, "created": created, "fitment_added": not dup}, 201


@bp.get("/api/parts/search")
@need("parts.read")
def parts_search():
    args = request.args
    p, decoded = vehicle_profile(args)
    if not any(p.get(k) for k in ("brand", "model", "model_code", "engine_code", "vin")):
        raise ApiError("Saisissez un VIN / numéro de châssis ou choisissez un véhicule.", 422, "validation", {"vin": "Requis"})
    results = search_parts(p, args.get("category") or None, (args.get("q") or "").strip() or None)
    hist = fleet_history(p, p.get("vehicle_id"))
    linked = {r["stock_item_id"] for r in results if r.get("stock_item_id")}
    for h in hist:
        h["in_catalog"] = h["stock_item_id"] in linked
    audit("parts_search", "parts", None, {k: p[k] for k in ("vin", "model_code", "engine_code") if p.get(k)})
    counts = {lv: sum(1 for r in results if r["level"] == lv) for lv in LEVELS}
    return {"profile": p, "decoded": decoded, "results": results, "counts": counts, "history": hist, "external": external_links(p)}


@bp.post("/api/parts/<int:pid>/confirm")
@need_any("parts.write", "workorders.progress", "diagnostics.write")
def part_confirm(pid):
    """« Cette pièce a été montée sur ce véhicule » : renforce ou crée la compatibilité correspondante."""
    _row(RES["parts"], pid)
    d = clean(request.get_json(silent=True), {"vehicle_id": F("id", req=True), "exact_vin": F("bool", default=False)})
    v = D.one("SELECT * FROM vehicles WHERE id=? AND deleted_at IS NULL", (d["vehicle_id"],))
    if not v:
        raise ApiError("Véhicule introuvable", 404)
    mc, ec = _norm(v["model_code"]) or None, _code(v["engine_code"])
    vin = T._clean_vin(v["vin"]) if v["vin"] else ""
    vp = vin[:8] if d.get("exact_vin") and len(vin) == 17 else None
    cur = D.one("""SELECT id FROM part_fitments WHERE part_id=? AND source='atelier' AND COALESCE(vin_prefix,'')=COALESCE(?, '')
                   AND COALESCE(model_code,'')=COALESCE(?,'') AND COALESCE(engine_code,'')=COALESCE(?,'')
                   AND LOWER(COALESCE(brand,''))=LOWER(?) AND LOWER(COALESCE(model,''))=LOWER(?)""", (pid, vp, mc, ec, v["brand"] or "", v["model"] or ""))
    if cur:
        D.ex("UPDATE part_fitments SET confirmed_count=confirmed_count+1, last_vehicle_id=? WHERE id=?", (v["id"], cur["id"]))
        fid = cur["id"]
    else:
        fid = D.ex("""INSERT INTO part_fitments(part_id,brand,model,model_code,engine_code,year_from,year_to,vin_prefix,source,confirmed_count,last_vehicle_id,created_by,notes)
                      VALUES(?,?,?,?,?,?,?,?,'atelier',1,?,?,?)""",
                   (pid, v["brand"], v["model"], mc, ec, v["year"], v["year"], vp, v["id"], g.user["id"], f"Confirmé sur {v['plate']}"))
    audit("fitment_confirmed", "parts", pid, {"vehicle": v["plate"], "fitment": fid})
    return {"ok": True, "fitment_id": fid}


IMPORT_COLS = ["reference", "designation", "categorie", "marque_piece", "marque_vehicule", "modele", "code_modele", "code_moteur",
               "annee_debut", "annee_fin", "prefixe_vin", "position", "equivalences", "sku_stock", "image_url"]


@bp.post("/api/parts/import")
@need("parts.write")
def parts_import():
    """Import CSV (séparateur ; ou ,) : une ligne = une pièce + une compatibilité. Les équivalences : « Denso:123|Bosch:456 »."""
    body = request.get_json(silent=True) or {}
    text = body.get("csv") or ""
    if len(text) > 3_000_000:
        raise ApiError("Fichier trop volumineux (3 Mo maximum)", 413)
    lines = text.lstrip("﻿").splitlines()
    if len(lines) < 2:
        raise ApiError("Le fichier doit contenir un en-tête et au moins une ligne.", 422)
    delim = ";" if lines[0].count(";") >= lines[0].count(",") else ","
    rows = list(csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delim))
    norm = lambda k: re.sub(r"[^a-z_]", "", (k or "").strip().lower().replace(" ", "_").replace("é", "e").replace("è", "e").replace("°", ""))  # noqa: E731
    created = updated = fits = photos = downloads = 0
    t0 = time.monotonic()
    errors = []
    for n, raw in enumerate(rows, start=2):
        r = {norm(k): (v or "").strip() for k, v in raw.items() if k}
        ref, name = (r.get("reference") or "").upper(), r.get("designation")
        if not ref or not name:
            errors.append(f"Ligne {n} : référence et désignation obligatoires")
            continue
        try:
            yf = int(r["annee_debut"]) if r.get("annee_debut") else None
            yt = int(r["annee_fin"]) if r.get("annee_fin") else None
        except ValueError:
            errors.append(f"Ligne {n} : année invalide")
            continue
        sid = None
        if r.get("sku_stock"):
            s = D.one("SELECT id FROM stock_items WHERE sku=? AND deleted_at IS NULL", (r["sku_stock"],))
            sid = s["id"] if s else None
            if not s:
                errors.append(f"Ligne {n} : SKU {r['sku_stock']} introuvable (pièce importée sans lien stock)")
        cur = D.one("SELECT id FROM parts WHERE oem_ref=? AND deleted_at IS NULL", (ref,))
        if cur:
            pid = cur["id"]
            D.ex("UPDATE parts SET name=?, category=COALESCE(?,category), part_brand=COALESCE(?,part_brand), stock_item_id=COALESCE(?,stock_item_id) WHERE id=?",
                 (name[:160], r.get("categorie") or None, r.get("marque_piece") or None, sid, pid))
            updated += 1
        else:
            pid = D.ex("INSERT INTO parts(oem_ref,name,category,part_brand,stock_item_id,created_by) VALUES(?,?,?,?,?,?)",
                       (ref[:60], name[:160], r.get("categorie") or None, r.get("marque_piece") or None, sid, g.user["id"]))
            created += 1
        fit = dict(brand=r.get("marque_vehicule") or None, model=r.get("modele") or None, model_code=_norm(r.get("code_modele")) or None,
                   engine_code=_code(r.get("code_moteur")), year_from=yf, year_to=yt, vin_prefix=_norm(r.get("prefixe_vin")) or None,
                   position=r.get("position") or None)
        if any(fit.values()):
            dup = D.one("""SELECT id FROM part_fitments WHERE part_id=? AND COALESCE(brand,'')=COALESCE(?,'') AND COALESCE(model,'')=COALESCE(?,'')
                           AND COALESCE(model_code,'')=COALESCE(?,'') AND COALESCE(engine_code,'')=COALESCE(?,'') AND COALESCE(vin_prefix,'')=COALESCE(?,'')""",
                        (pid, fit["brand"], fit["model"], fit["model_code"], fit["engine_code"], fit["vin_prefix"]))
            if not dup:
                D.ex(f"INSERT INTO part_fitments(part_id,{','.join(fit)},source,created_by) VALUES(?,{','.join('?' * len(fit))},'import',?)", (pid, *fit.values(), g.user["id"]))
                fits += 1
        img = r.get("image_url") or r.get("photo_url") or r.get("image") or r.get("photo")
        if img and img.lower().startswith(("http://", "https://")):
            if downloads >= 15 or time.monotonic() - t0 > 35:
                errors.append(f"Ligne {n} : image non téléchargée (limite de 15 images par import — relancez l'import pour la suite)")
            elif not D.val("SELECT photo FROM parts WHERE id=?", (pid,)):
                downloads += 1
                try:
                    D.ex("UPDATE parts SET photo=? WHERE id=?", (image_from_url(img), pid))
                    photos += 1
                except ApiError as e:
                    errors.append(f"Ligne {n} : image — {e.message if hasattr(e, 'message') else e}")
        for eq in filter(None, re.split(r"[|]", r.get("equivalences") or "")):
            mk, _, rf = eq.partition(":")
            if rf.strip() and not D.one("SELECT id FROM part_crossrefs WHERE part_id=? AND ref=?", (pid, rf.strip().upper())):
                D.ex("INSERT INTO part_crossrefs(part_id,maker,ref) VALUES(?,?,?)", (pid, mk.strip()[:60] or "Équivalent", rf.strip().upper()[:60]))
    audit("parts_import", "parts", None, {"created": created, "updated": updated, "fitments": fits, "errors": len(errors)})
    return {"created": created, "updated": updated, "fitments": fits, "photos": photos, "errors": errors[:50], "columns": IMPORT_COLS}


# --------------------------------------------------------------------------- #
#  Diagnostic avancé
# --------------------------------------------------------------------------- #
@bp.get("/api/diag/catalog")
@need_any("diagnostics.read", "diagnostics.write")
def diag_catalog():
    return T.catalog()


@bp.get("/api/dtc")
@need_any("diagnostics.read", "parts.read")
def dtc_list():
    term = (request.args.get("q") or "").strip().upper()
    items = [dict(v, causes=[T.CAUSES[c]["label"] for c in v["causes"]]) for v in T.DTC.values()
             if not term or term in v["code"] or term.lower() in v["description"].lower()]
    items.sort(key=lambda x: x["code"])
    extra = None
    if term and T.DTC_RE.match(term) and term not in T.DTC:
        extra = T.lookup_dtc(term)
    system = request.args.get("system")
    if system:
        items = [i for i in items if i["system"] == system]
    return {"items": items[:300], "total": len(items), "decoded": extra, "systems": T.SYSTEMS}


@bp.get("/api/dtc/<code>")
@need_any("diagnostics.read", "parts.read")
def dtc_get(code):
    info = T.lookup_dtc(code)
    if not info:
        raise ApiError("Format de code invalide (ex. P0301, U0100)", 422)
    return dict(info, cause_details=[dict(id=c, **T.CAUSES[c]) for c in info["causes"]])


ADV_SPEC = {"symptoms": None, "codes": None, "measures": None, "checks": None}


def _adv_inputs(body):
    sym = [s for s in (body.get("symptoms") or []) if s in T.SYMPTOMS][:40]
    codes = []
    for c in body.get("codes") or []:
        c = (c.get("code") if isinstance(c, dict) else c) or ""
        c = c.strip().upper()
        if T.DTC_RE.match(c) and c not in codes:
            codes.append(c)
    meas = {k: str(v)[:60] for k, v in (body.get("measures") or {}).items() if k in T.MEASURES and str(v).strip()}
    chk = {s: {i: st for i, st in (v or {}).items() if st in ("ok", "warn", "fail")} for s, v in (body.get("checks") or {}).items() if s in T.CHECKS}
    return sym, codes[:40], meas, chk


def _history_codes(vehicle_id, exclude=None):
    if not vehicle_id:
        return [], []
    since = (date.today() - timedelta(days=365)).isoformat()
    rows = D.q("""SELECT dc.code, d.number, d.diag_date FROM diagnostic_codes dc JOIN diagnostics d ON d.id=dc.diagnostic_id
                  WHERE d.vehicle_id=? AND d.deleted_at IS NULL AND d.diag_date>=? AND d.id <> ? ORDER BY d.diag_date DESC""", (vehicle_id, since, exclude or -1))
    prev = D.q("""SELECT id, number, diag_date, health_score, urgency FROM diagnostics WHERE vehicle_id=? AND deleted_at IS NULL AND id <> ?
                  ORDER BY diag_date DESC, id DESC LIMIT 5""", (vehicle_id, exclude or -1))
    return rows, prev


def run_analysis(body, exclude=None):
    sym, codes, meas, chk = _adv_inputs(body)
    hist_rows, prev = _history_codes(body.get("vehicle_id"), exclude)
    res = T.analyze(sym, codes, meas, chk, history_codes={r["code"] for r in hist_rows})
    for c in res["codes"]:
        seen = [r for r in hist_rows if r["code"] == c["code"]]
        if seen:
            c["recurrent"] = True
            c["seen"] = [f"{r['number']} ({fmt_date(r['diag_date'])})" for r in seen[:3]]
    res["previous"] = prev
    res["inputs"] = dict(symptoms=sym, codes=codes, measures=meas, checks=chk)
    res["parts"] = []
    if body.get("vehicle_id") and can("parts.read") and res["part_categories"]:
        p, _ = vehicle_profile({"vehicle_id": body["vehicle_id"]})
        if any(p.get(k) for k in ("brand", "model", "model_code", "engine_code")):
            res["parts"] = [dict(id=r["id"], oem_ref=r["oem_ref"], name=r["name"], category=r["category"], level=r["level"], level_label=r["level_label"],
                                 stock_item_id=r["stock_item_id"], stock_qty=r["stock_qty"], sale_price=r["sale_price"], in_stock=r["in_stock"])
                            for r in search_parts(p, categories=res["part_categories"], limit=12) if r["level"] != "universelle" or r["in_stock"]]
    return res


@bp.post("/api/diag/analyze")
@need_any("diagnostics.read", "diagnostics.write")
def diag_analyze():
    return run_analysis(request.get_json(silent=True) or {})


def _summaries(res, data):
    def lines(items):
        return "\n".join(items)
    if not data.get("reported_problems") and res["symptoms"]:
        data["reported_problems"] = lines(f"• {s['label']}" for s in res["symptoms"])[:2000]
    bad = [f"• {m['label']} : {m['text']}" for m in res["measures"] if m["status"] != "ok"]
    bad += [f"• {c['label']} : {'défaillant' if c['status'] == 'fail' else 'à surveiller'}" for c in res["checks"] if c["status"] != "ok"]
    if not data.get("anomalies") and bad:
        data["anomalies"] = lines(bad)[:2000]
    if not data.get("obd_results") and res["codes"]:
        data["obd_results"] = lines(f"{c['code']} — {c['description']}" + (" (récurrent)" if c.get("recurrent") else "") for c in res["codes"])[:2000]
    if not data.get("recommended_solutions") and res["causes"]:
        rec = [f"{i + 1}. {c['label']} ({c['confidence']} %) — {c['checks'][0]}" for i, c in enumerate(res["causes"][:4])]
        data["recommended_solutions"] = (res["urgency_label"] + "\n" + lines(rec))[:2000]
    return data


def _selected_parts(raw):
    out = []
    for it in (raw or [])[:30]:
        d = clean(it, {"part_id": F("id"), "stock_item_id": F("id"), "description": F(req=True, max=240), "qty": F("float", min=0.01, default=1),
                       "unit_price": F("float", min=0, default=0)})
        out.append(d)
    return out


def _save_advanced(did, res, body):
    adv = dict(inputs=res["inputs"], analysis={k: res[k] for k in ("codes", "symptoms", "measures", "checks", "causes", "systems", "health", "urgency",
                                                                    "urgency_label", "critical", "actions", "part_categories")},
               parts=_selected_parts(body.get("selected_parts")), version=1)
    D.ex("UPDATE diagnostics SET advanced=?, health_score=?, urgency=? WHERE id=?",
         (json.dumps(adv, ensure_ascii=False), res["health"], res["urgency"], did))
    D.ex("DELETE FROM diagnostic_codes WHERE diagnostic_id=?", (did,))
    for c in res["codes"]:
        D.ex("INSERT INTO diagnostic_codes(diagnostic_id,code,description,severity) VALUES(?,?,?,?)", (did, c["code"], c["description"][:250], c["severity"]))


@bp.post("/api/diagnostics/advanced")
@need("diagnostics.write")
def diag_adv_create():
    from .api_work import DIAG_SPEC, _check_vehicle
    body = request.get_json(silent=True) or {}
    data = clean(body, DIAG_SPEC)
    _check_vehicle(data)
    res = run_analysis(dict(body, vehicle_id=data["vehicle_id"]))
    if not (res["inputs"]["symptoms"] or res["inputs"]["codes"] or res["inputs"]["measures"] or res["inputs"]["checks"]):
        raise ApiError("Saisissez au moins un symptôme, un code défaut, une mesure ou un contrôle.", 422)
    _summaries(res, data)
    data.update(number=D.next_number("DIA"), created_by=g.user["id"])
    did = D.ex(f"INSERT INTO diagnostics({','.join(data)}) VALUES({','.join('?' * len(data))})", list(data.values()))
    _save_advanced(did, res, body)
    D.ex("INSERT INTO receipts(number,diagnostic_id,issue_date,fee,created_by) VALUES(?,?,?,?,?)",
         (D.next_number("REC"), did, data["diag_date"], data["fee"], g.user["id"]))
    if data.get("mileage"):
        D.ex("UPDATE vehicles SET mileage=? WHERE id=? AND COALESCE(mileage,0)<?", (data["mileage"], data["vehicle_id"], data["mileage"]))
    audit("create", "diagnostics", did, {"number": data["number"], "advanced": True, "health": res["health"], "urgency": res["urgency"]})
    return _row_full(RES["diagnostics"], did), 201


@bp.put("/api/diagnostics/<int:did>/advanced")
@need("diagnostics.write")
def diag_adv_update(did):
    from .api_work import DIAG_SPEC
    cur = _row(RES["diagnostics"], did)
    body = request.get_json(silent=True) or {}
    data = clean(body, DIAG_SPEC, partial=True)
    data.pop("client_id", None), data.pop("vehicle_id", None)
    if cur["receipt_paid"] and "fee" in data and data["fee"] != cur["fee"]:
        raise ApiError("Le reçu est déjà encaissé : les frais ne peuvent plus changer.", 409)
    res = run_analysis(dict(body, vehicle_id=cur["vehicle_id"]), exclude=did)
    for k in ("reported_problems", "anomalies", "obd_results", "recommended_solutions"):
        if body.get("regenerate"):
            data[k] = None
    _summaries(res, data)
    if data:
        D.ex(f"UPDATE diagnostics SET {','.join(c + '=?' for c in data)} WHERE id=?", (*data.values(), did))
        if "fee" in data:
            D.ex("UPDATE receipts SET fee=? WHERE diagnostic_id=?", (data["fee"], did))
    _save_advanced(did, res, body)
    audit("update", "diagnostics", did, {"advanced": True, "health": res["health"]})
    return _row_full(RES["diagnostics"], did)


for _r in (RES["vmodels"], RES["parts"]):
    register(_r)
