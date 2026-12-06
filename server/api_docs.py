"""Finance & documents : factures, pro forma, paiements, dépenses, caisse, achats,
rapports, tableau de bord, signatures, partage sécurisé et vérification QR."""
import json
import re
from datetime import date, datetime, timedelta
from urllib.parse import quote

from flask import Blueprint, Response, g, request

from . import db as D
from .api_crud import RES, Res, _row, _row_full, register, stock_move
from .security import audit, can, need, need_any, rate_limit, client_ip
from .util import (ApiError, F, add_days, add_months, base_url, clean, file_url, fmt_date, fmt_money, money,
                   read_token, save_data_url, save_upload, sign_token, today)

bp = Blueprint("docs", __name__)
METHODS = ["Espèces", "Mobile money", "Banque", "Carte"]
EXPENSE_CATEGORIES = ["Loyer", "Électricité", "Eau", "Internet / Téléphone", "Transport", "Achats pièces", "Outillage",
                      "Salaires", "Taxes & impôts", "Entretien du local", "Remboursement client", "Autre"]


def _ts():
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


# --------------------------------------------------------------------------- #
#  Calculs de documents
# --------------------------------------------------------------------------- #
ITEM_SPEC = {"kind": F(choices=["service", "piece", "main_oeuvre"], default="service"),
             "description": F(req=True, max=250), "stock_item_id": F("id"),
             "qty": F("float", req=True, min=0.0001, default=1), "unit_price": F("float", min=0, default=0)}


def clean_items(raw):
    items = [clean(i, ITEM_SPEC) for i in (raw or []) if (i.get("description") or "").strip()]
    if not items:
        raise ApiError("Ajoutez au moins une ligne au document", 422, "validation", {"items": "Au moins une ligne requise"})
    return items


def calc(items, dtype, dvalue, tva):
    sub = money(sum(money(i["qty"] * i["unit_price"]) for i in items))
    dvalue = float(dvalue or 0)
    disc = money(sub * dvalue / 100) if dtype == "percent" else money(dvalue)
    disc = min(disc, sub)
    net = sub - disc
    tva_amount = money(net * float(tva or 0) / 100)
    return dict(subtotal=sub, discount_amount=disc, tva_amount=tva_amount, total=money(net + tva_amount))


def default_tva():
    try:
        return float(D.setting("tva_rate", "0"))
    except ValueError:
        return 0.0


def _discount_state(calc_, can_approve):
    """Remise supérieure au seuil → autorisation d'un responsable nécessaire."""
    if calc_["discount_amount"] <= 0:
        return "none", None
    pct = calc_["discount_amount"] / calc_["subtotal"] * 100 if calc_["subtotal"] else 0
    try:
        thr = float(D.setting("discount_threshold", "10"))
    except ValueError:
        thr = 10
    if pct <= thr:
        return "approved", None
    return ("approved", g.user["id"]) if can_approve else ("pending", None)


DOC_SPEC = {"client_id": F("id", req=True), "vehicle_id": F("id"), "work_order_id": F("id"),
            "issue_date": F("date", default=today()), "discount_type": F(choices=["percent", "amount"], default="percent"),
            "discount_value": F("float", min=0, default=0), "tva_rate": F("float", min=0), "payment_terms": F(max=500),
            "notes": F(max=1500)}
INV_SPEC = {**DOC_SPEC, "due_date": F("date")}
PRO_SPEC = {**DOC_SPEC, "valid_until": F("date"), "diagnostic_id": F("id")}


def _check_links(d):
    if d.get("vehicle_id"):
        v = D.one("SELECT client_id FROM vehicles WHERE id=? AND deleted_at IS NULL", (d["vehicle_id"],))
        if not v:
            raise ApiError("Véhicule introuvable", 422, "validation", {"vehicle_id": "Véhicule introuvable"})
        if d.get("client_id") and v["client_id"] != d["client_id"]:
            raise ApiError("Ce véhicule n'appartient pas à ce client", 422, "validation", {"vehicle_id": "Véhicule incompatible avec le client"})
    if d.get("client_id") and not D.one("SELECT id FROM clients WHERE id=? AND deleted_at IS NULL", (d["client_id"],)):
        raise ApiError("Client introuvable", 422, "validation", {"client_id": "Client introuvable"})


# --------------------------------------------------------------------------- #
#  Stock lié aux factures
# --------------------------------------------------------------------------- #
def _release_stock(iid, number, reason):
    for it in D.q("SELECT stock_item_id, qty FROM invoice_items WHERE invoice_id=? AND stock_item_id IS NOT NULL", (iid,)):
        stock_move(it["stock_item_id"], "entree", it["qty"], f"{reason} {number}", "invoice", iid)


def _consume_stock(iid, number):
    for it in D.q("SELECT stock_item_id, qty FROM invoice_items WHERE invoice_id=? AND stock_item_id IS NOT NULL", (iid,)):
        stock_move(it["stock_item_id"], "sortie", it["qty"], f"Facture {number}", "invoice", iid)


def _insert_items(table, fk, did, items):
    for pos, it in enumerate(items):
        D.ex(f"INSERT INTO {table}({fk},position,kind,description,stock_item_id,qty,unit_price,total) VALUES(?,?,?,?,?,?,?,?)",
             (did, pos, it["kind"], it["description"], it.get("stock_item_id"), it["qty"], it["unit_price"], money(it["qty"] * it["unit_price"])))


# --------------------------------------------------------------------------- #
#  Factures
# --------------------------------------------------------------------------- #
INV_SQL = """SELECT t.*, c.name client_name, c.phone client_phone, c.whatsapp client_whatsapp, c.email client_email,
  v.plate, v.brand, v.model, w.number work_order_number, p.number proforma_number, o.number origin_number,
  (SELECT group_concat(a.number) FROM invoices a WHERE a.origin_invoice_id=t.id AND a.deleted_at IS NULL) credit_notes
  FROM invoices t JOIN clients c ON c.id=t.client_id LEFT JOIN vehicles v ON v.id=t.vehicle_id
  LEFT JOIN work_orders w ON w.id=t.work_order_id LEFT JOIN proformas p ON p.id=t.proforma_id
  LEFT JOIN invoices o ON o.id=t.origin_invoice_id"""


def inv_enrich(row):
    row["overdue"] = bool(row["status"] in ("emise", "partielle") and row["due_date"] and row["due_date"] < today())


def inv_detail(row):
    iid = row["id"]
    row["items"] = D.q("SELECT * FROM invoice_items WHERE invoice_id=? ORDER BY position, id", (iid,))
    row["payments"] = [dict(p, proof_url=file_url(p["proof_file"])) for p in D.q(
        """SELECT p.*, u.full_name received_by_name FROM payments p LEFT JOIN users u ON u.id=p.received_by
           WHERE p.invoice_id=? ORDER BY p.paid_at, p.id""", (iid,))]
    row["credit_note_list"] = D.q("SELECT id, number, total, issue_date FROM invoices WHERE origin_invoice_id=? AND deleted_at IS NULL", (iid,))
    row["signatures"] = [dict(s, url=file_url(s["file"])) for s in D.q("SELECT * FROM signatures WHERE doc_type='invoice' AND doc_id=?", (iid,))]
    row["can_edit"] = row["paid_amount"] <= 0 and row["status"] not in ("annulee", "avoir")


Res("invoices", "invoices", "invoices", {}, INV_SQL,
    search=["t.number", "c.name", "v.plate", "c.phone"], order="t.issue_date DESC, t.id DESC",
    filters={"status": "t.status = {}", "kind": "t.kind = {}", "client_id": "t.client_id = {}", "vehicle_id": "t.vehicle_id = {}",
             "from": "t.issue_date >= {}", "to": "t.issue_date <= {}"},
    sorts={"number": "t.id", "date": "t.issue_date", "total": "t.total", "client": "c.name", "balance": "t.balance"},
    enrich=inv_enrich, detail=inv_detail, no_write=True, label="Facture", title="Factures",
    export=[("N°", "number"), ("Type", "kind"), ("Date", "issue_date"), ("Client", "client_name"), ("Véhicule", "plate"),
            ("Sous-total", "subtotal"), ("Remise", "discount_amount"), ("TVA", "tva_amount"), ("Total", "total"),
            ("Payé", "paid_amount"), ("Solde", "balance"), ("Statut", "status")])


def recalc_invoice(iid):
    inv = D.one("SELECT * FROM invoices WHERE id=?", (iid,))
    paid = money(D.val("SELECT COALESCE(SUM(amount),0) FROM payments WHERE invoice_id=? AND voided_at IS NULL", (iid,), 0))
    if inv["kind"] == "avoir":
        D.ex("UPDATE invoices SET paid_amount=0, balance=0, status='avoir', updated_at=? WHERE id=?", (_ts(), iid))
        return
    bal = money(inv["total"] - paid)
    if inv["status"] == "annulee":
        status = "annulee"
    elif bal <= 0.005:
        status = "payee"
    elif paid > 0:
        status = "partielle"
    else:
        status = "emise"
    D.ex("UPDATE invoices SET paid_amount=?, balance=?, status=?, updated_at=? WHERE id=?", (paid, max(bal, 0), status, _ts(), iid))


def create_invoice(d, items, *, proforma_id=None, kind="facture", origin=None):
    c = calc(items, d.get("discount_type", "percent"), d.get("discount_value", 0), d.get("tva_rate"))
    dstate, dby = _discount_state(c, can("discounts.approve"))
    number = D.next_number("AVO" if kind == "avoir" else "FAC")
    iid = D.ex("""INSERT INTO invoices(number,kind,client_id,vehicle_id,work_order_id,proforma_id,origin_invoice_id,issue_date,due_date,
                  subtotal,discount_type,discount_value,discount_amount,discount_status,discount_approved_by,tva_rate,tva_amount,total,
                  balance,status,payment_terms,notes,created_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (number, kind, d["client_id"], d.get("vehicle_id"), d.get("work_order_id"), proforma_id, origin,
                d.get("issue_date") or today(), d.get("due_date"), c["subtotal"], d.get("discount_type", "percent"),
                d.get("discount_value", 0), c["discount_amount"], dstate, dby, d.get("tva_rate") or 0, c["tva_amount"], c["total"],
                c["total"] if kind == "facture" else 0, "emise" if kind == "facture" else "avoir",
                d.get("payment_terms"), d.get("notes"), g.user["id"]))
    _insert_items("invoice_items", "invoice_id", iid, items)
    if kind == "facture":
        _consume_stock(iid, number)
    audit("invoice_created", "invoices", iid, {"number": number, "total": c["total"], "kind": kind})
    return iid


def _body_with_defaults(spec):
    body = request.get_json(silent=True) or {}
    data = clean(body, spec)
    if data.get("tva_rate") is None:
        data["tva_rate"] = default_tva()
    if not data.get("payment_terms"):
        data["payment_terms"] = D.setting("payment_terms")
    _check_links(data)
    return body, data


@bp.post("/api/invoices")
@need("invoices.write")
def invoice_create():
    body, data = _body_with_defaults(INV_SPEC)
    iid = create_invoice(data, clean_items(body.get("items")))
    return _row_full(RES["invoices"], iid), 201


@bp.put("/api/invoices/<int:iid>")
@need("invoices.write")
def invoice_update(iid):
    inv = _row(RES["invoices"], iid)
    if inv["status"] in ("annulee", "avoir"):
        raise ApiError("Cette facture n'est plus modifiable.", 409)
    body = request.get_json(silent=True) or {}
    if inv["paid_amount"] > 0:
        # facture encaissée : seuls les champs non financiers restent modifiables
        if "items" in body or any(k in body for k in ("client_id", "discount_value", "discount_type", "tva_rate")):
            raise ApiError("Facture encaissée (totalement ou partiellement) : les montants ne peuvent plus changer. "
                           "Émettez un avoir pour la corriger.", 409, "frozen")
        data = clean(body, {k: INV_SPEC[k] for k in ("due_date", "payment_terms", "notes")}, partial=True)
        if data:
            D.ex(f"UPDATE invoices SET {','.join(c + '=?' for c in data)}, updated_at=? WHERE id=?", (*data.values(), _ts(), iid))
        audit("invoice_updated", "invoices", iid, data)
        return _row_full(RES["invoices"], iid)
    merged = {**{k: inv[k] for k in ("client_id", "vehicle_id", "work_order_id", "issue_date", "due_date", "discount_type",
                                      "discount_value", "tva_rate", "payment_terms", "notes")}, **clean(body, INV_SPEC, partial=True)}
    _check_links(merged)
    items = clean_items(body["items"]) if "items" in body else [
        {k: i[k] for k in ("kind", "description", "stock_item_id", "qty", "unit_price")} for i in D.q("SELECT * FROM invoice_items WHERE invoice_id=?", (iid,))]
    c = calc(items, merged["discount_type"], merged["discount_value"], merged["tva_rate"])
    dstate, dby = _discount_state(c, can("discounts.approve"))
    _release_stock(iid, inv["number"], "Rectification")
    D.ex("DELETE FROM invoice_items WHERE invoice_id=?", (iid,))
    _insert_items("invoice_items", "invoice_id", iid, items)
    _consume_stock(iid, inv["number"])
    D.ex("""UPDATE invoices SET client_id=?,vehicle_id=?,work_order_id=?,issue_date=?,due_date=?,discount_type=?,discount_value=?,
            tva_rate=?,payment_terms=?,notes=?,subtotal=?,discount_amount=?,discount_status=?,discount_approved_by=?,tva_amount=?,total=?,
            balance=?,updated_at=? WHERE id=?""",
         (merged["client_id"], merged.get("vehicle_id"), merged.get("work_order_id"), merged["issue_date"], merged.get("due_date"),
          merged["discount_type"], merged["discount_value"], merged["tva_rate"], merged.get("payment_terms"), merged.get("notes"),
          c["subtotal"], c["discount_amount"], dstate, dby, c["tva_amount"], c["total"], c["total"], _ts(), iid))
    audit("invoice_updated", "invoices", iid, {"total": c["total"]})
    return _row_full(RES["invoices"], iid)


@bp.post("/api/invoices/<int:iid>/cancel")
@need("invoices.cancel")
def invoice_cancel(iid):
    inv = _row(RES["invoices"], iid)
    reason = clean(request.get_json(silent=True), {"reason": F(req=True, max=300)})["reason"]
    if inv["status"] in ("annulee", "avoir"):
        raise ApiError("Cette facture est déjà annulée.", 409)
    if inv["paid_amount"] > 0:
        raise ApiError("Facture encaissée : émettez un avoir (ou annulez d'abord les paiements).", 409, "frozen")
    _release_stock(iid, inv["number"], "Annulation")
    D.ex("UPDATE invoices SET status='annulee', balance=0, cancel_reason=?, cancelled_by=?, cancelled_at=?, updated_at=? WHERE id=?",
         (reason, g.user["id"], _ts(), _ts(), iid))
    audit("invoice_cancelled", "invoices", iid, {"number": inv["number"], "reason": reason})
    return _row_full(RES["invoices"], iid)


@bp.delete("/api/invoices/<int:iid>")
@need("invoices.delete")
def invoice_delete(iid):
    inv = _row(RES["invoices"], iid)
    reason = clean(request.get_json(silent=True) or request.args, {"reason": F(req=True, max=300)})["reason"]
    if D.val("SELECT count(*) FROM payments WHERE invoice_id=? AND voided_at IS NULL", (iid,), 0):
        raise ApiError("Des paiements sont enregistrés : suppression impossible (annulez-les ou émettez un avoir).", 409, "frozen")
    if D.val("SELECT count(*) FROM invoices WHERE origin_invoice_id=? AND deleted_at IS NULL", (iid,), 0):
        raise ApiError("Un avoir est lié à cette facture.", 409)
    if inv["status"] not in ("annulee", "avoir"):
        _release_stock(iid, inv["number"], "Suppression")
    D.ex("UPDATE invoices SET deleted_at=?, deleted_reason=?, deleted_by=?, status=CASE WHEN status='avoir' THEN status ELSE 'annulee' END WHERE id=?",
         (_ts(), reason, g.user["id"], iid))
    D.ex("UPDATE proformas SET status='valide', invoice_id=NULL WHERE invoice_id=?", (iid,))
    audit("invoice_deleted", "invoices", iid, {"number": inv["number"], "reason": reason})
    return {"ok": True}


@bp.post("/api/invoices/<int:iid>/approve-discount")
@need("discounts.approve")
def invoice_approve_discount(iid):
    inv = _row(RES["invoices"], iid)
    if inv["discount_status"] != "pending":
        raise ApiError("Aucune remise en attente", 409)
    D.ex("UPDATE invoices SET discount_status='approved', discount_approved_by=? WHERE id=?", (g.user["id"], iid))
    audit("discount_approved", "invoices", iid, {"amount": inv["discount_amount"]})
    return _row_full(RES["invoices"], iid)


@bp.post("/api/invoices/<int:iid>/credit-note")
@need("invoices.credit")
def invoice_credit(iid):
    inv = _row(RES["invoices"], iid)
    body = request.get_json(silent=True) or {}
    reason = clean(body, {"reason": F(req=True, max=300)})["reason"]
    if inv["kind"] != "facture" or inv["status"] == "annulee":
        raise ApiError("Un avoir ne peut être émis que sur une facture valide.", 409)
    if body.get("items"):
        items = clean_items(body["items"])
        c0 = calc(items, "amount", 0, inv["tva_rate"])
    else:
        items = [{k: i[k] for k in ("kind", "description", "stock_item_id", "qty", "unit_price")} for i in D.q("SELECT * FROM invoice_items WHERE invoice_id=?", (iid,))]
        c0 = {"total": inv["total"]}
    already = money(-D.val("SELECT COALESCE(SUM(total),0) FROM invoices WHERE origin_invoice_id=? AND deleted_at IS NULL", (iid,), 0))
    if body.get("items"):
        if money(c0["total"] + already) > money(inv["total"]) + 0.005:
            raise ApiError("Le montant de l'avoir dépasse celui de la facture.", 422)
    elif already > 0:
        raise ApiError("Un avoir existe déjà pour cette facture.", 409)
    neg = [{**i, "unit_price": -i["unit_price"], "stock_item_id": None} for i in items]
    d = dict(client_id=inv["client_id"], vehicle_id=inv["vehicle_id"], work_order_id=inv["work_order_id"], issue_date=today(),
             discount_type=inv["discount_type"] if not body.get("items") else "amount",
             discount_value=inv["discount_value"] if not body.get("items") else 0, tva_rate=inv["tva_rate"],
             notes=f"Avoir sur facture {inv['number']} — {reason}")
    # calcul avec montants négatifs (remise négative incluse)
    sub = money(sum(money(i["qty"] * i["unit_price"]) for i in neg))
    disc = money(sub * float(d["discount_value"]) / 100) if d["discount_type"] == "percent" else 0
    net = sub - disc
    tva = money(net * float(d["tva_rate"] or 0) / 100)
    number = D.next_number("AVO")
    aid = D.ex("""INSERT INTO invoices(number,kind,client_id,vehicle_id,work_order_id,origin_invoice_id,issue_date,subtotal,discount_type,
                  discount_value,discount_amount,discount_status,tva_rate,tva_amount,total,balance,status,notes,created_by)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (number, "avoir", d["client_id"], d["vehicle_id"], d["work_order_id"], iid, d["issue_date"], sub, d["discount_type"],
                d["discount_value"], disc, "none", d["tva_rate"], tva, money(net + tva), 0, "avoir", d["notes"], g.user["id"]))
    _insert_items("invoice_items", "invoice_id", aid, neg)
    audit("credit_note_created", "invoices", aid, {"number": number, "origin": inv["number"], "total": money(net + tva), "reason": reason})
    return _row_full(RES["invoices"], aid), 201


# --- Paiements ------------------------------------------------------------- #
def assert_day_open(method, day):
    if method == "Espèces" and D.one("SELECT id FROM cash_registers WHERE reg_date=? AND status='cloturee'", (day,)):
        raise ApiError(f"La caisse du {fmt_date(day)} est clôturée : choisissez une autre date ou demandez sa réouverture.", 409, "cash_closed")


def add_payment(iid, d):
    inv = D.one("SELECT * FROM invoices WHERE id=? AND deleted_at IS NULL", (iid,))
    if not inv:
        raise ApiError("Facture introuvable", 404)
    if inv["kind"] != "facture" or inv["status"] == "annulee":
        raise ApiError("Cette facture n'accepte pas de paiement.", 409)
    if inv["discount_status"] == "pending":
        raise ApiError("La remise doit d'abord être autorisée par un responsable.", 409, "discount_pending")
    if d["amount"] <= 0:
        raise ApiError("Le montant doit être positif", 422, "validation", {"amount": "Montant invalide"})
    if d["amount"] > inv["balance"] + 0.005:
        raise ApiError(f"Le montant dépasse le solde restant ({inv['balance']:,.2f}).", 422, "validation", {"amount": "Supérieur au solde"})
    d["paid_at"] = d.get("paid_at") or today()
    if d["paid_at"] > today():
        raise ApiError("La date de paiement ne peut pas être dans le futur", 422, "validation", {"paid_at": "Date future"})
    assert_day_open(d["method"], d["paid_at"])
    pid = D.ex("INSERT INTO payments(invoice_id,amount,method,reference,paid_at,received_by,proof_file) VALUES(?,?,?,?,?,?,?)",
               (iid, d["amount"], d["method"], d.get("reference"), d["paid_at"], g.user["id"], d.get("proof_file")))
    recalc_invoice(iid)
    audit("payment_added", "payments", pid, {"invoice": inv["number"], "amount": d["amount"], "method": d["method"]})
    return pid


PAY_SPEC = {"amount": F("float", req=True, min=0.01), "method": F(req=True, choices=METHODS, default="Espèces"),
            "reference": F(max=80), "paid_at": F("date"), "proof_file": F(max=80)}


@bp.post("/api/invoices/<int:iid>/payments")
@need("payments.write")
def payment_create(iid):
    add_payment(iid, clean(request.get_json(silent=True), PAY_SPEC))
    return _row_full(RES["invoices"], iid), 201


Res("payments", "payments", "payments", {}, """SELECT t.*, i.number invoice_number, i.total invoice_total, c.name client_name,
    u.full_name received_by_name FROM payments t JOIN invoices i ON i.id=t.invoice_id JOIN clients c ON c.id=i.client_id
    LEFT JOIN users u ON u.id=t.received_by""",
    search=["i.number", "c.name", "t.reference"], order="t.paid_at DESC, t.id DESC", soft=False,
    filters={"method": "t.method = {}", "from": "t.paid_at >= {}", "to": "t.paid_at <= {}", "voided": "(t.voided_at IS NOT NULL) = {}",
             "invoice_id": "t.invoice_id = {}"},
    files=("proof_file",), no_write=True, label="Paiement", title="Paiements",
    export=[("Date", "paid_at"), ("Facture", "invoice_number"), ("Client", "client_name"), ("Montant", "amount"),
            ("Mode", "method"), ("Référence", "reference"), ("Reçu par", "received_by_name"), ("Annulé le", "voided_at")])


@bp.post("/api/payments/<int:pid>/void")
@need("payments.void")
def payment_void(pid):
    p = D.one("SELECT * FROM payments WHERE id=?", (pid,))
    if not p or p["voided_at"]:
        raise ApiError("Paiement introuvable ou déjà annulé", 404)
    reason = clean(request.get_json(silent=True), {"reason": F(req=True, max=300)})["reason"]
    assert_day_open(p["method"], p["paid_at"])
    D.ex("UPDATE payments SET voided_at=?, void_reason=?, voided_by=? WHERE id=?", (_ts(), reason, g.user["id"], pid))
    recalc_invoice(p["invoice_id"])
    audit("payment_voided", "payments", pid, {"amount": p["amount"], "reason": reason})
    return {"ok": True}


# --- Facture express depuis un reçu de diagnostic ------------------------- #
@bp.post("/api/receipts/<int:rid>/collect")
@need("payments.write", "invoices.write")
def receipt_collect(rid):
    r = D.one("SELECT r.*, d.client_id, d.vehicle_id, d.number dn FROM receipts r JOIN diagnostics d ON d.id=r.diagnostic_id WHERE r.id=?", (rid,))
    if not r:
        raise ApiError("Reçu introuvable", 404)
    if r["paid"]:
        raise ApiError("Ce reçu est déjà encaissé", 409)
    if r["fee"] <= 0:
        raise ApiError("Les frais de diagnostic sont à 0", 422)
    d = clean(request.get_json(silent=True), {"method": F(choices=METHODS, default="Espèces"), "reference": F(max=80)})
    iid = create_invoice(dict(client_id=r["client_id"], vehicle_id=r["vehicle_id"], tva_rate=default_tva(), issue_date=today(),
                              payment_terms=D.setting("payment_terms"), notes=f"Frais de diagnostic — {r['dn']}"),
                         [dict(kind="service", description=f"Frais de diagnostic ({r['dn']})", qty=1, unit_price=r["fee"])])
    inv = D.one("SELECT total FROM invoices WHERE id=?", (iid,))
    add_payment(iid, dict(amount=inv["total"], method=d["method"], reference=d.get("reference"), paid_at=today()))
    D.ex("UPDATE receipts SET paid=1, payment_method=?, invoice_id=? WHERE id=?", (d["method"], iid, rid))
    audit("receipt_collected", "receipts", rid, {"invoice": iid})
    return {"invoice_id": iid}


# --------------------------------------------------------------------------- #
#  Factures pro forma
# --------------------------------------------------------------------------- #
PRO_SQL = """SELECT t.*, c.name client_name, c.phone client_phone, c.whatsapp client_whatsapp, c.email client_email,
  v.plate, v.brand, v.model, i.number invoice_number, d.number diagnostic_number, w.number work_order_number
  FROM proformas t JOIN clients c ON c.id=t.client_id LEFT JOIN vehicles v ON v.id=t.vehicle_id
  LEFT JOIN invoices i ON i.id=t.invoice_id LEFT JOIN diagnostics d ON d.id=t.diagnostic_id
  LEFT JOIN work_orders w ON w.id=t.work_order_id"""


def pro_enrich(row):
    row["expired"] = bool(row["status"] in ("brouillon", "envoye", "valide") and row["valid_until"] and row["valid_until"] < today())


def pro_detail(row):
    row["items"] = D.q("SELECT * FROM proforma_items WHERE proforma_id=? ORDER BY position, id", (row["id"],))
    row["signatures"] = [dict(s, url=file_url(s["file"])) for s in D.q("SELECT * FROM signatures WHERE doc_type='proforma' AND doc_id=?", (row["id"],))]


Res("proformas", "proformas", "proformas", {}, PRO_SQL, search=["t.number", "c.name", "v.plate"],
    order="t.issue_date DESC, t.id DESC", filters={"status": "t.status = {}", "client_id": "t.client_id = {}",
                                                    "from": "t.issue_date >= {}", "to": "t.issue_date <= {}"},
    enrich=pro_enrich, detail=pro_detail, no_write=True, label="Pro forma", title="Pro forma",
    export=[("N°", "number"), ("Date", "issue_date"), ("Valide jusqu'au", "valid_until"), ("Client", "client_name"),
            ("Véhicule", "plate"), ("Total", "total"), ("Statut", "status")])


def create_proforma(d, items):
    c = calc(items, d.get("discount_type", "percent"), d.get("discount_value", 0), d.get("tva_rate"))
    issue = d.get("issue_date") or today()
    try:
        days = int(float(D.setting("proforma_validity_days", "15")))
    except ValueError:
        days = 15
    number = D.next_number("PRO")
    pid = D.ex("""INSERT INTO proformas(number,client_id,vehicle_id,work_order_id,diagnostic_id,issue_date,valid_until,subtotal,discount_type,
                  discount_value,discount_amount,tva_rate,tva_amount,total,status,payment_terms,notes,created_by)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,'brouillon',?,?,?)""",
               (number, d["client_id"], d.get("vehicle_id"), d.get("work_order_id"), d.get("diagnostic_id"), issue,
                d.get("valid_until") or add_days(issue, days), c["subtotal"], d.get("discount_type", "percent"), d.get("discount_value", 0),
                c["discount_amount"], d.get("tva_rate") or 0, c["tva_amount"], c["total"], d.get("payment_terms"), d.get("notes"), g.user["id"]))
    _insert_items("proforma_items", "proforma_id", pid, items)
    audit("proforma_created", "proformas", pid, {"number": number, "total": c["total"]})
    return pid


@bp.post("/api/proformas")
@need("proformas.write")
def proforma_create():
    body, data = _body_with_defaults(PRO_SPEC)
    return _row_full(RES["proformas"], create_proforma(data, clean_items(body.get("items")))), 201


@bp.put("/api/proformas/<int:pid>")
@need("proformas.write")
def proforma_update(pid):
    pro = _row(RES["proformas"], pid)
    if pro["status"] == "converti":
        raise ApiError("Ce pro forma est converti en facture : il n'est plus modifiable.", 409)
    body = request.get_json(silent=True) or {}
    merged = {**{k: pro[k] for k in ("client_id", "vehicle_id", "work_order_id", "diagnostic_id", "issue_date", "valid_until", "discount_type",
                                      "discount_value", "tva_rate", "payment_terms", "notes")}, **clean(body, PRO_SPEC, partial=True)}
    _check_links(merged)
    items = clean_items(body["items"]) if "items" in body else [
        {k: i[k] for k in ("kind", "description", "stock_item_id", "qty", "unit_price")} for i in D.q("SELECT * FROM proforma_items WHERE proforma_id=?", (pid,))]
    c = calc(items, merged["discount_type"], merged["discount_value"], merged["tva_rate"])
    D.ex("DELETE FROM proforma_items WHERE proforma_id=?", (pid,))
    _insert_items("proforma_items", "proforma_id", pid, items)
    D.ex("""UPDATE proformas SET client_id=?,vehicle_id=?,work_order_id=?,diagnostic_id=?,issue_date=?,valid_until=?,discount_type=?,discount_value=?,
            tva_rate=?,payment_terms=?,notes=?,subtotal=?,discount_amount=?,tva_amount=?,total=?,updated_at=? WHERE id=?""",
         (merged["client_id"], merged.get("vehicle_id"), merged.get("work_order_id"), merged.get("diagnostic_id"), merged["issue_date"],
          merged.get("valid_until"), merged["discount_type"], merged["discount_value"], merged["tva_rate"], merged.get("payment_terms"),
          merged.get("notes"), c["subtotal"], c["discount_amount"], c["tva_amount"], c["total"], _ts(), pid))
    audit("proforma_updated", "proformas", pid, {"total": c["total"]})
    return _row_full(RES["proformas"], pid)


@bp.post("/api/proformas/<int:pid>/status")
@need("proformas.write")
def proforma_status(pid):
    pro = _row(RES["proformas"], pid)
    st = clean(request.get_json(silent=True), {"status": F(req=True, choices=["brouillon", "envoye", "valide", "refuse"])})["status"]
    if pro["status"] == "converti":
        raise ApiError("Ce pro forma est déjà converti.", 409)
    D.ex("UPDATE proformas SET status=?, updated_at=? WHERE id=?", (st, _ts(), pid))
    audit("proforma_status", "proformas", pid, {"status": st})
    return _row_full(RES["proformas"], pid)


@bp.post("/api/proformas/<int:pid>/convert")
@need("proformas.write", "invoices.write")
def proforma_convert(pid):
    pro = _row_full(RES["proformas"], pid)
    if pro["status"] == "converti":
        raise ApiError("Déjà converti en facture " + (pro["invoice_number"] or ""), 409)
    if pro["status"] != "valide":
        raise ApiError("Seul un pro forma validé par le client peut être converti.", 409, "not_validated")
    if pro["expired"]:
        raise ApiError("Ce pro forma est expiré : prolongez sa date de validité avant conversion.", 409, "expired")
    items = [{k: i[k] for k in ("kind", "description", "stock_item_id", "qty", "unit_price")} for i in pro["items"]]
    iid = create_invoice(dict(client_id=pro["client_id"], vehicle_id=pro["vehicle_id"], work_order_id=pro["work_order_id"], issue_date=today(),
                              due_date=add_days(today(), 7), discount_type=pro["discount_type"], discount_value=pro["discount_value"],
                              tva_rate=pro["tva_rate"], payment_terms=pro["payment_terms"], notes=pro["notes"]), items, proforma_id=pid)
    D.ex("UPDATE proformas SET status='converti', invoice_id=?, updated_at=? WHERE id=?", (iid, _ts(), pid))
    audit("proforma_converted", "proformas", pid, {"invoice": iid})
    return {"invoice_id": iid}


@bp.delete("/api/proformas/<int:pid>")
@need("proformas.write")
def proforma_delete(pid):
    pro = _row(RES["proformas"], pid)
    if pro["status"] == "converti":
        raise ApiError("Pro forma converti : suppression impossible.", 409)
    D.ex("UPDATE proformas SET deleted_at=? WHERE id=?", (_ts(), pid))
    audit("proforma_deleted", "proformas", pid, {"number": pro["number"]})
    return {"ok": True}


# --- Génération depuis ordre de travail / diagnostic ---------------------- #
def _wo_items(wid):
    wo = D.one("SELECT * FROM work_orders WHERE id=? AND deleted_at IS NULL", (wid,))
    if not wo:
        raise ApiError("Ordre de travail introuvable", 404)
    items = []
    if wo["labor_cost"] > 0:
        items.append(dict(kind="main_oeuvre", description="Main-d'œuvre — " + ((wo["planned_work"] or "intervention")[:120]), qty=1, unit_price=wo["labor_cost"]))
    for p in D.q("SELECT * FROM work_order_parts WHERE work_order_id=?", (wid,)):
        items.append(dict(kind="piece", description=p["description"], stock_item_id=p["stock_item_id"], qty=p["qty"], unit_price=p["unit_price"]))
    if not items:
        raise ApiError("Cet ordre de travail ne contient ni pièces ni main-d'œuvre chiffrées.", 422)
    return wo, items


@bp.post("/api/workorders/<int:wid>/to-proforma")
@need("proformas.write")
def wo_to_proforma(wid):
    wo, items = _wo_items(wid)
    pid = create_proforma(dict(client_id=wo["client_id"], vehicle_id=wo["vehicle_id"], work_order_id=wid, tva_rate=default_tva(),
                               payment_terms=D.setting("payment_terms")), items)
    return {"id": pid}


@bp.post("/api/workorders/<int:wid>/to-invoice")
@need("invoices.write")
def wo_to_invoice(wid):
    wo, items = _wo_items(wid)
    iid = create_invoice(dict(client_id=wo["client_id"], vehicle_id=wo["vehicle_id"], work_order_id=wid, tva_rate=default_tva(),
                              due_date=add_days(today(), 7), payment_terms=D.setting("payment_terms")), items)
    return {"id": iid}


@bp.post("/api/diagnostics/<int:did>/to-proforma")
@need("proformas.write")
def diag_to_proforma(did):
    dg = D.one("SELECT * FROM diagnostics WHERE id=? AND deleted_at IS NULL", (did,))
    if not dg:
        raise ApiError("Diagnostic introuvable", 404)
    items = []
    if dg["fee"] > 0:
        items.append(dict(kind="service", description=f"Frais de diagnostic ({dg['number']})", qty=1, unit_price=dg["fee"]))
    adv_parts = []
    try:
        adv_parts = (json.loads(dg["advanced"]) or {}).get("parts") or [] if dg["advanced"] else []
    except ValueError:
        pass
    for p in adv_parts:
        it = dict(kind="piece", description=p["description"][:240], qty=p.get("qty") or 1, unit_price=p.get("unit_price") or 0)
        if p.get("stock_item_id"):
            it["stock_item_id"] = p["stock_item_id"]
        items.append(it)
    if dg["advanced"]:
        items.append(dict(kind="main_oeuvre", description=f"Main-d'œuvre — contrôles et réparations suite au diagnostic {dg['number']}", qty=1, unit_price=0))
    else:
        items.append(dict(kind="service", description=("Travaux recommandés : " + (dg["recommended_solutions"] or "à chiffrer"))[:240], qty=1, unit_price=0))
    pid = create_proforma(dict(client_id=dg["client_id"], vehicle_id=dg["vehicle_id"], work_order_id=dg["work_order_id"], diagnostic_id=did,
                               tva_rate=default_tva(), payment_terms=D.setting("payment_terms")), items)
    return {"id": pid}


# --------------------------------------------------------------------------- #
#  Dépenses
# --------------------------------------------------------------------------- #
Res("expenses", "expenses", "expenses", {}, """SELECT t.*, u.full_name created_by_name, s.name supplier_name FROM expenses t
    LEFT JOIN users u ON u.id=t.created_by LEFT JOIN suppliers s ON s.id=t.supplier_id""",
    search=["t.description", "t.category", "t.reference", "s.name"], order="t.expense_date DESC, t.id DESC", soft=False,
    filters={"category": "t.category = {}", "method": "t.method = {}", "from": "t.expense_date >= {}", "to": "t.expense_date <= {}",
             "voided": "(t.voided_at IS NOT NULL) = {}"}, files=("proof_file",), no_write=True, label="Dépense", title="Dépenses",
    export=[("Date", "expense_date"), ("Catégorie", "category"), ("Description", "description"), ("Montant", "amount"),
            ("Mode", "method"), ("Fournisseur", "supplier_name"), ("Saisi par", "created_by_name"), ("Annulée le", "voided_at")])

EXP_SPEC = {"category": F(req=True, choices=EXPENSE_CATEGORIES), "description": F(req=True, max=250),
            "amount": F("float", req=True, min=0.01), "method": F(choices=METHODS, default="Espèces"),
            "expense_date": F("date", req=True, default=today()), "supplier_id": F("id"), "reference": F(max=80), "proof_file": F(max=80)}


def add_expense(d, user_id):
    assert_day_open(d["method"], d["expense_date"])
    if d["expense_date"] > today():
        raise ApiError("La date ne peut pas être dans le futur", 422, "validation", {"expense_date": "Date future"})
    eid = D.ex("INSERT INTO expenses(category,description,amount,method,expense_date,supplier_id,reference,proof_file,created_by,validated_by) VALUES(?,?,?,?,?,?,?,?,?,?)",
               (d["category"], d["description"], d["amount"], d["method"], d["expense_date"], d.get("supplier_id"), d.get("reference"),
                d.get("proof_file"), user_id, user_id))
    audit("expense_added", "expenses", eid, {"amount": d["amount"], "category": d["category"]})
    return eid


@bp.post("/api/expenses")
@need("expenses.write")
def expense_create():
    eid = add_expense(clean(request.get_json(silent=True), EXP_SPEC), g.user["id"])
    return _row(RES["expenses"], eid), 201


@bp.post("/api/expenses/<int:eid>/void")
@need("expenses.void")
def expense_void(eid):
    e = D.one("SELECT * FROM expenses WHERE id=?", (eid,))
    if not e or e["voided_at"]:
        raise ApiError("Dépense introuvable ou déjà annulée", 404)
    reason = clean(request.get_json(silent=True), {"reason": F(req=True, max=300)})["reason"]
    assert_day_open(e["method"], e["expense_date"])
    D.ex("UPDATE expenses SET voided_at=?, void_reason=?, voided_by=? WHERE id=?", (_ts(), reason, g.user["id"], eid))
    audit("expense_voided", "expenses", eid, {"amount": e["amount"], "reason": reason})
    return {"ok": True}


@bp.get("/api/finance/meta")
def finance_meta():
    return {"methods": METHODS, "expense_categories": EXPENSE_CATEGORIES}


# --------------------------------------------------------------------------- #
#  Caisse
# --------------------------------------------------------------------------- #
def _cash_sums(day_from=None, day_to=None):
    """Entrées/sorties en espèces entre deux dates (bornes incluses)."""
    pin = D.val("SELECT COALESCE(SUM(amount),0) FROM payments WHERE method='Espèces' AND voided_at IS NULL AND paid_at>=? AND paid_at<=?", (day_from, day_to), 0)
    pout = D.val("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE method='Espèces' AND voided_at IS NULL AND expense_date>=? AND expense_date<=?", (day_from, day_to), 0)
    return money(pin), money(pout)


def _opening(day):
    last = D.one("SELECT reg_date, counted_balance FROM cash_registers WHERE reg_date<? AND status='cloturee' ORDER BY reg_date DESC LIMIT 1", (day,))
    start = add_days(last["reg_date"], 1) if last else "0000-01-01"
    base = last["counted_balance"] if last else 0
    i, o = _cash_sums(start, add_days(day, -1))
    return money(base + i - o)


@bp.get("/api/cash")
@need("cash.read")
def cash_get():
    day = request.args.get("date") or today()
    reg = D.one("SELECT r.*, u.full_name closed_by_name FROM cash_registers r LEFT JOIN users u ON u.id=r.closed_by WHERE r.reg_date=?", (day,))
    cin, cout = _cash_sums(day, day)
    opening = reg["opening_balance"] if reg else _opening(day)
    moves = D.q("""SELECT 'entree' kind, p.paid_at date, p.amount, 'Paiement ' || i.number || ' — ' || c.name label, p.reference
                   FROM payments p JOIN invoices i ON i.id=p.invoice_id JOIN clients c ON c.id=i.client_id
                   WHERE p.method='Espèces' AND p.voided_at IS NULL AND p.paid_at=?
                   UNION ALL SELECT 'sortie', e.expense_date, e.amount, e.category || ' — ' || e.description, e.reference FROM expenses e
                   WHERE e.method='Espèces' AND e.voided_at IS NULL AND e.expense_date=? ORDER BY 3 DESC""", (day, day))
    balances = {}
    for m in METHODS:
        i = D.val("SELECT COALESCE(SUM(amount),0) FROM payments WHERE method=? AND voided_at IS NULL", (m,), 0)
        o = D.val("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE method=? AND voided_at IS NULL", (m,), 0)
        balances[m] = {"in": money(i), "out": money(o), "balance": money(i - o)}
    history = D.q("SELECT r.*, u.full_name closed_by_name FROM cash_registers r LEFT JOIN users u ON u.id=r.closed_by ORDER BY reg_date DESC LIMIT 30")
    return {"date": day, "closed": bool(reg), "register": reg, "opening": opening, "cash_in": cin, "cash_out": cout,
            "expected": money(opening + cin - cout), "movements": moves, "balances": balances, "history": history}


@bp.post("/api/cash/close")
@need("cash.close")
def cash_close():
    d = clean(request.get_json(silent=True), {"date": F("date", req=True), "counted_balance": F("float", req=True, min=0), "notes": F(max=500)})
    if d["date"] > today():
        raise ApiError("Impossible de clôturer une journée future", 422)
    if D.one("SELECT id FROM cash_registers WHERE reg_date=?", (d["date"],)):
        raise ApiError("Cette journée est déjà clôturée", 409)
    opening = _opening(d["date"])
    cin, cout = _cash_sums(d["date"], d["date"])
    expected = money(opening + cin - cout)
    diff = money(d["counted_balance"] - expected)
    if abs(diff) > 0.005 and not d.get("notes"):
        raise ApiError("Un écart de caisse est constaté : expliquez-le dans les notes.", 422, "validation", {"notes": "Obligatoire en cas d'écart"})
    rid = D.ex("""INSERT INTO cash_registers(reg_date,opening_balance,cash_in,cash_out,expected_balance,counted_balance,difference,status,closed_by,closed_at,notes)
                  VALUES(?,?,?,?,?,?,?,'cloturee',?,?,?)""",
               (d["date"], opening, cin, cout, expected, d["counted_balance"], diff, g.user["id"], _ts(), d.get("notes")))
    audit("cash_closed", "cash_registers", rid, {"date": d["date"], "expected": expected, "counted": d["counted_balance"], "difference": diff})
    return {"id": rid, "difference": diff}


@bp.post("/api/cash/<day>/reopen")
@need("cash.reopen")
def cash_reopen(day):
    reg = D.one("SELECT * FROM cash_registers WHERE reg_date=?", (day,))
    if not reg:
        raise ApiError("Journée non clôturée", 404)
    if D.one("SELECT id FROM cash_registers WHERE reg_date>?", (day,)):
        raise ApiError("Rouvrez d'abord les journées plus récentes.", 409)
    D.ex("DELETE FROM cash_registers WHERE reg_date=?", (day,))
    audit("cash_reopened", "cash_registers", reg["id"], {"date": day})
    return {"ok": True}


# --------------------------------------------------------------------------- #
#  Achats fournisseurs
# --------------------------------------------------------------------------- #
Res("purchases", "purchases", "purchases", {}, """SELECT t.*, s.name supplier_name FROM purchases t JOIN suppliers s ON s.id=t.supplier_id""",
    search=["t.number", "s.name"], order="t.id DESC", soft=False, filters={"status": "t.status = {}"}, no_write=True,
    label="Achat", title="Achats",
    detail=lambda row: row.update(items=D.q("""SELECT pi.*, pi.qty*pi.unit_cost total, s.name stock_name FROM purchase_items pi
                                              LEFT JOIN stock_items s ON s.id=pi.stock_item_id WHERE pi.purchase_id=?""", (row["id"],))),
    export=[("N°", "number"), ("Date", "order_date"), ("Fournisseur", "supplier_name"), ("Total", "total"), ("Statut", "status")])

PUR_ITEM = {"stock_item_id": F("id"), "description": F(req=True, max=200), "qty": F("float", req=True, min=0.0001, default=1),
            "unit_cost": F("float", min=0, default=0)}


def _save_purchase(pid=None):
    body = request.get_json(silent=True) or {}
    d = clean(body, {"supplier_id": F("id", req=True), "order_date": F("date", req=True, default=today()), "notes": F(max=500)}, partial=pid is not None)
    items = [clean(i, PUR_ITEM) for i in body.get("items", []) if (i.get("description") or "").strip()] if ("items" in body or pid is None) else None
    if items is not None and not items:
        raise ApiError("Ajoutez au moins une ligne", 422, "validation", {"items": "Au moins une ligne"})
    if pid is None:
        d.update(number=D.next_number("ACH"), created_by=g.user["id"], total=money(sum(i["qty"] * i["unit_cost"] for i in items)))
        pid = D.ex(f"INSERT INTO purchases({','.join(d)}) VALUES({','.join('?' * len(d))})", list(d.values()))
    else:
        if items is not None:
            d["total"] = money(sum(i["qty"] * i["unit_cost"] for i in items))
        if d:
            D.ex(f"UPDATE purchases SET {','.join(c + '=?' for c in d)} WHERE id=?", (*d.values(), pid))
    if items is not None:
        D.ex("DELETE FROM purchase_items WHERE purchase_id=?", (pid,))
        for i in items:
            D.ex("INSERT INTO purchase_items(purchase_id,stock_item_id,description,qty,unit_cost) VALUES(?,?,?,?,?)",
                 (pid, i.get("stock_item_id"), i["description"], i["qty"], i["unit_cost"]))
    audit("purchase_saved", "purchases", pid)
    return _row_full(RES["purchases"], pid)


@bp.post("/api/purchases")
@need("purchases.write")
def purchase_create():
    return _save_purchase(), 201


@bp.put("/api/purchases/<int:pid>")
@need("purchases.write")
def purchase_update(pid):
    if _row(RES["purchases"], pid)["status"] != "commande":
        raise ApiError("Seule une commande en cours est modifiable.", 409)
    return _save_purchase(pid)


@bp.post("/api/purchases/<int:pid>/receive")
@need("purchases.write")
def purchase_receive(pid):
    p = _row_full(RES["purchases"], pid)
    if p["status"] != "commande":
        raise ApiError("Cette commande n'est plus en attente.", 409)
    d = clean(request.get_json(silent=True), {"record_expense": F("bool", default=0), "method": F(choices=METHODS, default="Espèces")})
    for it in p["items"]:
        if it["stock_item_id"]:
            stock_move(it["stock_item_id"], "entree", it["qty"], f"Réception {p['number']}", "purchase", pid, it["unit_cost"])
            D.ex("UPDATE stock_items SET cost_price=? WHERE id=?", (it["unit_cost"], it["stock_item_id"]))
    D.ex("UPDATE purchases SET status='recu', received_at=? WHERE id=?", (today(), pid))
    if d.get("record_expense") and can("expenses.write"):
        add_expense(dict(category="Achats pièces", description=f"Achat {p['number']} — {p['supplier_name']}", amount=p["total"],
                         method=d["method"], expense_date=today(), supplier_id=p["supplier_id"], reference=p["number"]), g.user["id"])
    audit("purchase_received", "purchases", pid, {"total": p["total"]})
    return _row_full(RES["purchases"], pid)


@bp.post("/api/purchases/<int:pid>/cancel")
@need("purchases.write")
def purchase_cancel(pid):
    if _row(RES["purchases"], pid)["status"] != "commande":
        raise ApiError("Seule une commande en cours peut être annulée.", 409)
    D.ex("UPDATE purchases SET status='annule' WHERE id=?", (pid,))
    audit("purchase_cancelled", "purchases", pid)
    return {"ok": True}


# --------------------------------------------------------------------------- #
#  Rapports
# --------------------------------------------------------------------------- #
def period_dates(ptype, ref=None):
    ref = datetime.strptime(ref or today(), "%Y-%m-%d").date()
    if ptype == "jour":
        return ref.isoformat(), ref.isoformat()
    if ptype == "semaine":
        s = ref - timedelta(days=ref.weekday())
        return s.isoformat(), (s + timedelta(days=6)).isoformat()
    if ptype == "mois":
        s = ref.replace(day=1)
        e = (s.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        return s.isoformat(), e.isoformat()
    if ptype == "annee":
        return f"{ref.year}-01-01", f"{ref.year}-12-31"
    raise ApiError("Période invalide")


def compute_report(df, dt):
    a = (df, dt)
    rev = money(D.val("SELECT COALESCE(SUM(p.amount),0) FROM payments p JOIN invoices i ON i.id=p.invoice_id WHERE p.voided_at IS NULL AND p.paid_at BETWEEN ? AND ?", a, 0))
    exp = money(D.val("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE voided_at IS NULL AND expense_date BETWEEN ? AND ?", a, 0))
    invoiced = money(D.val("SELECT COALESCE(SUM(total),0) FROM invoices WHERE deleted_at IS NULL AND status!='annulee' AND issue_date BETWEEN ? AND ?", a, 0))
    span = (datetime.strptime(dt, "%Y-%m-%d") - datetime.strptime(df, "%Y-%m-%d")).days
    fmt = "%Y-%m-%d" if span <= 62 else "%Y-%m"
    rs = {r["k"]: r["v"] for r in D.q(f"SELECT strftime('{fmt}', paid_at) k, SUM(amount) v FROM payments WHERE voided_at IS NULL AND paid_at BETWEEN ? AND ? GROUP BY k", a)}
    es = {r["k"]: r["v"] for r in D.q(f"SELECT strftime('{fmt}', expense_date) k, SUM(amount) v FROM expenses WHERE voided_at IS NULL AND expense_date BETWEEN ? AND ? GROUP BY k", a)}
    series = [{"label": k, "revenue": money(rs.get(k, 0)), "expenses": money(es.get(k, 0))} for k in sorted(set(rs) | set(es))]
    mech = D.q("""SELECT e.full_name name,
                  (SELECT count(*) FROM work_orders w WHERE w.mechanic_id=e.id AND w.deleted_at IS NULL AND w.received_at BETWEEN ? AND ?) assigned,
                  (SELECT count(*) FROM work_orders w WHERE w.mechanic_id=e.id AND w.deleted_at IS NULL AND w.finished_at BETWEEN ? AND ?) completed,
                  (SELECT COALESCE(SUM(w.labor_cost),0) FROM work_orders w WHERE w.mechanic_id=e.id AND w.deleted_at IS NULL AND w.finished_at BETWEEN ? AND ?) labor
                  FROM employees e WHERE e.kind IN ('mecanicien','chef_mecanicien') AND e.status='actif' ORDER BY completed DESC""", a * 3)
    works = D.q("""SELECT w.number, v.plate, c.name client, COALESCE(w.finished_at, w.delivered_at) done, w.status,
                   w.labor_cost + COALESCE((SELECT SUM(qty*unit_price) FROM work_order_parts p WHERE p.work_order_id=w.id),0) total
                   FROM work_orders w JOIN vehicles v ON v.id=w.vehicle_id JOIN clients c ON c.id=w.client_id
                   WHERE w.deleted_at IS NULL AND w.finished_at BETWEEN ? AND ? ORDER BY w.finished_at DESC LIMIT 40""", a)
    return {
        "from": df, "to": dt, "revenue": rev, "expenses": exp, "profit": money(rev - exp), "invoiced": invoiced,
        "invoices_count": D.val("SELECT count(*) FROM invoices WHERE deleted_at IS NULL AND kind='facture' AND status!='annulee' AND issue_date BETWEEN ? AND ?", a, 0),
        "unpaid": money(D.val("SELECT COALESCE(SUM(balance),0) FROM invoices WHERE deleted_at IS NULL AND status IN ('emise','partielle')", (), 0)),
        "by_method": D.q("SELECT p.method label, SUM(p.amount) value FROM payments p WHERE p.voided_at IS NULL AND p.paid_at BETWEEN ? AND ? GROUP BY p.method ORDER BY value DESC", a),
        "by_category": D.q("SELECT category label, SUM(amount) value FROM expenses WHERE voided_at IS NULL AND expense_date BETWEEN ? AND ? GROUP BY category ORDER BY value DESC", a),
        "series": series, "granularity": "jour" if fmt == "%Y-%m-%d" else "mois",
        "received": D.val("SELECT count(*) FROM work_orders WHERE deleted_at IS NULL AND received_at BETWEEN ? AND ?", a, 0),
        "finished": D.val("SELECT count(*) FROM work_orders WHERE deleted_at IS NULL AND finished_at BETWEEN ? AND ?", a, 0),
        "delivered": D.val("SELECT count(*) FROM work_orders WHERE deleted_at IS NULL AND delivered_at BETWEEN ? AND ?", a, 0),
        "maintenance": D.val("SELECT count(*) FROM maintenance_records WHERE deleted_at IS NULL AND service_date BETWEEN ? AND ?", a, 0),
        "diagnostics": D.val("SELECT count(*) FROM diagnostics WHERE deleted_at IS NULL AND diag_date BETWEEN ? AND ?", a, 0),
        "mechanics": mech, "works": works,
        "top_clients": D.q("""SELECT c.name label, SUM(i.total) value FROM invoices i JOIN clients c ON c.id=i.client_id
                              WHERE i.deleted_at IS NULL AND i.status NOT IN ('annulee') AND i.issue_date BETWEEN ? AND ?
                              GROUP BY c.id ORDER BY value DESC LIMIT 5""", a),
    }


@bp.get("/api/reports/preview")
@need("reports.read")
def report_preview():
    a = request.args
    if a.get("type") in ("jour", "semaine", "mois", "annee"):
        df, dt = period_dates(a["type"], a.get("ref"))
    else:
        d = clean({"from": a.get("from"), "to": a.get("to")}, {"from": F("date", req=True), "to": F("date", req=True)})
        df, dt = d["from"], d["to"]
    if df > dt:
        raise ApiError("La date de début doit précéder la date de fin", 422)
    return compute_report(df, dt)


@bp.get("/api/reports")
@need("reports.read")
def reports_list():
    return {"items": D.q("""SELECT r.id, r.number, r.period_type, r.date_from, r.date_to, r.title, r.created_at, u.full_name generated_by_name
                            FROM garage_reports r LEFT JOIN users u ON u.id=r.generated_by ORDER BY r.id DESC LIMIT 100""")}


@bp.post("/api/reports")
@need("reports.generate")
def report_create():
    body = request.get_json(silent=True) or {}
    ptype = body.get("period_type", "mois")
    if ptype in ("jour", "semaine", "mois", "annee"):
        df, dt = period_dates(ptype, body.get("ref"))
    else:
        d = clean(body, {"date_from": F("date", req=True), "date_to": F("date", req=True)})
        df, dt, ptype = d["date_from"], d["date_to"], "perso"
        if df > dt:
            raise ApiError("La date de début doit précéder la date de fin", 422)
    titles = {"jour": "Rapport journalier", "semaine": "Rapport hebdomadaire", "mois": "Rapport mensuel", "annee": "Rapport annuel", "perso": "Rapport de période"}
    data = compute_report(df, dt)
    rid = D.ex("INSERT INTO garage_reports(number,period_type,date_from,date_to,title,data_json,generated_by) VALUES(?,?,?,?,?,?,?)",
               (D.next_number("RAP"), ptype, df, dt, (body.get("title") or titles[ptype])[:120], json.dumps(data, ensure_ascii=False), g.user["id"]))
    audit("report_generated", "garage_reports", rid, {"from": df, "to": dt})
    return {"id": rid}, 201


@bp.get("/api/reports/<int:rid>")
@need("reports.read")
def report_get(rid):
    r = D.one("SELECT * FROM garage_reports WHERE id=?", (rid,))
    if not r:
        raise ApiError("Rapport introuvable", 404)
    r["data"] = json.loads(r.pop("data_json") or "{}")
    return r


# --------------------------------------------------------------------------- #
#  Tableau de bord
# --------------------------------------------------------------------------- #
@bp.get("/api/dashboard")
@need("dashboard.view")
def dashboard():
    t = today()
    month0, year0 = t[:7] + "-01", t[:4] + "-01-01"
    out = {
        "counts": {
            "clients": D.val("SELECT count(*) FROM clients WHERE deleted_at IS NULL", (), 0),
            "vehicles": D.val("SELECT count(*) FROM vehicles WHERE deleted_at IS NULL", (), 0),
            "in_repair": D.val("SELECT count(*) FROM work_orders WHERE deleted_at IS NULL AND status IN ('diagnostic','reparation')", (), 0),
            "waiting": D.val("SELECT count(*) FROM work_orders WHERE deleted_at IS NULL AND status IN ('receptionne','attente_pieces')", (), 0),
            "ready": D.val("SELECT count(*) FROM work_orders WHERE deleted_at IS NULL AND status='termine'", (), 0),
            "mechanics": D.val("SELECT count(*) FROM employees WHERE kind IN ('mecanicien','chef_mecanicien') AND status='actif'", (), 0),
            "trainees": D.val("SELECT count(*) FROM trainees WHERE status='actif'", (), 0),
        },
        "work_status": D.q("SELECT status label, count(*) value FROM work_orders WHERE deleted_at IS NULL AND status!='livre' GROUP BY status"),
        "activity": D.q("""SELECT received_at d, count(*) n FROM work_orders WHERE deleted_at IS NULL AND received_at>=date('now','-13 day')
                           GROUP BY received_at ORDER BY d"""),
        "service_mix": D.q("""SELECT service_type label, count(*) value FROM maintenance_records WHERE deleted_at IS NULL
                              AND service_date>=date('now','-180 day') GROUP BY service_type ORDER BY value DESC LIMIT 6"""),
    }
    if can("invoices.read"):
        out["invoices"] = {"paid": D.val("SELECT count(*) FROM invoices WHERE deleted_at IS NULL AND kind='facture' AND status='payee'", (), 0),
                           "unpaid": D.val("SELECT count(*) FROM invoices WHERE deleted_at IS NULL AND kind='facture' AND status IN ('emise','partielle')", (), 0)}
    if can("finance.view"):
        def s(sql, *a):
            return money(D.val(sql, a, 0))
        out["finance"] = {
            "ca_day": s("SELECT COALESCE(SUM(total),0) FROM invoices WHERE deleted_at IS NULL AND status!='annulee' AND issue_date=?", t),
            "ca_month": s("SELECT COALESCE(SUM(total),0) FROM invoices WHERE deleted_at IS NULL AND status!='annulee' AND issue_date>=?", month0),
            "ca_year": s("SELECT COALESCE(SUM(total),0) FROM invoices WHERE deleted_at IS NULL AND status!='annulee' AND issue_date>=?", year0),
            "in_day": s("SELECT COALESCE(SUM(amount),0) FROM payments WHERE voided_at IS NULL AND paid_at=?", t),
            "in_month": s("SELECT COALESCE(SUM(amount),0) FROM payments WHERE voided_at IS NULL AND paid_at>=?", month0),
            "in_year": s("SELECT COALESCE(SUM(amount),0) FROM payments WHERE voided_at IS NULL AND paid_at>=?", year0),
            "exp_day": s("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE voided_at IS NULL AND expense_date=?", t),
            "exp_month": s("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE voided_at IS NULL AND expense_date>=?", month0),
            "exp_year": s("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE voided_at IS NULL AND expense_date>=?", year0),
            "unpaid_total": s("SELECT COALESCE(SUM(balance),0) FROM invoices WHERE deleted_at IS NULL AND status IN ('emise','partielle')"),
        }
        f = out["finance"]
        f["profit_month"], f["profit_year"] = money(f["in_month"] - f["exp_month"]), money(f["in_year"] - f["exp_year"])
        months = []
        d0 = date.today().replace(day=1)
        for k in range(11, -1, -1):
            y, m = d0.year, d0.month - k
            while m <= 0:
                m, y = m + 12, y - 1
            months.append(f"{y}-{m:02d}")
        rv = {r["k"]: r["v"] for r in D.q("SELECT strftime('%Y-%m', paid_at) k, SUM(amount) v FROM payments WHERE voided_at IS NULL AND paid_at>=? GROUP BY k", (months[0] + "-01",))}
        ex_ = {r["k"]: r["v"] for r in D.q("SELECT strftime('%Y-%m', expense_date) k, SUM(amount) v FROM expenses WHERE voided_at IS NULL AND expense_date>=? GROUP BY k", (months[0] + "-01",))}
        out["monthly"] = [{"label": m, "revenue": money(rv.get(m, 0)), "expenses": money(ex_.get(m, 0))} for m in months]
        out["expense_mix"] = D.q("SELECT category label, SUM(amount) value FROM expenses WHERE voided_at IS NULL AND expense_date>=? GROUP BY category ORDER BY value DESC LIMIT 6", (month0,))
    recent = []
    if can("invoices.read"):
        recent += [dict(kind="invoice", at=r["created_at"], text=f"Facture {r['number']} — {r['client_name']}", amount=r["total"], link=f"#/invoices?open={r['id']}")
                   for r in D.q("SELECT i.id,i.number,i.total,i.created_at,c.name client_name FROM invoices i JOIN clients c ON c.id=i.client_id WHERE i.deleted_at IS NULL AND i.kind='facture' ORDER BY i.id DESC LIMIT 6")]
    if can("payments.read"):
        recent += [dict(kind="payment", at=r["created_at"], text=f"Paiement reçu — {r['client_name']} ({r['method']})", amount=r["amount"], link=f"#/invoices?open={r['invoice_id']}")
                   for r in D.q("SELECT p.id,p.amount,p.method,p.created_at,p.invoice_id,c.name client_name FROM payments p JOIN invoices i ON i.id=p.invoice_id JOIN clients c ON c.id=i.client_id WHERE p.voided_at IS NULL ORDER BY p.id DESC LIMIT 6")]
    if can("workorders.read"):
        recent += [dict(kind="work", at=r["entry_date"], text=f"{r['number']} · {r['plate']} — {r['description']}"[:110], link=f"#/workorders/{r['work_order_id']}")
                   for r in D.q("SELECT i.entry_date,i.description,i.work_order_id,w.number,v.plate FROM interventions i JOIN work_orders w ON w.id=i.work_order_id JOIN vehicles v ON v.id=w.vehicle_id ORDER BY i.id DESC LIMIT 8")]
    recent.sort(key=lambda r: r["at"] or "", reverse=True)
    out["recent"] = recent[:10]
    return out


# --------------------------------------------------------------------------- #
#  Signatures manuscrites (canvas)
# --------------------------------------------------------------------------- #
SIGN_PERMS = {"invoice": "invoices.write", "proforma": "proformas.write", "workorder": "workorders.write",
              "diagnostic": "diagnostics.write", "maintenance": "maintenance.write"}


@bp.post("/api/signatures")
def signature_add():
    d = clean(request.get_json(silent=True), {"doc_type": F(req=True, choices=list(SIGN_PERMS)), "doc_id": F("id", req=True),
                                              "role": F(req=True, choices=["client", "responsable"]), "signer_name": F(max=120),
                                              "data_url": F(req=True, max=700000)})
    if not can(SIGN_PERMS[d["doc_type"]]):
        raise ApiError("Accès refusé", 403, "forbidden")
    table = {"invoice": "invoices", "proforma": "proformas", "workorder": "work_orders", "diagnostic": "diagnostics", "maintenance": "maintenance_records"}[d["doc_type"]]
    if not D.one(f"SELECT id FROM {table} WHERE id=?", (d["doc_id"],)):
        raise ApiError("Document introuvable", 404)
    name = save_data_url(d["data_url"])
    D.ex("DELETE FROM signatures WHERE doc_type=? AND doc_id=? AND role=?", (d["doc_type"], d["doc_id"], d["role"]))
    D.ex("INSERT INTO signatures(doc_type,doc_id,role,file,signer_name,created_by) VALUES(?,?,?,?,?,?)",
         (d["doc_type"], d["doc_id"], d["role"], name, d.get("signer_name"), g.user["id"]))
    audit("signature_added", table, d["doc_id"], {"role": d["role"]})
    return {"ok": True, "url": file_url(name)}, 201


@bp.delete("/api/signatures/<int:sid>")
def signature_del(sid):
    s = D.one("SELECT * FROM signatures WHERE id=?", (sid,))
    if not s or not can(SIGN_PERMS.get(s["doc_type"], "x")):
        raise ApiError("Accès refusé", 403, "forbidden")
    D.ex("DELETE FROM signatures WHERE id=?", (sid,))
    return {"ok": True}


# --------------------------------------------------------------------------- #
#  PDF, partage sécurisé et vérification (QR)
# --------------------------------------------------------------------------- #
DOC_PERMS = {"invoice": ["invoices.read"], "proforma": ["proformas.read"], "report": ["reports.read"],
             "maintenance": ["maintenance.read"], "evaluation": ["evaluations.read", "trainee.self"],
             "receipt": ["diagnostics.read"], "diagreport": ["diagnostics.read"], "cause": ["causes.read"], "label": ["labels.read"],
             "workorder": ["workorders.read", "workorders.read_own"]}
DOC_LABELS = {"invoice": "Facture", "proforma": "Facture pro forma", "report": "Rapport garage", "maintenance": "Fiche d'entretien",
              "evaluation": "Fiche de cotation", "receipt": "Reçu de diagnostic", "diagreport": "Rapport de diagnostic", "cause": "Bon de cause", "label": "Étiquette d'entretien",
              "workorder": "Ordre de travail"}


def _doc_guard(dtype, did):
    if dtype not in DOC_PERMS:
        raise ApiError("Type de document inconnu", 404)
    if not any(p in g.user["perms"] for p in DOC_PERMS[dtype]):
        audit("access_denied", details={"path": request.path})
        raise ApiError("Vous n'avez pas l'autorisation d'accéder à ce document", 403, "forbidden")
    if dtype == "workorder":
        _row(RES["workorders"], did)  # applique la portée « ses interventions »
    if dtype == "evaluation" and "evaluations.read" not in g.user["perms"]:
        ev = D.one("SELECT trainee_id FROM trainee_evaluations WHERE id=? AND deleted_at IS NULL", (did,))
        if not ev or ev["trainee_id"] != g.user["trainee_id"]:
            raise ApiError("Document introuvable", 404)
    if dtype == "evaluation" and g.user["role_code"] == "encadreur":
        from .api_crud import eval_row
        eval_row(did)


def _pdf(dtype, did):
    from . import pdfs
    return pdfs.build(dtype, did, base_url())


@bp.get("/api/documents/<dtype>/<int:did>/pdf")
def document_pdf(dtype, did):
    _doc_guard(dtype, did)
    data = _pdf(dtype, did)
    audit("pdf_generated", dtype, did)
    resp = Response(data, mimetype="application/pdf")
    name = f"{dtype}-{did}.pdf"
    resp.headers["Content-Disposition"] = f"{'attachment' if request.args.get('download') else 'inline'}; filename=\"{name}\""
    return resp


def _doc_info(dtype, did):
    q = {"invoice": "SELECT i.number, c.name cn, c.phone, c.whatsapp, c.email FROM invoices i JOIN clients c ON c.id=i.client_id WHERE i.id=?",
         "proforma": "SELECT i.number, c.name cn, c.phone, c.whatsapp, c.email FROM proformas i JOIN clients c ON c.id=i.client_id WHERE i.id=?",
         "maintenance": "SELECT i.number, c.name cn, c.phone, c.whatsapp, c.email FROM maintenance_records i JOIN clients c ON c.id=i.client_id WHERE i.id=?",
         "receipt": "SELECT r.number, c.name cn, c.phone, c.whatsapp, c.email FROM receipts r JOIN diagnostics d ON d.id=r.diagnostic_id JOIN clients c ON c.id=d.client_id WHERE r.id=?",
         "diagreport": "SELECT d.number, c.name cn, c.phone, c.whatsapp, c.email FROM diagnostics d JOIN clients c ON c.id=d.client_id WHERE d.id=?",
         "workorder": "SELECT i.number, c.name cn, c.phone, c.whatsapp, c.email FROM work_orders i JOIN clients c ON c.id=i.client_id WHERE i.id=?",
         "cause": "SELECT i.number, c.name cn, c.phone, c.whatsapp, c.email FROM repair_causes i JOIN vehicles v ON v.id=i.vehicle_id JOIN clients c ON c.id=v.client_id WHERE i.id=?",
         "label": "SELECT i.number, c.name cn, c.phone, c.whatsapp, c.email FROM maintenance_labels i JOIN vehicles v ON v.id=i.vehicle_id JOIN clients c ON c.id=v.client_id WHERE i.id=?",
         "report": "SELECT number, '' cn, '' phone, '' whatsapp, '' email FROM garage_reports WHERE id=?",
         "evaluation": "SELECT number, '' cn, '' phone, '' whatsapp, '' email FROM trainee_evaluations WHERE id=?"}
    return D.one(q[dtype], (did,))


@bp.post("/api/documents/<dtype>/<int:did>/share")
def document_share(dtype, did):
    _doc_guard(dtype, did)
    info = _doc_info(dtype, did)
    if not info:
        raise ApiError("Document introuvable", 404)
    token = sign_token({"t": dtype, "i": did}, "share")
    url = f"{base_url()}/s/{token}"
    garage = D.setting("garage_name")
    text = f"Bonjour {info['cn']}, voici votre {DOC_LABELS[dtype].lower()} {info['number']} — {garage} : {url}" if info["cn"] else f"{DOC_LABELS[dtype]} {info['number']} — {garage} : {url}"
    phone = re.sub(r"\D", "", info["whatsapp"] or info["phone"] or "")
    audit("document_shared", dtype, did)
    return {"url": url, "expires_days": 7, "text": text,
            "whatsapp": f"https://wa.me/{phone}?text={quote(text)}" if phone else f"https://wa.me/?text={quote(text)}",
            "mailto": f"mailto:{info['email'] or ''}?subject={quote(DOC_LABELS[dtype] + ' ' + info['number'] + ' — ' + garage)}&body={quote(text)}"}


@bp.get("/s/<token>")
def shared_pdf(token):
    rate_limit("share:" + client_ip(), 60, 600)
    p = read_token(token, "share", 7 * 24 * 3600)
    if not p:
        return Response("Lien expiré ou invalide.", 410, mimetype="text/plain; charset=utf-8")
    try:
        data = _pdf(p["t"], p["i"])
    except Exception:
        return Response("Document introuvable.", 404, mimetype="text/plain; charset=utf-8")
    return Response(data, mimetype="application/pdf", headers={"Content-Disposition": f'inline; filename="{p["t"]}-{p["i"]}.pdf"'})


def verify_token(dtype, did):
    return sign_token({"t": dtype, "i": did}, "verify")


@bp.get("/v/<token>")
def verify_page(token):
    rate_limit("verify:" + client_ip(), 60, 600)
    p = read_token(token, "verify", 20 * 365 * 24 * 3600)
    s = D.all_settings()
    info = None
    if p:
        t, i = p["t"], p["i"]
        if t == "invoice":
            r = D.one("SELECT number, issue_date d, total, status, kind FROM invoices WHERE id=? AND deleted_at IS NULL", (i,))
            if r:
                info = (("Avoir" if r["kind"] == "avoir" else "Facture"), r["number"], r["d"], fmt_money(r["total"], s["currency_symbol"]), r["status"])
        elif t == "proforma":
            r = D.one("SELECT number, issue_date d, total, status FROM proformas WHERE id=? AND deleted_at IS NULL", (i,))
            if r:
                info = ("Facture pro forma", r["number"], r["d"], fmt_money(r["total"], s["currency_symbol"]), r["status"])
        elif t in ("maintenance", "receipt", "cause", "workorder", "label", "diagreport"):
            tbl = {"maintenance": ("maintenance_records", "service_date"), "receipt": ("receipts", "issue_date"), "cause": ("repair_causes", "opened_at"),
                   "diagreport": ("diagnostics", "diag_date"),
                   "workorder": ("work_orders", "received_at"), "label": ("maintenance_labels", "created_at")}[t]
            r = D.one(f"SELECT number, {tbl[1]} d FROM {tbl[0]} WHERE id=?", (i,))
            if r:
                info = (DOC_LABELS[t], r["number"], r["d"], "—", "enregistré")
    ok = info is not None
    esc = lambda x: str(x).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    rows = "".join(f"<tr><th>{k}</th><td>{esc(v)}</td></tr>" for k, v in zip(("Document", "Numéro", "Date", "Montant", "Statut"), info)) if ok else ""
    html = f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vérification — {esc(s['garage_name'])}</title><style>
body{{margin:0;font-family:Inter,system-ui,sans-serif;background:#0b1b3a;color:#0b1b3a;display:grid;place-items:center;min-height:100vh;padding:16px}}
.c{{background:#fff;border-radius:18px;max-width:440px;width:100%;padding:28px;box-shadow:0 20px 60px #0006}}
h1{{font-size:20px;margin:12px 0 4px}} .b{{display:inline-block;padding:4px 12px;border-radius:99px;font-weight:700;font-size:13px;background:{'#e3f7ec' if ok else '#fde8e8'};color:{'#0b7a3e' if ok else '#b42318'}}}
table{{width:100%;margin-top:18px;border-collapse:collapse}} th{{text-align:left;color:#6b7691;font-weight:500;padding:8px 0;border-bottom:1px solid #eef0f5}} td{{text-align:right;font-weight:600;border-bottom:1px solid #eef0f5}}
p{{color:#6b7691;font-size:13px}}</style></head><body><div class="c"><span class="b">{'✓ Document authentique' if ok else '✗ Document non reconnu'}</span>
<h1>{esc(s['garage_name'])}</h1><p>{esc(s['garage_tagline'])} · {esc(s['city'])}</p>{'<table>' + rows + '</table>' if ok else '<p>Ce code ne correspond à aucun document émis par notre système.</p>'}
<p style="margin-top:18px">Vérification effectuée le {fmt_date(today())}.</p></div></body></html>"""
    return Response(html, mimetype="text/html")


for _r in ("invoices", "payments", "proformas", "expenses", "purchases"):
    register(RES[_r])
