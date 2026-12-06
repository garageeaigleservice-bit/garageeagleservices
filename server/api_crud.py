"""Moteur CRUD générique + ressources : clients, véhicules, personnel, stagiaires,
cotations, fournisseurs, stock."""
import io
from datetime import datetime, timedelta

from flask import Blueprint, g, request, send_file

from . import db as D
from .db import ALL
from .security import audit, can, need, need_any
from .util import ApiError, F, clean, file_url, fmt_date, money, save_upload, today

bp = Blueprint("crud", __name__)
RES = {}


class Res:
    def __init__(s, name, table, perm, fields, sql, search=(), order="t.id DESC", soft=True, filters=None,
                 sorts=None, scope=None, files=(), before=None, after=None, enrich=None, detail=None,
                 guard=None, export=None, label="", title="", perm_read=None, no_write=False):
        s.__dict__.update(locals())
        s.perm_read = perm_read or [perm + ".read"]
        RES[name] = s


def _scope(r):
    if r.scope:
        sql, args = r.scope(g.user)
        return [sql], list(args)
    return [], []


def _row(r, rid):
    w, a = _scope(r)
    if r.soft:
        w.append("t.deleted_at IS NULL")
    row = D.one(f"{r.sql} WHERE t.id=? {'AND ' + ' AND '.join(w) if w else ''}", (rid, *a))
    if not row:
        raise ApiError(f"{r.label or 'Élément'} introuvable", 404)
    return _present(r, row)


def _present(r, row, full=False):
    for f in r.files:
        row[f + "_url"] = file_url(row.get(f))
    if r.enrich:
        r.enrich(row)
    if full and r.detail:
        r.detail(row)
    return row


def _check(perms):
    if not any(p in g.user["perms"] for p in perms):
        audit("access_denied", details={"path": request.path})
        raise ApiError("Vous n'avez pas l'autorisation d'effectuer cette action", 403, "forbidden")


def query_list(r, args, paginate=True):
    where, a = _scope(r)
    if r.soft:
        where.append("t.deleted_at IS NULL")
    term = (args.get("q") or "").strip()
    if term and r.search:
        where.append("(" + " OR ".join(f"{c} LIKE ?" for c in r.search) + ")")
        a.extend([f"%{term}%"] * len(r.search))
    for key, expr in (r.filters or {}).items():
        v = args.get(key)
        if v not in (None, ""):
            if "{}" in expr:
                where.append(expr.replace("{}", "?"))
            else:
                where.append(expr)
            a.append(v)
    order = r.order
    sk = args.get("sort")
    if sk and r.sorts and sk in r.sorts:
        order = f"{r.sorts[sk]} {'DESC' if args.get('dir') == 'desc' else 'ASC'}, t.id DESC"
    w = " AND ".join(where) or "1=1"
    total = D.val(f"SELECT count(*) FROM ({r.sql} WHERE {w})", a, 0)
    if paginate:
        per = min(max(int(args.get("per", 25)), 1), 500)
        page = max(int(args.get("page", 1)), 1)
        rows = D.q(f"{r.sql} WHERE {w} ORDER BY {order} LIMIT ? OFFSET ?", (*a, per, (page - 1) * per))
    else:
        per, page = total or 1, 1
        rows = D.q(f"{r.sql} WHERE {w} ORDER BY {order}", a)
    return [_present(r, x) for x in rows], total, page, per


def register(r):
    n = r.name

    def list_view():
        _check(r.perm_read)
        items, total, page, per = query_list(r, request.args)
        return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // per))}

    def get_view(rid):
        _check(r.perm_read)
        return _row_full(r, rid)

    def create_view():
        _check([r.perm + ".write"])
        data = clean(request.get_json(silent=True), r.fields)
        if r.before:
            r.before(data, None)
        cols = list(data)
        rid = D.ex(f"INSERT INTO {r.table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})", [data[c] for c in cols])
        if r.after:
            r.after(rid, data, True)
        audit("create", r.table, rid, {k: v for k, v in data.items() if v is not None})
        return _row(r, rid), 201

    def update_view(rid):
        _check([r.perm + ".write"])
        _row(r, rid)
        data = clean(request.get_json(silent=True), r.fields, partial=True)
        if r.before:
            r.before(data, rid)
        if data:
            D.ex(f"UPDATE {r.table} SET {','.join(c + '=?' for c in data)} WHERE id=?", [*data.values(), rid])
        if r.after:
            r.after(rid, data, False)
        audit("update", r.table, rid, data)
        return _row(r, rid)

    def delete_view(rid):
        _check([f"{r.perm}.delete" if f"{r.perm}.delete" in ALL else f"{r.perm}.write"])
        _row(r, rid)
        if r.guard:
            r.guard(rid)
        if r.soft:
            D.ex(f"UPDATE {r.table} SET deleted_at=? WHERE id=?", (datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), rid))
        else:
            D.ex(f"DELETE FROM {r.table} WHERE id=?", (rid,))
        audit("delete", r.table, rid)
        return {"ok": True}

    def export_view():
        _check(r.perm_read)
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        items, *_ = query_list(r, request.args, paginate=False)
        wb = Workbook()
        ws = wb.active
        ws.title = (r.title or n)[:30]
        cols = r.export or [(k, k) for k in (items[0].keys() if items else [])]
        ws.append([c[0] for c in cols])
        for it in items:
            ws.append([it.get(c[1]) for c in cols])
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="0B1B3A")
            c.alignment = Alignment(vertical="center")
        for i, col in enumerate(ws.columns, 1):
            ws.column_dimensions[col[0].column_letter].width = min(max(len(str(c.value or "")) for c in col) + 3, 48)
        ws.freeze_panes = "A2"
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        audit("export", r.table, None, {"rows": len(items)})
        return send_file(buf, as_attachment=True, download_name=f"eagle-{n}-{today()}.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    base = f"/api/{n}"
    bp.add_url_rule(base, f"{n}_list", list_view, methods=["GET"])
    if not r.no_write:
        bp.add_url_rule(base, f"{n}_create", create_view, methods=["POST"])
    bp.add_url_rule(f"{base}/export.xlsx", f"{n}_export", export_view, methods=["GET"])
    bp.add_url_rule(f"{base}/<int:rid>", f"{n}_get", get_view, methods=["GET"])
    if not r.no_write:
        bp.add_url_rule(f"{base}/<int:rid>", f"{n}_update", update_view, methods=["PUT"])
    if not r.no_write:
        bp.add_url_rule(f"{base}/<int:rid>", f"{n}_delete", delete_view, methods=["DELETE"])


def _row_full(r, rid):
    w, a = _scope(r)
    if r.soft:
        w.append("t.deleted_at IS NULL")
    row = D.one(f"{r.sql} WHERE t.id=? {'AND ' + ' AND '.join(w) if w else ''}", (rid, *a))
    if not row:
        raise ApiError(f"{r.label or 'Élément'} introuvable", 404)
    return _present(r, row, full=True)


# --------------------------------------------------------------------------- #
#  Outils partagés
# --------------------------------------------------------------------------- #
def stock_move(item_id, kind, qty, reason=None, ref_type=None, ref_id=None, unit_cost=None):
    """kind: entree | sortie | ajustement (qty = nouvelle quantité absolue)."""
    it = D.one("SELECT * FROM stock_items WHERE id=? AND deleted_at IS NULL", (item_id,))
    if not it:
        raise ApiError("Article de stock introuvable", 404)
    qty = float(qty)
    if kind == "entree":
        new, delta = it["qty"] + qty, qty
    elif kind == "sortie":
        new, delta = it["qty"] - qty, -qty
    elif kind == "ajustement":
        new, delta = qty, qty - it["qty"]
    else:
        raise ApiError("Type de mouvement invalide")
    if new < -1e-9:
        raise ApiError(f"Stock insuffisant pour « {it['name']} » (disponible : {it['qty']:g})", 422, "stock")
    D.ex("UPDATE stock_items SET qty=? WHERE id=?", (round(new, 4), item_id))
    D.ex("INSERT INTO stock_movements(stock_item_id,kind,qty,unit_cost,reason,ref_type,ref_id,user_id) VALUES(?,?,?,?,?,?,?,?)",
         (item_id, kind, round(delta, 4), unit_cost, reason, ref_type, ref_id, g.user["id"] if g.get("user") else None))


def _enc_scope(u):
    """Un encadreur ne voit que ses stagiaires."""
    if u["role_code"] == "encadreur":
        return "t.supervisor_id = ?", [u["employee_id"] or -1]
    return "1=1", []


# --------------------------------------------------------------------------- #
#  Clients
# --------------------------------------------------------------------------- #
CLIENT_SQL = """SELECT t.*,
  (SELECT count(*) FROM vehicles v WHERE v.client_id=t.id AND v.deleted_at IS NULL) vehicles_count,
  COALESCE((SELECT SUM(i.total) FROM invoices i WHERE i.client_id=t.id AND i.deleted_at IS NULL AND i.status!='annulee'),0)
   - COALESCE((SELECT SUM(p.amount) FROM payments p JOIN invoices i ON i.id=p.invoice_id
               WHERE i.client_id=t.id AND p.voided_at IS NULL AND i.deleted_at IS NULL AND i.status!='annulee'),0) AS balance
  FROM clients t"""


def client_detail(row):
    cid = row["id"]
    row["vehicles"] = D.q("SELECT id, brand, model, plate, year, mileage, next_service_date, next_service_km FROM vehicles WHERE client_id=? AND deleted_at IS NULL ORDER BY id DESC", (cid,))
    if can("invoices.read"):
        row["invoices"] = D.q("""SELECT id, number, kind, issue_date, total, paid_amount, balance, status FROM invoices
                                 WHERE client_id=? AND deleted_at IS NULL ORDER BY issue_date DESC, id DESC LIMIT 50""", (cid,))
        row["summary"] = D.one("""SELECT COALESCE(SUM(CASE WHEN status!='annulee' THEN total END),0) invoiced,
                                  COALESCE(SUM(CASE WHEN status!='annulee' THEN paid_amount END),0) paid,
                                  count(*) n FROM invoices WHERE client_id=? AND deleted_at IS NULL""", (cid,))
    if can("workorders.read"):
        row["workorders"] = D.q("""SELECT w.id, w.number, w.status, w.received_at, v.plate FROM work_orders w
                                   JOIN vehicles v ON v.id=w.vehicle_id WHERE w.client_id=? AND w.deleted_at IS NULL
                                   ORDER BY w.id DESC LIMIT 30""", (cid,))
    if can("maintenance.read"):
        row["maintenance"] = D.q("""SELECT m.id, m.number, m.service_date, m.service_type, m.mileage, v.plate FROM maintenance_records m
                                    JOIN vehicles v ON v.id=m.vehicle_id WHERE m.client_id=? AND m.deleted_at IS NULL
                                    ORDER BY m.service_date DESC LIMIT 30""", (cid,))


def client_guard(cid):
    if D.val("SELECT count(*) FROM invoices WHERE client_id=? AND deleted_at IS NULL", (cid,), 0):
        raise ApiError("Ce client possède des factures : suppression impossible (conservation comptable).", 409)
    if D.val("SELECT count(*) FROM vehicles WHERE client_id=? AND deleted_at IS NULL", (cid,), 0):
        raise ApiError("Supprimez d'abord les véhicules de ce client.", 409)


def client_before(data, rid):
    if rid is None:
        data["code"] = D.next_number("CLI", 0)
        data["created_by"] = g.user["id"]
    if data.get("phone") and not data.get("whatsapp") and rid is None:
        data["whatsapp"] = data["phone"]


Res("clients", "clients", "clients", {
    "kind": F(choices=["particulier", "entreprise"], default="particulier"), "name": F(req=True, max=150),
    "phone": F(max=40), "whatsapp": F(max=40), "email": F("email", max=120), "address": F(max=250),
    "id_number": F(max=60), "notes": F(max=1000)},
    CLIENT_SQL, search=["t.name", "t.phone", "t.whatsapp", "t.email", "t.code"], order="t.name COLLATE NOCASE ASC",
    sorts={"name": "t.name COLLATE NOCASE", "balance": "balance", "created": "t.id"}, before=client_before,
    detail=client_detail, guard=client_guard, label="Client", title="Clients",
    export=[("Code", "code"), ("Nom", "name"), ("Type", "kind"), ("Téléphone", "phone"), ("WhatsApp", "whatsapp"),
            ("E-mail", "email"), ("Adresse", "address"), ("Véhicules", "vehicles_count"), ("Solde dû", "balance")])

# --------------------------------------------------------------------------- #
#  Véhicules
# --------------------------------------------------------------------------- #
VEH_SQL = """SELECT t.*, c.name client_name, c.phone client_phone, c.whatsapp client_whatsapp FROM vehicles t
             JOIN clients c ON c.id=t.client_id"""


def due_status(v):
    t, soon = today(), (datetime.now() + timedelta(days=14)).strftime("%Y-%m-%d")
    d, k, m = v.get("next_service_date"), v.get("next_service_km"), v.get("mileage")
    if not d and not k:
        return None
    if (d and d < t) or (k and m and m >= k):
        return "retard"
    if (d and d <= soon) or (k and m and k - m <= 500):
        return "bientot"
    return "ok"


def veh_enrich(row):
    row["due_status"] = due_status(row)


def veh_detail(row):
    vid = row["id"]
    row["photos"] = [dict(p, url=file_url(p["file"])) for p in D.q("SELECT * FROM vehicle_photos WHERE vehicle_id=? ORDER BY id DESC", (vid,))]
    row["visits"] = D.q("SELECT * FROM vehicle_visits WHERE vehicle_id=? ORDER BY visit_date DESC, id DESC LIMIT 50", (vid,))
    if can("maintenance.read"):
        row["maintenance"] = D.q("""SELECT id, number, service_date, service_type, mileage, work_done, parts_replaced, oil_used,
                                    next_service_date, next_service_km FROM maintenance_records WHERE vehicle_id=? AND deleted_at IS NULL
                                    ORDER BY service_date DESC, id DESC""", (vid,))
    if can("workorders.read") or can("workorders.read_own"):
        sql = """SELECT w.id, w.number, w.status, w.received_at, w.reported_problem, w.labor_cost FROM work_orders w
                 WHERE w.vehicle_id=? AND w.deleted_at IS NULL"""
        a = [vid]
        if not can("workorders.read"):
            sql += " AND w.mechanic_id=?"
            a.append(g.user["employee_id"] or -1)
        row["workorders"] = D.q(sql + " ORDER BY w.id DESC", a)
        parts = D.q("""SELECT p.description, p.qty, w.number, w.received_at date FROM work_order_parts p
                       JOIN work_orders w ON w.id=p.work_order_id WHERE w.vehicle_id=? AND w.deleted_at IS NULL
                       ORDER BY w.id DESC LIMIT 60""", (vid,))
        row["parts"] = parts
    if can("labels.read"):
        row["labels"] = D.q("SELECT id, number, created_at, next_service_date, next_service_km FROM maintenance_labels WHERE vehicle_id=? AND deleted_at IS NULL ORDER BY id DESC LIMIT 10", (vid,))


def veh_before(data, rid):
    if "plate" in data and data["plate"]:
        data["plate"] = " ".join(data["plate"].upper().split())
        dup = D.one("SELECT id FROM vehicles WHERE plate=? AND deleted_at IS NULL AND id IS NOT ?", (data["plate"], rid))
        if dup:
            raise ApiError("Cette immatriculation existe déjà", 422, "validation", {"plate": "Immatriculation déjà enregistrée"})
    if "vin" in data and data["vin"]:
        data["vin"] = " ".join(data["vin"].upper().split())
    for k in ("model_code", "engine_code"):
        if data.get(k):
            data[k] = data[k].upper().replace(" ", "")
    if "client_id" in data and not D.one("SELECT id FROM clients WHERE id=? AND deleted_at IS NULL", (data["client_id"],)):
        raise ApiError("Client introuvable", 422, "validation", {"client_id": "Client introuvable"})


def veh_after(rid, data, created):
    # apprentissage : un VIN 17 caractères + code modèle/moteur confirmés enrichissent le décodeur
    from .api_tech import learn_vehicle
    learn_vehicle(rid)


def veh_guard(vid):
    if D.val("SELECT count(*) FROM invoices WHERE vehicle_id=? AND deleted_at IS NULL", (vid,), 0):
        raise ApiError("Ce véhicule est lié à des factures : suppression impossible.", 409)


Res("vehicles", "vehicles", "vehicles", {
    "client_id": F("id", req=True), "brand": F(req=True, max=60), "model": F(max=60), "plate": F(req=True, max=20),
    "vin": F(max=30), "vtype": F(max=40), "year": F("int", min=1950), "mileage": F("int", min=0, default=0),
    "fuel": F(choices=["Essence", "Diesel", "Hybride", "Électrique", "GPL"]), "color": F(max=30),
    "model_code": F(max=20), "engine_code": F(max=20), "photo": F(max=80), "last_service_km": F("int", min=0), "last_service_date": F("date"),
    "next_service_km": F("int", min=0), "next_service_date": F("date"), "notes": F(max=1000)},
    VEH_SQL, search=["t.plate", "t.vin", "t.brand", "t.model", "t.model_code", "c.name", "c.phone"], order="t.id DESC",
    filters={"client_id": "t.client_id = {}"}, sorts={"plate": "t.plate", "brand": "t.brand", "client": "c.name", "mileage": "t.mileage"},
    files=("photo",), before=veh_before, after=veh_after, enrich=veh_enrich, detail=veh_detail, guard=veh_guard, label="Véhicule",
    title="Véhicules", export=[("Immatriculation", "plate"), ("Marque", "brand"), ("Modèle", "model"), ("Année", "year"),
                               ("Châssis (VIN)", "vin"), ("Carburant", "fuel"), ("Kilométrage", "mileage"),
                               ("Propriétaire", "client_name"), ("Prochain entretien", "next_service_date"),
                               ("Prochain km", "next_service_km")])


@bp.post("/api/vehicles/<int:vid>/visits")
@need("vehicles.write")
def vehicle_visit(vid):
    v = _row(RES["vehicles"], vid)
    d = clean(request.get_json(silent=True), {"visit_date": F("date", req=True), "mileage": F("int", min=0),
                                              "reason": F(max=250), "notes": F(max=1000)})
    D.ex("INSERT INTO vehicle_visits(vehicle_id,visit_date,mileage,reason,notes,created_by) VALUES(?,?,?,?,?,?)",
         (vid, d["visit_date"], d.get("mileage"), d.get("reason"), d.get("notes"), g.user["id"]))
    if d.get("mileage") and d["mileage"] > (v["mileage"] or 0):
        D.ex("UPDATE vehicles SET mileage=? WHERE id=?", (d["mileage"], vid))
    audit("visit_added", "vehicles", vid, d)
    return {"ok": True}, 201


@bp.post("/api/vehicles/<int:vid>/photos")
@need("vehicles.write")
def vehicle_photo_add(vid):
    _row(RES["vehicles"], vid)
    name = save_upload(request.files.get("file"))
    pid = D.ex("INSERT INTO vehicle_photos(vehicle_id,file,caption) VALUES(?,?,?)", (vid, name, (request.form.get("caption") or "")[:120] or None))
    audit("photo_added", "vehicles", vid)
    return {"id": pid, "url": file_url(name)}, 201


@bp.delete("/api/vehicles/<int:vid>/photos/<int:pid>")
@need("vehicles.write")
def vehicle_photo_del(vid, pid):
    D.ex("DELETE FROM vehicle_photos WHERE id=? AND vehicle_id=?", (pid, vid))
    return {"ok": True}


# --------------------------------------------------------------------------- #
#  Personnel
# --------------------------------------------------------------------------- #
EMP_KINDS = ["mecanicien", "chef_mecanicien", "secretaire", "comptable", "encadreur", "direction", "autre"]


def emp_before(data, rid):
    if rid is None:
        data["matricule"] = D.next_number("EMP", 0)


def emp_enrich(row):
    if not can("finance.view"):
        row.pop("salary", None)


Res("staff", "employees", "staff", {
    "full_name": F(req=True, max=120), "phone": F(max=40), "email": F("email", max=120), "position": F(max=80),
    "kind": F(choices=EMP_KINDS, default="mecanicien"), "specialty": F(max=120), "hire_date": F("date"),
    "salary": F("float", min=0, default=0), "status": F(choices=["actif", "congé", "parti"], default="actif"),
    "photo": F(max=80), "notes": F(max=1000)},
    """SELECT t.*, (SELECT count(*) FROM work_orders w WHERE w.mechanic_id=t.id AND w.status NOT IN ('livre') AND w.deleted_at IS NULL) open_orders
       FROM employees t""",
    search=["t.full_name", "t.phone", "t.position", "t.matricule"], order="t.full_name COLLATE NOCASE", soft=False,
    filters={"kind": "t.kind = {}", "status": "t.status = {}"}, files=("photo",), before=emp_before, enrich=emp_enrich,
    label="Employé", title="Personnel",
    guard=lambda i: (_ for _ in ()).throw(ApiError("Un employé ne peut pas être supprimé : passez-le en statut « parti ».", 409)),
    export=[("Matricule", "matricule"), ("Nom", "full_name"), ("Poste", "position"), ("Type", "kind"),
            ("Téléphone", "phone"), ("Statut", "status")])
RES["staff"].table = "employees"
RES["staff"].perm_read = ["staff.read", "workorders.write", "diagnostics.write", "maintenance.write"]

# --------------------------------------------------------------------------- #
#  Stagiaires & cotations
# --------------------------------------------------------------------------- #
def trainee_before(data, rid):
    if rid is None:
        data["matricule"] = D.next_number("STG", 0)


Res("trainees", "trainees", "trainees", {
    "full_name": F(req=True, max=120), "phone": F(max=40), "email": F("email", max=120), "school": F(max=150),
    "field": F(max=120), "start_date": F("date"), "end_date": F("date"), "supervisor_id": F("id"),
    "photo": F(max=80), "status": F(choices=["actif", "terminé", "abandonné"], default="actif"), "notes": F(max=1000)},
    """SELECT t.*, e.full_name supervisor_name,
       (SELECT count(*) FROM trainee_evaluations x WHERE x.trainee_id=t.id AND x.deleted_at IS NULL) evals_count,
       (SELECT round(avg(x.total),1) FROM trainee_evaluations x WHERE x.trainee_id=t.id AND x.deleted_at IS NULL) avg_total
       FROM trainees t LEFT JOIN employees e ON e.id=t.supervisor_id""",
    search=["t.full_name", "t.school", "t.field", "t.matricule"], order="t.full_name COLLATE NOCASE", soft=False,
    filters={"status": "t.status = {}"}, files=("photo",), before=trainee_before, scope=_enc_scope, label="Stagiaire",
    title="Stagiaires",
    guard=lambda i: (_ for _ in ()).throw(ApiError("Un stagiaire ne peut pas être supprimé : passez-le en statut « terminé ».", 409)),
    detail=lambda row: row.update(evaluations=D.q("SELECT * FROM trainee_evaluations WHERE trainee_id=? AND deleted_at IS NULL ORDER BY eval_date DESC", (row["id"],))),
    export=[("Matricule", "matricule"), ("Nom", "full_name"), ("Établissement", "school"), ("Filière", "field"),
            ("Début", "start_date"), ("Fin", "end_date"), ("Encadreur", "supervisor_name"), ("Moyenne /100", "avg_total")])
RES["trainees"].perm_read = ["trainees.read"]

MAXES = {"theory": 20, "practical": 20, "discipline": 20, "punctuality": 10, "safety": 15, "teamwork": 15}
CRITERIA_LABELS = {"theory": "Connaissances théoriques", "practical": "Compétences pratiques", "discipline": "Discipline",
                   "punctuality": "Ponctualité", "safety": "Respect des consignes de sécurité", "teamwork": "Travail en équipe"}


def appreciation(total):
    return ("Excellent" if total >= 90 else "Très bien" if total >= 80 else "Bien" if total >= 70 else
            "Assez bien" if total >= 60 else "Passable" if total >= 50 else "Insuffisant")


EVAL_SPEC = {"trainee_id": F("id", req=True), "eval_date": F("date", req=True, default=today()), "period_label": F(max=80),
             "tools_mastery": F(choices=["Excellente", "Bonne", "Moyenne", "Insuffisante"]), "comments": F(max=1500),
             **{k: F("float", req=True, min=0, default=0) for k in MAXES}}


def _eval_calc(data):
    for k, mx in MAXES.items():
        if k in data and data[k] > mx:
            raise ApiError(f"{CRITERIA_LABELS[k]} : maximum {mx}", 422, "validation", {k: f"Maximum {mx}"})


def eval_row(eid):
    row = D.one("""SELECT e.*, t.full_name trainee_name, t.photo trainee_photo, t.school, t.field, t.start_date, t.end_date,
                   t.matricule, s.full_name supervisor_name FROM trainee_evaluations e JOIN trainees t ON t.id=e.trainee_id
                   LEFT JOIN employees s ON s.id=t.supervisor_id WHERE e.id=? AND e.deleted_at IS NULL""", (eid,))
    if not row:
        raise ApiError("Cotation introuvable", 404)
    if g.user["role_code"] == "encadreur" and D.val("SELECT supervisor_id FROM trainees WHERE id=?", (row["trainee_id"],)) != g.user["employee_id"]:
        raise ApiError("Cotation introuvable", 404)
    row["trainee_photo_url"] = file_url(row["trainee_photo"])
    row["percent"] = row["total"]
    return row


@bp.get("/api/evaluations")
@need("evaluations.read")
def evaluations_list():
    where, a = ["e.deleted_at IS NULL"], []
    if g.user["role_code"] == "encadreur":
        where.append("t.supervisor_id=?"), a.append(g.user["employee_id"] or -1)
    if request.args.get("trainee_id"):
        where.append("e.trainee_id=?"), a.append(request.args["trainee_id"])
    if request.args.get("q"):
        where.append("(t.full_name LIKE ? OR e.number LIKE ?)"), a.extend([f"%{request.args['q']}%"] * 2)
    rows = D.q(f"""SELECT e.*, t.full_name trainee_name, t.school FROM trainee_evaluations e JOIN trainees t ON t.id=e.trainee_id
                   WHERE {' AND '.join(where)} ORDER BY e.eval_date DESC, e.id DESC LIMIT 300""", a)
    return {"items": rows, "total": len(rows), "maxes": MAXES}


@bp.get("/api/evaluations/<int:eid>")
@need("evaluations.read")
def evaluation_get(eid):
    return eval_row(eid)


def _save_eval(eid=None):
    data = clean(request.get_json(silent=True), EVAL_SPEC, partial=eid is not None)
    _eval_calc(data)
    if eid:
        cur = eval_row(eid)
        merged = {**{k: cur[k] for k in MAXES}, **data}
    else:
        merged = data
        tr = D.one("SELECT supervisor_id FROM trainees WHERE id=?", (data["trainee_id"],))
        if not tr:
            raise ApiError("Stagiaire introuvable", 404)
        if g.user["role_code"] == "encadreur" and tr["supervisor_id"] != g.user["employee_id"]:
            raise ApiError("Ce stagiaire n'est pas sous votre encadrement", 403, "forbidden")
    total = round(sum(merged[k] for k in MAXES), 2)
    data.update(total=total, note20=round(total / 5, 2), appreciation=appreciation(total))
    if eid:
        D.ex(f"UPDATE trainee_evaluations SET {','.join(c + '=?' for c in data)} WHERE id=?", (*data.values(), eid))
    else:
        data["number"] = D.next_number("COT")
        data["evaluator_id"] = g.user["id"]
        eid = D.ex(f"INSERT INTO trainee_evaluations({','.join(data)}) VALUES({','.join('?' * len(data))})", list(data.values()))
    audit("evaluation_saved", "trainee_evaluations", eid, {"total": total})
    return eval_row(eid)


@bp.post("/api/evaluations")
@need("evaluations.write")
def evaluation_create():
    return _save_eval(), 201


@bp.put("/api/evaluations/<int:eid>")
@need("evaluations.write")
def evaluation_update(eid):
    return _save_eval(eid)


@bp.delete("/api/evaluations/<int:eid>")
@need("evaluations.write")
def evaluation_delete(eid):
    eval_row(eid)
    D.ex("UPDATE trainee_evaluations SET deleted_at=? WHERE id=?", (datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), eid))
    audit("delete", "trainee_evaluations", eid)
    return {"ok": True}


@bp.get("/api/me/trainee")
@need("trainee.self")
def my_trainee():
    tid = g.user["trainee_id"]
    if not tid:
        raise ApiError("Aucun dossier de stagiaire n'est lié à ce compte", 404)
    t = D.one("""SELECT t.*, e.full_name supervisor_name FROM trainees t LEFT JOIN employees e ON e.id=t.supervisor_id
                 WHERE t.id=?""", (tid,))
    t["photo_url"] = file_url(t["photo"])
    t["evaluations"] = D.q("SELECT * FROM trainee_evaluations WHERE trainee_id=? AND deleted_at IS NULL ORDER BY eval_date DESC", (tid,))
    t["average"] = round(sum(e["total"] for e in t["evaluations"]) / len(t["evaluations"]), 1) if t["evaluations"] else None
    return t


# --------------------------------------------------------------------------- #
#  Fournisseurs
# --------------------------------------------------------------------------- #
Res("suppliers", "suppliers", "purchases", {
    "name": F(req=True, max=150), "contact": F(max=100), "phone": F(max=40), "email": F("email", max=120),
    "address": F(max=250), "notes": F(max=1000)}, "SELECT t.* FROM suppliers t",
    search=["t.name", "t.contact", "t.phone"], order="t.name COLLATE NOCASE", label="Fournisseur", title="Fournisseurs",
    guard=lambda i: D.val("SELECT count(*) FROM stock_items WHERE supplier_id=? AND deleted_at IS NULL", (i,), 0) and
    (_ for _ in ()).throw(ApiError("Ce fournisseur est lié à des articles de stock.", 409)))

# --------------------------------------------------------------------------- #
#  Stock
# --------------------------------------------------------------------------- #
def stock_before(data, rid):
    if rid is not None:
        data.pop("qty", None)  # la quantité ne change que par mouvements


def stock_after(rid, data, created):
    if created and data.get("qty"):
        # l'INSERT a déjà posé la quantité : on journalise l'entrée initiale
        D.ex("INSERT INTO stock_movements(stock_item_id,kind,qty,unit_cost,reason,user_id) VALUES(?,?,?,?,?,?)",
             (rid, "entree", data["qty"], data.get("cost_price"), "Stock initial", g.user["id"]))


def stock_enrich(row):
    row["low"] = bool(row["min_qty"] and row["qty"] <= row["min_qty"])
    if not can("finance.view") and not can("purchases.read"):
        row.pop("cost_price", None)


Res("stock", "stock_items", "stock", {
    "sku": F(max=40), "name": F(req=True, max=150), "category": F(max=60), "unit": F(max=20, default="pièce"),
    "qty": F("float", min=0, default=0), "min_qty": F("float", min=0, default=0), "cost_price": F("float", min=0, default=0),
    "sale_price": F("float", min=0, default=0), "supplier_id": F("id"), "location": F(max=60)},
    "SELECT t.*, s.name supplier_name FROM stock_items t LEFT JOIN suppliers s ON s.id=t.supplier_id",
    search=["t.name", "t.sku", "t.category"], order="t.name COLLATE NOCASE", filters={"category": "t.category = {}"},
    sorts={"name": "t.name COLLATE NOCASE", "qty": "t.qty", "price": "t.sale_price"}, before=stock_before,
    after=stock_after, enrich=stock_enrich, label="Article", title="Stock",
    guard=lambda i: D.val("SELECT count(*) FROM invoice_items WHERE stock_item_id=?", (i,), 0) and
    (_ for _ in ()).throw(ApiError("Article utilisé dans des factures : suppression impossible.", 409)),
    export=[("Réf.", "sku"), ("Désignation", "name"), ("Catégorie", "category"), ("Unité", "unit"), ("Quantité", "qty"),
            ("Seuil", "min_qty"), ("Prix de vente", "sale_price"), ("Fournisseur", "supplier_name")])
RES["stock"].perm_read = ["stock.read", "invoices.write", "proformas.write", "workorders.write"]


@bp.get("/api/stock/categories")
@need("stock.read")
def stock_categories():
    return {"items": [r["category"] for r in D.q("SELECT DISTINCT category FROM stock_items WHERE category IS NOT NULL AND deleted_at IS NULL ORDER BY 1")]}


@bp.post("/api/stock/<int:iid>/movements")
@need("stock.write")
def stock_movement(iid):
    d = clean(request.get_json(silent=True), {"kind": F(req=True, choices=["entree", "sortie", "ajustement"]),
                                              "qty": F("float", req=True, min=0), "reason": F(max=200),
                                              "unit_cost": F("float", min=0)})
    stock_move(iid, d["kind"], d["qty"], d.get("reason") or "Mouvement manuel", "manual", None, d.get("unit_cost"))
    audit("stock_movement", "stock_items", iid, d)
    return _row(RES["stock"], iid)


@bp.get("/api/stock-movements")
@need("stock.read")
def stock_movements():
    a = request.args
    where, args = ["1=1"], []
    if a.get("item_id"):
        where.append("m.stock_item_id=?"), args.append(a["item_id"])
    if a.get("kind"):
        where.append("m.kind=?"), args.append(a["kind"])
    rows = D.q(f"""SELECT m.*, s.name item_name, s.unit, u.full_name user_name FROM stock_movements m
                   JOIN stock_items s ON s.id=m.stock_item_id LEFT JOIN users u ON u.id=m.user_id
                   WHERE {' AND '.join(where)} ORDER BY m.id DESC LIMIT 300""", args)
    return {"items": rows}


# --------------------------------------------------------------------------- #
#  Listes pour les menus déroulants (recherche asynchrone)
# --------------------------------------------------------------------------- #
LOOKUPS = {
    "clients": (["clients.read", "invoices.write", "proformas.write", "workorders.write", "diagnostics.write", "maintenance.write", "vehicles.write"],
                "SELECT id, name label, phone sub FROM clients WHERE deleted_at IS NULL {w} ORDER BY name COLLATE NOCASE LIMIT 40",
                ["name", "phone", "code"]),
    "vehicles": (["vehicles.read", "parts.read", "invoices.write", "proformas.write", "workorders.write", "diagnostics.write", "maintenance.write", "causes.write", "labels.write"],
                 "SELECT v.id, v.plate || ' · ' || v.brand || ' ' || COALESCE(v.model,'') label, c.name sub, v.client_id, v.mileage, v.vin, v.model_code, v.engine_code, v.year FROM vehicles v JOIN clients c ON c.id=v.client_id WHERE v.deleted_at IS NULL {w} ORDER BY v.plate LIMIT 40",
                 ["v.plate", "v.brand", "v.model", "v.vin", "c.name"]),
    "employees": (["staff.read", "workorders.write", "diagnostics.write", "maintenance.write", "causes.write", "trainees.write"],
                  "SELECT id, full_name label, position sub, kind FROM employees WHERE status='actif' {w} ORDER BY full_name COLLATE NOCASE LIMIT 60",
                  ["full_name"]),
    "stock": (["stock.read", "parts.write", "invoices.write", "proformas.write", "workorders.write", "purchases.write"],
              "SELECT id, name label, category sub, sale_price, cost_price, unit, qty FROM stock_items WHERE deleted_at IS NULL {w} ORDER BY name COLLATE NOCASE LIMIT 40",
              ["name", "sku"]),
    "suppliers": (["purchases.read", "expenses.write", "stock.write"],
                  "SELECT id, name label, phone sub FROM suppliers WHERE deleted_at IS NULL {w} ORDER BY name COLLATE NOCASE LIMIT 40", ["name"]),
    "trainees": (["trainees.read"], "SELECT id, full_name label, school sub FROM trainees WHERE status='actif' {w} ORDER BY full_name COLLATE NOCASE LIMIT 40", ["full_name"]),
    "workorders": (["workorders.read", "diagnostics.write", "causes.write", "invoices.write", "maintenance.write"],
                   "SELECT w.id, w.number || ' · ' || v.plate label, c.name sub, w.client_id, w.vehicle_id FROM work_orders w JOIN vehicles v ON v.id=w.vehicle_id JOIN clients c ON c.id=w.client_id WHERE w.deleted_at IS NULL {w} ORDER BY w.id DESC LIMIT 40",
                   ["w.number", "v.plate", "c.name"]),
}


@bp.get("/api/lookup/<name>")
def lookup(name):
    if name not in LOOKUPS:
        raise ApiError("Liste inconnue", 404)
    perms, sql, cols = LOOKUPS[name]
    if not any(p in g.user["perms"] for p in perms):
        raise ApiError("Accès refusé", 403, "forbidden")
    term = (request.args.get("q") or "").strip()
    w, a = "", []
    if term:
        w = "AND (" + " OR ".join(f"{c} LIKE ?" for c in cols) + ")"
        a = [f"%{term}%"] * len(cols)
    if request.args.get("id"):
        w += " AND " + ("v.id" if name == "vehicles" else "w.id" if name == "workorders" else "id") + "=?"
        a.append(request.args["id"])
    if request.args.get("client_id") and name == "vehicles":
        w += " AND v.client_id=?"
        a.append(request.args["client_id"])
    return {"items": D.q(sql.format(w=w), a)}


for _r in list(RES.values()):
    register(_r)
