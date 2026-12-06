"""Gestion du garage : ordres de travail, diagnostics + reçus, bons de cause,
fiches d'entretien, rappels, étiquettes."""
import json
import re
from datetime import datetime
from urllib.parse import quote

from flask import Blueprint, g, request

from . import db as D
from .api_crud import RES, Res, _row, _row_full, register, due_status
from .security import audit, can, need, need_any
from .util import (ApiError, F, add_months, clean, file_url, fmt_date, money, save_upload, today)

bp = Blueprint("work", __name__)

STATUSES = ["receptionne", "diagnostic", "reparation", "attente_pieces", "termine", "livre"]
STATUS_LABELS = {"receptionne": "Réceptionné", "diagnostic": "En diagnostic", "reparation": "En réparation",
                 "attente_pieces": "En attente de pièces", "termine": "Terminé", "livre": "Livré"}


def _ts():
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


# --------------------------------------------------------------------------- #
#  Ordres de travail
# --------------------------------------------------------------------------- #
def wo_scope(u):
    if "workorders.read" in u["perms"]:
        return "1=1", []
    if "workorders.read_own" in u["perms"]:
        return "t.mechanic_id = ?", [u["employee_id"] or -1]
    return "1=0", []


WO_SQL = """SELECT t.*, c.name client_name, c.phone client_phone, v.plate, v.brand, v.model, v.mileage vehicle_mileage,
  e.full_name mechanic_name,
  COALESCE((SELECT SUM(p.qty*p.unit_price) FROM work_order_parts p WHERE p.work_order_id=t.id),0) parts_total,
  t.labor_cost + COALESCE((SELECT SUM(p.qty*p.unit_price) FROM work_order_parts p WHERE p.work_order_id=t.id),0) total
  FROM work_orders t JOIN clients c ON c.id=t.client_id JOIN vehicles v ON v.id=t.vehicle_id
  LEFT JOIN employees e ON e.id=t.mechanic_id"""


def wo_enrich(row):
    row["status_label"] = STATUS_LABELS.get(row["status"], row["status"])
    if not can("invoices.read") and not can("finance.view") and not can("workorders.write"):
        for k in ("labor_cost", "parts_total", "total"):
            row.pop(k, None)


def wo_detail(row):
    wid = row["id"]
    row["parts"] = D.q("""SELECT p.*, p.qty*p.unit_price total FROM work_order_parts p WHERE work_order_id=? ORDER BY id""", (wid,))
    row["photos"] = [dict(p, url=file_url(p["file"])) for p in D.q("SELECT * FROM work_order_photos WHERE work_order_id=? ORDER BY id", (wid,))]
    row["history"] = D.q("""SELECT i.*, u.full_name user_name FROM interventions i LEFT JOIN users u ON u.id=i.user_id
                            WHERE i.work_order_id=? ORDER BY i.id DESC""", (wid,))
    row["diagnostics"] = D.q("SELECT id, number, diag_date FROM diagnostics WHERE work_order_id=? AND deleted_at IS NULL", (wid,))
    row["causes"] = D.q("SELECT id, number, status FROM repair_causes WHERE work_order_id=? AND deleted_at IS NULL", (wid,))
    if can("proformas.read"):
        row["proformas"] = D.q("SELECT id, number, status, total FROM proformas WHERE work_order_id=? AND deleted_at IS NULL", (wid,))
    if can("invoices.read"):
        row["invoices"] = D.q("SELECT id, number, status, total FROM invoices WHERE work_order_id=? AND deleted_at IS NULL", (wid,))
    row["signatures"] = [dict(s, url=file_url(s["file"])) for s in D.q("SELECT * FROM signatures WHERE doc_type='workorder' AND doc_id=?", (wid,))]


Res("workorders", "work_orders", "workorders", {}, WO_SQL,
    search=["t.number", "v.plate", "c.name", "t.reported_problem", "v.brand", "v.model"], order="t.id DESC",
    filters={"status": "t.status = {}", "mechanic_id": "t.mechanic_id = {}", "vehicle_id": "t.vehicle_id = {}",
             "client_id": "t.client_id = {}"},
    sorts={"number": "t.id", "due": "t.due_date", "status": "t.status"}, scope=wo_scope, enrich=wo_enrich, detail=wo_detail,
    perm_read=["workorders.read", "workorders.read_own"], label="Ordre de travail", no_write=True, title="Interventions",
    export=[("N°", "number"), ("Client", "client_name"), ("Véhicule", "plate"), ("Marque", "brand"),
            ("Mécanicien", "mechanic_name"), ("Statut", "status_label"), ("Reçu le", "received_at"),
            ("Échéance", "due_date"), ("Main-d'œuvre", "labor_cost"), ("Pièces", "parts_total"), ("Total", "total")])

WO_SPEC = {"client_id": F("id", req=True), "vehicle_id": F("id", req=True), "mechanic_id": F("id"),
           "priority": F(choices=["basse", "normale", "haute", "urgente"], default="normale"),
           "reported_problem": F(max=2000), "planned_work": F(max=2000), "labor_cost": F("float", min=0, default=0),
           "due_date": F("date"), "received_at": F("date", default=today()), "mileage_in": F("int", min=0),
           "notes": F(max=1500)}


def _parts(raw):
    out = []
    for p in raw or []:
        d = clean(p, {"stock_item_id": F("id"), "description": F(req=True, max=200), "qty": F("float", req=True, min=0.0001, default=1),
                      "unit_price": F("float", min=0, default=0)})
        out.append(d)
    return out


def _log(wid, desc, status=None):
    D.ex("INSERT INTO interventions(work_order_id,entry_date,status,description,user_id) VALUES(?,?,?,?,?)",
         (wid, _ts(), status, desc, g.user["id"]))


def _check_vehicle(data):
    if "vehicle_id" in data and "client_id" in data:
        v = D.one("SELECT client_id FROM vehicles WHERE id=? AND deleted_at IS NULL", (data["vehicle_id"],))
        if not v or v["client_id"] != data["client_id"]:
            raise ApiError("Ce véhicule n'appartient pas à ce client", 422, "validation", {"vehicle_id": "Véhicule incompatible avec le client"})


@bp.post("/api/workorders")
@need("workorders.write")
def wo_create():
    body = request.get_json(silent=True) or {}
    data = clean(body, WO_SPEC)
    _check_vehicle(data)
    parts = _parts(body.get("parts"))
    data.update(number=D.next_number("OT"), status="receptionne", created_by=g.user["id"])
    wid = D.ex(f"INSERT INTO work_orders({','.join(data)}) VALUES({','.join('?' * len(data))})", list(data.values()))
    for p in parts:
        D.ex("INSERT INTO work_order_parts(work_order_id,stock_item_id,description,qty,unit_price) VALUES(?,?,?,?,?)",
             (wid, p.get("stock_item_id"), p["description"], p["qty"], p["unit_price"]))
    D.ex("INSERT INTO vehicle_visits(vehicle_id,visit_date,mileage,reason,work_order_id,created_by) VALUES(?,?,?,?,?,?)",
         (data["vehicle_id"], data["received_at"], data.get("mileage_in"), "Réception — " + data["number"], wid, g.user["id"]))
    if data.get("mileage_in"):
        D.ex("UPDATE vehicles SET mileage=? WHERE id=? AND COALESCE(mileage,0)<?", (data["mileage_in"], data["vehicle_id"], data["mileage_in"]))
    _log(wid, "Véhicule réceptionné au garage", "receptionne")
    audit("create", "work_orders", wid, {"number": data["number"]})
    return _row_full(RES["workorders"], wid), 201


@bp.put("/api/workorders/<int:wid>")
@need("workorders.write")
def wo_update(wid):
    _row(RES["workorders"], wid)
    body = request.get_json(silent=True) or {}
    data = clean(body, WO_SPEC, partial=True)
    if "vehicle_id" in data or "client_id" in data:
        cur = D.one("SELECT client_id, vehicle_id FROM work_orders WHERE id=?", (wid,))
        _check_vehicle({"client_id": data.get("client_id", cur["client_id"]), "vehicle_id": data.get("vehicle_id", cur["vehicle_id"])})
    if data:
        data["updated_at"] = _ts()
        D.ex(f"UPDATE work_orders SET {','.join(c + '=?' for c in data)} WHERE id=?", (*data.values(), wid))
    if "parts" in body:
        D.ex("DELETE FROM work_order_parts WHERE work_order_id=?", (wid,))
        for p in _parts(body["parts"]):
            D.ex("INSERT INTO work_order_parts(work_order_id,stock_item_id,description,qty,unit_price) VALUES(?,?,?,?,?)",
                 (wid, p.get("stock_item_id"), p["description"], p["qty"], p["unit_price"]))
    audit("update", "work_orders", wid, data)
    return _row_full(RES["workorders"], wid)


@bp.post("/api/workorders/<int:wid>/status")
@need_any("workorders.write", "workorders.progress")
def wo_status(wid):
    wo = _row(RES["workorders"], wid)
    d = clean(request.get_json(silent=True), {"status": F(req=True, choices=STATUSES), "note": F(max=500)})
    if not can("workorders.write"):
        if wo["mechanic_id"] != g.user["employee_id"]:
            raise ApiError("Cette intervention ne vous est pas attribuée", 403, "forbidden")
        if d["status"] == "livre":
            raise ApiError("La livraison est confirmée par la réception", 403, "forbidden")
    sets, args = ["status=?", "updated_at=?"], [d["status"], _ts()]
    if d["status"] == "termine" and not wo["finished_at"]:
        sets.append("finished_at=?"), args.append(today())
    if d["status"] == "livre":
        sets.append("delivered_at=?"), args.append(today())
        if not wo["finished_at"]:
            sets.append("finished_at=?"), args.append(today())
    D.ex(f"UPDATE work_orders SET {','.join(sets)} WHERE id=?", (*args, wid))
    _log(wid, d.get("note") or f"Statut : {STATUS_LABELS[d['status']]}", d["status"])
    audit("status_changed", "work_orders", wid, {"from": wo["status"], "to": d["status"]})
    return _row_full(RES["workorders"], wid)


@bp.post("/api/workorders/<int:wid>/progress")
@need_any("workorders.write", "workorders.progress")
def wo_progress(wid):
    wo = _row(RES["workorders"], wid)
    if not can("workorders.write") and wo["mechanic_id"] != g.user["employee_id"]:
        raise ApiError("Cette intervention ne vous est pas attribuée", 403, "forbidden")
    d = clean(request.get_json(silent=True), {"description": F(req=True, max=800)})
    _log(wid, d["description"], wo["status"])
    return _row_full(RES["workorders"], wid)


@bp.post("/api/workorders/<int:wid>/photos")
@need_any("workorders.write", "workorders.progress")
def wo_photo(wid):
    wo = _row(RES["workorders"], wid)
    if not can("workorders.write") and wo["mechanic_id"] != g.user["employee_id"]:
        raise ApiError("Cette intervention ne vous est pas attribuée", 403, "forbidden")
    kind = request.form.get("kind", "avant")
    if kind not in ("avant", "apres"):
        raise ApiError("Type de photo invalide")
    name = save_upload(request.files.get("file"))
    D.ex("INSERT INTO work_order_photos(work_order_id,kind,file,caption) VALUES(?,?,?,?)", (wid, kind, name, (request.form.get("caption") or "")[:120] or None))
    _log(wid, f"Photo « {kind} » ajoutée")
    return _row_full(RES["workorders"], wid), 201


@bp.delete("/api/workorders/<int:wid>/photos/<int:pid>")
@need("workorders.write")
def wo_photo_del(wid, pid):
    D.ex("DELETE FROM work_order_photos WHERE id=? AND work_order_id=?", (pid, wid))
    return {"ok": True}


@bp.delete("/api/workorders/<int:wid>")
@need("workorders.delete")
def wo_delete(wid):
    _row(RES["workorders"], wid)
    if D.val("SELECT count(*) FROM invoices WHERE work_order_id=? AND deleted_at IS NULL", (wid,), 0):
        raise ApiError("Cet ordre est lié à une facture : suppression impossible.", 409)
    D.ex("UPDATE work_orders SET deleted_at=? WHERE id=?", (_ts(), wid))
    audit("delete", "work_orders", wid)
    return {"ok": True}


@bp.get("/api/workorders-board")
@need_any("workorders.read", "workorders.read_own")
def wo_board():
    """Tableau d'avancement (kanban) : ordres non livrés + 10 derniers livrés."""
    r = RES["workorders"]
    sc, a = wo_scope(g.user)
    rows = D.q(f"{r.sql} WHERE t.deleted_at IS NULL AND {sc} AND (t.status!='livre' OR t.delivered_at>=date('now','-14 day')) ORDER BY t.id DESC", a)
    for x in rows:
        wo_enrich(x)
    return {"items": rows, "statuses": [{"code": s, "label": STATUS_LABELS[s]} for s in STATUSES]}


# --------------------------------------------------------------------------- #
#  Diagnostics + reçus
# --------------------------------------------------------------------------- #
DIAG_SQL = """SELECT t.*, c.name client_name, c.phone client_phone, v.plate, v.brand, v.model, e.full_name technician_name,
  r.id receipt_id, r.number receipt_number, r.paid receipt_paid, r.payment_method receipt_method, r.invoice_id receipt_invoice_id
  FROM diagnostics t JOIN clients c ON c.id=t.client_id JOIN vehicles v ON v.id=t.vehicle_id
  LEFT JOIN employees e ON e.id=t.technician_id LEFT JOIN receipts r ON r.diagnostic_id=t.id"""

DIAG_SPEC = {"client_id": F("id", req=True), "vehicle_id": F("id", req=True), "work_order_id": F("id"),
             "diag_date": F("date", req=True, default=today()), "mileage": F("int", min=0), "reported_problems": F(max=2000),
             "anomalies": F(max=2000), "obd_results": F(max=2000), "recommended_solutions": F(max=2000),
             "fee": F("float", min=0, default=0), "technician_id": F("id")}


def _diag_detail(row):
    try:
        row["advanced"] = json.loads(row["advanced"]) if row.get("advanced") else None
    except ValueError:
        row["advanced"] = None
    row["codes"] = D.q("SELECT code, description, severity FROM diagnostic_codes WHERE diagnostic_id=? ORDER BY id", (row["id"],))
    row["signatures"] = [dict(s, url=file_url(s["file"])) for s in D.q("SELECT * FROM signatures WHERE doc_type='diagnostic' AND doc_id=?", (row["id"],))]
    row["causes"] = D.q("SELECT id, number, status FROM repair_causes WHERE diagnostic_id=? AND deleted_at IS NULL", (row["id"],))


Res("diagnostics", "diagnostics", "diagnostics", {}, DIAG_SQL,
    search=["t.number", "v.plate", "c.name", "r.number", "t.anomalies"], order="t.id DESC", detail=_diag_detail,
    filters={"vehicle_id": "t.vehicle_id = {}"}, no_write=True, label="Diagnostic", title="Reçus de diagnostic",
    export=[("N° diagnostic", "number"), ("N° reçu", "receipt_number"), ("Date", "diag_date"), ("Client", "client_name"),
            ("Véhicule", "plate"), ("Frais", "fee"), ("Technicien", "technician_name")])


def _codes(raw):
    out = []
    for c in raw or []:
        if not (c.get("code") or "").strip():
            continue
        out.append(clean(c, {"code": F(req=True, max=20), "description": F(max=250),
                             "severity": F(choices=["faible", "moyenne", "élevée"], default="moyenne")}))
    return out


@bp.post("/api/diagnostics")
@need("diagnostics.write")
def diag_create():
    body = request.get_json(silent=True) or {}
    data = clean(body, DIAG_SPEC)
    _check_vehicle(data)
    codes = _codes(body.get("codes"))
    data.update(number=D.next_number("DIA"), created_by=g.user["id"])
    did = D.ex(f"INSERT INTO diagnostics({','.join(data)}) VALUES({','.join('?' * len(data))})", list(data.values()))
    for c in codes:
        D.ex("INSERT INTO diagnostic_codes(diagnostic_id,code,description,severity) VALUES(?,?,?,?)", (did, c["code"].upper(), c.get("description"), c["severity"]))
    D.ex("INSERT INTO receipts(number,diagnostic_id,issue_date,fee,created_by) VALUES(?,?,?,?,?)",
         (D.next_number("REC"), did, data["diag_date"], data["fee"], g.user["id"]))
    if data.get("mileage"):
        D.ex("UPDATE vehicles SET mileage=? WHERE id=? AND COALESCE(mileage,0)<?", (data["mileage"], data["vehicle_id"], data["mileage"]))
    audit("create", "diagnostics", did, {"number": data["number"]})
    return _row_full(RES["diagnostics"], did), 201


@bp.put("/api/diagnostics/<int:did>")
@need("diagnostics.write")
def diag_update(did):
    cur = _row(RES["diagnostics"], did)
    body = request.get_json(silent=True) or {}
    data = clean(body, DIAG_SPEC, partial=True)
    if cur["receipt_paid"] and "fee" in data and data["fee"] != cur["fee"]:
        raise ApiError("Le reçu est déjà encaissé : les frais ne peuvent plus changer.", 409)
    if data:
        D.ex(f"UPDATE diagnostics SET {','.join(c + '=?' for c in data)} WHERE id=?", (*data.values(), did))
        if "fee" in data:
            D.ex("UPDATE receipts SET fee=? WHERE diagnostic_id=?", (data["fee"], did))
    if "codes" in body:
        D.ex("DELETE FROM diagnostic_codes WHERE diagnostic_id=?", (did,))
        for c in _codes(body["codes"]):
            D.ex("INSERT INTO diagnostic_codes(diagnostic_id,code,description,severity) VALUES(?,?,?,?)", (did, c["code"].upper(), c.get("description"), c["severity"]))
    audit("update", "diagnostics", did, data)
    return _row_full(RES["diagnostics"], did)


@bp.delete("/api/diagnostics/<int:did>")
@need("diagnostics.write")
def diag_delete(did):
    cur = _row(RES["diagnostics"], did)
    if cur["receipt_paid"]:
        raise ApiError("Le reçu de ce diagnostic est encaissé : suppression impossible.", 409)
    D.ex("DELETE FROM receipts WHERE diagnostic_id=?", (did,))
    D.ex("UPDATE diagnostics SET deleted_at=? WHERE id=?", (_ts(), did))
    audit("delete", "diagnostics", did)
    return {"ok": True}


# --------------------------------------------------------------------------- #
#  Bons de cause
# --------------------------------------------------------------------------- #
def cause_before(data, rid):
    if rid is None:
        data["number"] = D.next_number("BDC")
        data["created_by"] = g.user["id"]
        data.setdefault("opened_at", today())
    else:
        cur = D.one("SELECT validated_at FROM repair_causes WHERE id=?", (rid,))
        if cur["validated_at"]:
            raise ApiError("Ce bon est validé par le chef mécanicien : il ne peut plus être modifié.", 409)
    if data.get("confirmed_cause") and "status" not in data:
        data["status"] = "confirme"


Res("causes", "repair_causes", "causes", {
    "vehicle_id": F("id", req=True), "work_order_id": F("id"), "diagnostic_id": F("id"),
    "failure_description": F(req=True, max=2000), "probable_cause": F(max=2000), "confirmed_cause": F(max=2000),
    "technical_diagnosis": F(max=2000), "corrective_work": F(max=2000), "parts_needed": F(max=1000),
    "mechanic_id": F("id"), "opened_at": F("date", default=today()), "closed_at": F("date"),
    "status": F(choices=["ouvert", "confirme", "clos"])},
    """SELECT t.*, v.plate, v.brand, v.model, c.name client_name, e.full_name mechanic_name, w.number work_order_number,
       d.number diagnostic_number, u.full_name validated_by_name
       FROM repair_causes t JOIN vehicles v ON v.id=t.vehicle_id JOIN clients c ON c.id=v.client_id
       LEFT JOIN employees e ON e.id=t.mechanic_id LEFT JOIN work_orders w ON w.id=t.work_order_id
       LEFT JOIN diagnostics d ON d.id=t.diagnostic_id LEFT JOIN users u ON u.id=t.validated_by""",
    search=["t.number", "v.plate", "t.failure_description", "c.name"], order="t.id DESC", before=cause_before,
    filters={"status": "t.status = {}", "vehicle_id": "t.vehicle_id = {}"}, label="Bon de cause", title="Bons de cause",
    guard=lambda i: D.val("SELECT validated_at FROM repair_causes WHERE id=?", (i,)) and (_ for _ in ()).throw(
        ApiError("Bon validé : suppression impossible.", 409)),
    export=[("N°", "number"), ("Véhicule", "plate"), ("Client", "client_name"), ("Panne", "failure_description"),
            ("Cause confirmée", "confirmed_cause"), ("Statut", "status"), ("Ouvert le", "opened_at"), ("Clos le", "closed_at")])
RES["causes"].perm_read = ["causes.read"]


@bp.post("/api/causes/<int:cid>/validate")
@need("causes.validate")
def cause_validate(cid):
    c = _row(RES["causes"], cid)
    if c["validated_at"]:
        raise ApiError("Déjà validé", 409)
    if not c["confirmed_cause"] or not c["corrective_work"]:
        raise ApiError("Renseignez la cause confirmée et les travaux correctifs avant la validation.", 422)
    D.ex("UPDATE repair_causes SET validated_by=?, validated_at=?, status='clos', closed_at=COALESCE(closed_at,?) WHERE id=?",
         (g.user["id"], _ts(), today(), cid))
    audit("cause_validated", "repair_causes", cid)
    return _row(RES["causes"], cid)


@bp.post("/api/causes/<int:cid>/reopen")
@need("causes.validate")
def cause_reopen(cid):
    _row(RES["causes"], cid)
    D.ex("UPDATE repair_causes SET validated_by=NULL, validated_at=NULL, status='confirme', closed_at=NULL WHERE id=?", (cid,))
    audit("cause_reopened", "repair_causes", cid)
    return _row(RES["causes"], cid)


# --------------------------------------------------------------------------- #
#  Fiches d'entretien
# --------------------------------------------------------------------------- #
def rules():
    try:
        return json.loads(D.setting("maintenance_rules", "{}"))
    except ValueError:
        return {}


def compute_next(service_type, service_date, km):
    r = rules().get(service_type) or rules().get("Autre") or {"months": 6, "km": 5000}
    return (add_months(service_date, r["months"]) if service_date else None,
            (int(km) + int(r["km"])) if km is not None else None)


def maint_before(data, rid):
    if rid is None:
        data["number"] = D.next_number("ENT")
        data["created_by"] = g.user["id"]
    if data.get("vehicle_id"):
        v = D.one("SELECT client_id, mileage FROM vehicles WHERE id=? AND deleted_at IS NULL", (data["vehicle_id"],))
        if not v:
            raise ApiError("Véhicule introuvable", 422, "validation", {"vehicle_id": "Véhicule introuvable"})
        data["client_id"] = v["client_id"]
    cur = D.one("SELECT * FROM maintenance_records WHERE id=?", (rid,)) if rid else {}
    st = data.get("service_type") or cur.get("service_type")
    sd = data.get("service_date") or cur.get("service_date")
    km = data.get("mileage") if "mileage" in data else cur.get("mileage")
    nd, nk = compute_next(st, sd, km)
    if not data.get("next_service_date"):
        data["next_service_date"] = nd
    if not data.get("next_service_km"):
        data["next_service_km"] = nk


def maint_after(rid, data, created):
    rec = D.one("SELECT * FROM maintenance_records WHERE id=?", (rid,))
    v = D.one("SELECT last_service_date, mileage FROM vehicles WHERE id=?", (rec["vehicle_id"],))
    # ne met à jour le véhicule que si cette fiche est la plus récente
    latest = D.val("SELECT MAX(service_date) FROM maintenance_records WHERE vehicle_id=? AND deleted_at IS NULL", (rec["vehicle_id"],))
    if rec["service_date"] >= (latest or ""):
        D.ex("""UPDATE vehicles SET last_service_date=?, last_service_km=?, next_service_date=?, next_service_km=?,
                mileage=MAX(COALESCE(mileage,0), COALESCE(?,0)) WHERE id=?""",
             (rec["service_date"], rec["mileage"], rec["next_service_date"], rec["next_service_km"], rec["mileage"], rec["vehicle_id"]))
        D.ex("DELETE FROM maintenance_reminders WHERE vehicle_id=? AND status='en_attente'", (rec["vehicle_id"],))
        D.ex("INSERT INTO maintenance_reminders(vehicle_id,record_id,due_date,due_km) VALUES(?,?,?,?)",
             (rec["vehicle_id"], rid, rec["next_service_date"], rec["next_service_km"]))
    if created:
        D.ex("INSERT INTO vehicle_visits(vehicle_id,visit_date,mileage,reason,created_by) VALUES(?,?,?,?,?)",
             (rec["vehicle_id"], rec["service_date"], rec["mileage"], f"Entretien — {rec['service_type']} ({rec['number']})", g.user["id"]))


Res("maintenance", "maintenance_records", "maintenance", {
    "vehicle_id": F("id", req=True), "work_order_id": F("id"), "service_date": F("date", req=True, default=today()),
    "mileage": F("int", req=True, min=0), "service_type": F(req=True, max=60), "work_done": F(max=2000),
    "parts_replaced": F(max=1000), "oil_used": F(max=100), "oil_quantity": F("float", min=0),
    "observations": F(max=1500), "next_service_date": F("date"), "next_service_km": F("int", min=0), "mechanic_id": F("id")},
    """SELECT t.*, v.plate, v.brand, v.model, c.name client_name, e.full_name mechanic_name
       FROM maintenance_records t JOIN vehicles v ON v.id=t.vehicle_id JOIN clients c ON c.id=t.client_id
       LEFT JOIN employees e ON e.id=t.mechanic_id""",
    search=["t.number", "v.plate", "c.name", "t.service_type", "t.work_done"], order="t.service_date DESC, t.id DESC",
    before=maint_before, after=maint_after, filters={"vehicle_id": "t.vehicle_id = {}", "service_type": "t.service_type = {}"},
    sorts={"date": "t.service_date", "plate": "v.plate"}, label="Fiche d'entretien", title="Fiches d'entretien",
    detail=lambda row: row.update(signatures=[]),
    export=[("N°", "number"), ("Date", "service_date"), ("Véhicule", "plate"), ("Client", "client_name"), ("Type", "service_type"),
            ("Km", "mileage"), ("Huile", "oil_used"), ("Prochain entretien", "next_service_date"), ("Prochain km", "next_service_km")])


@bp.get("/api/maintenance-rules")
def maint_rules():
    return {"rules": rules()}


@bp.get("/api/maintenance-compute")
@need("maintenance.write")
def maint_compute():
    d, k = compute_next(request.args.get("type", "Autre"), request.args.get("date") or today(),
                        int(request.args["km"]) if request.args.get("km", "").isdigit() else None)
    return {"next_service_date": d, "next_service_km": k}


def _wa(phone, text):
    digits = re.sub(r"\D", "", phone or "")
    return f"https://wa.me/{digits}?text={quote(text)}" if digits else None


@bp.get("/api/maintenance-due")
@need("maintenance.read")
def maint_due():
    rows = D.q("""SELECT v.id, v.plate, v.brand, v.model, v.mileage, v.next_service_date, v.next_service_km, v.last_service_date,
                  c.name client_name, c.phone client_phone, c.whatsapp client_whatsapp,
                  (SELECT max(sent_at) FROM maintenance_reminders r WHERE r.vehicle_id=v.id AND r.status='envoye') last_sent
                  FROM vehicles v JOIN clients c ON c.id=v.client_id
                  WHERE v.deleted_at IS NULL AND (v.next_service_date IS NOT NULL OR v.next_service_km IS NOT NULL)""")
    out = []
    for r in rows:
        r["due_status"] = due_status(r)
        if r["due_status"] in ("retard", "bientot"):
            garage, phones = D.setting("garage_name"), D.setting("phones")
            when = fmt_date(r["next_service_date"]) if r["next_service_date"] else None
            km = f"{r['next_service_km']:,} km".replace(",", " ") if r["next_service_km"] else None
            r["message"] = (f"Bonjour {r['client_name']}, l'entretien de votre {r['brand']} {r['model'] or ''} ({r['plate']}) "
                            f"est prévu {'le ' + when if when else ''}{' ou à ' + km if km else ''}. "
                            f"Prenez rendez-vous chez {garage} : {phones}. Merci !")
            r["wa_url"] = _wa(r["client_whatsapp"] or r["client_phone"], r["message"])
            out.append(r)
    out.sort(key=lambda x: (x["due_status"] != "retard", x["next_service_date"] or "9999"))
    return {"items": out}


@bp.post("/api/maintenance-due/<int:vid>/sent")
@need("maintenance.write")
def maint_sent(vid):
    D.ex("INSERT INTO maintenance_reminders(vehicle_id,status,sent_at) VALUES(?,?,?)", (vid, "envoye", _ts()))
    audit("reminder_sent", "vehicles", vid)
    return {"ok": True}


# --------------------------------------------------------------------------- #
#  Étiquettes d'entretien
# --------------------------------------------------------------------------- #
def label_before(data, rid):
    if rid is None:
        data["number"] = D.next_number("ETQ")
        data["created_by"] = g.user["id"]
    if data.get("record_id"):
        rec = D.one("SELECT * FROM maintenance_records WHERE id=?", (data["record_id"],))
        if not rec:
            raise ApiError("Fiche d'entretien introuvable", 422)
        data.setdefault("vehicle_id", rec["vehicle_id"])
        for k, src in (("last_service_date", "service_date"), ("mileage", "mileage"), ("oil_type", "oil_used"),
                       ("next_service_date", "next_service_date"), ("next_service_km", "next_service_km")):
            if data.get(k) in (None, ""):
                data[k] = rec[src]
    if data.get("vehicle_id"):
        v = D.one("SELECT * FROM vehicles WHERE id=?", (data["vehicle_id"],))
        if not v:
            raise ApiError("Véhicule introuvable", 422)
        for k, src in (("last_service_date", "last_service_date"), ("mileage", "mileage"),
                       ("next_service_date", "next_service_date"), ("next_service_km", "next_service_km")):
            if data.get(k) in (None, "") and rid is None:
                data[k] = v[src]


Res("labels", "maintenance_labels", "labels", {
    "vehicle_id": F("id", req=True), "record_id": F("id"), "width_mm": F("float", min=30, default=80),
    "height_mm": F("float", min=20, default=50), "last_service_date": F("date"), "mileage": F("int", min=0),
    "oil_type": F(max=80), "next_service_date": F("date"), "next_service_km": F("int", min=0)},
    """SELECT t.*, v.plate, v.brand, v.model, c.name client_name FROM maintenance_labels t
       JOIN vehicles v ON v.id=t.vehicle_id JOIN clients c ON c.id=v.client_id""",
    search=["t.number", "v.plate", "v.brand", "c.name"], order="t.id DESC", before=label_before, label="Étiquette", title="Étiquettes")


@bp.post("/api/labels/<int:lid>/printed")
@need("labels.write")
def label_printed(lid):
    _row(RES["labels"], lid)
    D.ex("UPDATE maintenance_labels SET printed_count=printed_count+1 WHERE id=?", (lid,))
    return {"ok": True}


@bp.get("/api/label-sizes")
def label_sizes():
    try:
        return {"items": json.loads(D.setting("label_sizes", "[]"))}
    except ValueError:
        return {"items": []}


for _r in (RES["workorders"], RES["diagnostics"], RES["causes"], RES["maintenance"], RES["labels"]):
    register(_r)
