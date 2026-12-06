"""Génération PDF (ReportLab) : facture, pro forma, avoir, rapport garage, fiche d'entretien,
cotation stagiaire, reçu de diagnostic, bon de cause, étiquette, ordre de travail."""
import io
import json
from datetime import datetime

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, Frame, Image, KeepTogether, NextPageTemplate, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

from . import db as D
from .config import STATIC
from .storage import local_path
from .util import ApiError, amount_in_words, fmt_date, fmt_money, money, sign_token

NAVY = colors.HexColor("#0B1B3A")
NAVY2 = colors.HexColor("#142A57")
BLUE = colors.HexColor("#1F6FEB")
ORANGE = colors.HexColor("#E8782A")
ORANGE_L = colors.HexColor("#F7A25C")
INK = colors.HexColor("#1B2438")
MUTED = colors.HexColor("#6B7691")
LINE = colors.HexColor("#E3E7F0")
SOFT = colors.HexColor("#F4F6FA")
GREEN = colors.HexColor("#0B8A4A")
RED = colors.HexColor("#C62828")
W, H = A4
MX = 14 * mm


def safe(t):
    return ("" if t is None else str(t)).encode("cp1252", "replace").decode("cp1252")


def esc(t):
    return safe(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")


def ps(name, size=9, color=INK, bold=False, align=None, leading=None, **kw):
    return ParagraphStyle(name, fontName="Helvetica-Bold" if bold else "Helvetica", fontSize=size, textColor=color,
                          leading=leading or size * 1.3, alignment=align if align is not None else 0, **kw)


ST = {
    "n": ps("n"), "s": ps("s", 8, MUTED), "b": ps("b", bold=True), "h": ps("h", 11, NAVY, True),
    "r": ps("r", align=TA_RIGHT), "rb": ps("rb", bold=True, align=TA_RIGHT), "c": ps("c", align=TA_CENTER),
    "th": ps("th", 8, colors.white, True), "thr": ps("thr", 8, colors.white, True, TA_RIGHT),
    "lab": ps("lab", 7, MUTED, True), "big": ps("big", 13, NAVY, True),
}


def P(t, s="n"):
    return Paragraph(esc(t), ST[s] if isinstance(s, str) else s)


class Ctx:
    def __init__(self, base_url):
        self.s = D.all_settings()
        self.base = base_url
        self.sym = self.s.get("currency_symbol", "$")
        self.cur = self.s.get("currency", "USD")

    def money(self, x):
        return fmt_money(x, self.sym)

    def logo_path(self):
        lg = self.s.get("logo")
        p = local_path(lg) if lg else None
        return str(p) if p and p.exists() else str(STATIC / "img" / "logo-384.png")

    def img(self, key):
        v = self.s.get(key)
        p = local_path(v) if v else None
        return str(p) if p and p.exists() else None

    def verify_url(self, dtype, did):
        return f"{self.base}/v/{sign_token({'t': dtype, 'i': did}, 'verify')}"


# --------------------------------------------------------------------------- #
#  Cadre de page
# --------------------------------------------------------------------------- #
class NumberedCanvas(rl_canvas.Canvas):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        n = len(self._saved)
        for st in self._saved:
            self.__dict__.update(st)
            self.setFont("Helvetica", 7.5)
            self.setFillColor(MUTED)
            self.drawString(MX, 5.2 * mm, f"Page {self._pageNumber} / {n}")
            super().showPage()
        super().save()


def gradient_bar(c, x, y, w, h, c1=ORANGE, c2=BLUE, steps=60):
    for i in range(steps):
        t = i / (steps - 1)
        c.setFillColorRGB(c1.red + (c2.red - c1.red) * t, c1.green + (c2.green - c1.green) * t, c1.blue + (c2.blue - c1.blue) * t)
        c.rect(x + w * i / steps, y, w / steps + 0.4, h, stroke=0, fill=1)


def draw_logo(c, ctx, x, y, d):
    c.setFillColor(colors.white)
    c.circle(x + d / 2, y + d / 2, d / 2 + 1.2 * mm, stroke=0, fill=1)
    try:
        c.drawImage(ImageReader(ctx.logo_path()), x, y, d, d, mask="auto")
    except Exception:
        pass


def draw_qr(c, url, x, y, size):
    w = QrCodeWidget(url, barLevel="M")
    b = w.getBounds()
    d = Drawing(size, size, transform=[size / (b[2] - b[0]), 0, 0, size / (b[3] - b[1]), 0, 0])
    d.add(w)
    renderPDF.draw(d, c, x, y)


def make_pdf(ctx, *, title, number, story, verify=None, watermark=None, right_lines=None, pagesize=A4):
    buf = io.BytesIO()
    s = ctx.s
    band = 44 * mm

    def footer(c):
        c.setStrokeColor(LINE)
        c.setLineWidth(0.6)
        c.line(MX, 22 * mm, W - MX, 22 * mm)
        c.setFont("Helvetica-Bold", 7.5)
        c.setFillColor(NAVY)
        c.drawString(MX, 17.5 * mm, safe(s["garage_name"]) + " — " + safe(s["garage_tagline"]))
        c.setFont("Helvetica", 7)
        c.setFillColor(MUTED)
        c.drawString(MX, 13.8 * mm, safe(f"{s['address']} · {s['city']} · Tél : {s['phones']}"))
        c.drawString(MX, 11 * mm, safe(s["invoice_footer"])[:120])
        if verify:
            draw_qr(c, ctx.verify_url(*verify), W - MX - 15 * mm, 5.5 * mm, 15 * mm)
            c.setFont("Helvetica", 5.5)
            c.drawRightString(W - MX - 16.2 * mm, 7 * mm, "Scannez pour vérifier")
            c.drawRightString(W - MX - 16.2 * mm, 5 * mm, "l'authenticité du document")

    def mark(c):
        if watermark:
            txt, col = watermark
            c.saveState()
            c.setFillColor(col)
            c.setFillAlpha(0.10)
            c.setFont("Helvetica-Bold", 96)
            c.translate(W / 2, H / 2 - 10 * mm)
            c.rotate(32)
            c.drawCentredString(0, 0, txt)
            c.restoreState()

    def first(c, doc):
        c.saveState()
        mark(c)
        c.setFillColor(NAVY)
        c.rect(0, H - band, W, band, stroke=0, fill=1)
        c.setFillColor(NAVY2)
        c.rect(W * 0.62, H - band, W * 0.38, band, stroke=0, fill=1)
        gradient_bar(c, 0, H - band - 1.8 * mm, W, 1.8 * mm)
        draw_logo(c, ctx, MX, H - band + 7 * mm, 30 * mm)
        x0 = MX + 36 * mm
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 20)
        c.drawString(x0, H - 15 * mm, safe(s["garage_name"]).upper())
        c.setFillColor(ORANGE_L)
        c.setFont("Helvetica-Bold", 8)
        c.drawString(x0, H - 20.5 * mm, safe(s["garage_tagline"]).upper())
        c.setFillColor(colors.HexColor("#B9C6E4"))
        c.setFont("Helvetica", 6.8)
        legal = [f"{s['address']}, Tél : {s['phones']}", s["legal_line"], s["city"]]
        for i, ln in enumerate(legal):
            c.drawString(x0, H - 26.5 * mm - i * 3.5 * mm, safe(ln)[:96])
        c.setFillColor(colors.white)
        from reportlab.pdfbase.pdfmetrics import stringWidth
        t_up, t_size = safe(title).upper(), 22
        while stringWidth(t_up, "Helvetica-Bold", t_size) > 66 * mm and t_size > 11:
            t_size -= 0.5
        c.setFont("Helvetica-Bold", t_size)
        c.drawRightString(W - MX, H - 15 * mm, t_up)
        c.setFillColor(ORANGE)
        c.roundRect(W - MX - 56 * mm, H - 27 * mm, 56 * mm, 7 * mm, 2 * mm, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawCentredString(W - MX - 28 * mm, H - 25 * mm, safe("N° " + number))
        c.setFont("Helvetica", 7.8)
        c.setFillColor(colors.HexColor("#B9C6E4"))
        for i, (k, v) in enumerate(right_lines or []):
            c.drawRightString(W - MX, H - 32.5 * mm - i * 3.6 * mm, safe(f"{k} : {v}"))
        footer(c)
        c.restoreState()

    def later(c, doc):
        c.saveState()
        mark(c)
        c.setFillColor(NAVY)
        c.rect(0, H - 16 * mm, W, 16 * mm, stroke=0, fill=1)
        gradient_bar(c, 0, H - 17.2 * mm, W, 1.2 * mm)
        draw_logo(c, ctx, MX, H - 14 * mm, 11 * mm)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(MX + 15 * mm, H - 9.5 * mm, safe(s["garage_name"]).upper())
        c.setFont("Helvetica-Bold", 9)
        c.drawRightString(W - MX, H - 9.5 * mm, safe(f"{title} N° {number}"))
        footer(c)
        c.restoreState()

    doc = BaseDocTemplate(buf, pagesize=pagesize, title=f"{title} {number}", author=s["garage_name"],
                          leftMargin=MX, rightMargin=MX, topMargin=0, bottomMargin=0)
    fw = W - 2 * MX
    doc.addPageTemplates([
        PageTemplate("first", [Frame(MX, 25 * mm, fw, H - band - 25 * mm - 8 * mm, 0, 0, 0, 0, id="f1")], onPage=first),
        PageTemplate("later", [Frame(MX, 25 * mm, fw, H - 16 * mm - 25 * mm - 6 * mm, 0, 0, 0, 0, id="f2")], onPage=later)])
    doc.build([NextPageTemplate("later")] + story if len(story) else story, canvasmaker=NumberedCanvas)
    return buf.getvalue()


# --------------------------------------------------------------------------- #
#  Composants
# --------------------------------------------------------------------------- #
FW = W - 2 * MX


def box(title, lines, width, accent=BLUE):
    """Carte d'information avec barre d'accent."""
    inner = [P(title, "lab")] + [Paragraph(l, ST["n"]) if isinstance(l, str) else l for l in lines]
    t = Table([[inner]], colWidths=[width])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), SOFT), ("LINEBEFORE", (0, 0), (0, -1), 2.5, accent),
                           ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                           ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    return t


def two_cols(a, b, gap=6 * mm):
    w = (FW - gap) / 2
    t = Table([[a, "", b]], colWidths=[w, gap, w])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return t


def kv(pairs, cols=2):
    """Grille libellé / valeur."""
    cw = FW / cols
    rows, row = [], []
    for k, v in pairs:
        row.append([P(k, "lab"), Paragraph(f"<b>{esc(v) if v not in (None, '') else '—'}</b>", ST["n"])])
        if len(row) == cols:
            rows.append(row)
            row = []
    if row:
        rows.append(row + [""] * (cols - len(row)))
    t = Table(rows, colWidths=[cw] * cols)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), SOFT), ("BOX", (0, 0), (-1, -1), 0.5, LINE),
                           ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.white), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return t


def section(title, accent=ORANGE):
    t = Table([[P(title.upper(), ps("sec", 8.5, NAVY, True))]], colWidths=[FW])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 1.2, accent), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 0)]))
    return [Spacer(1, 4 * mm), t, Spacer(1, 2 * mm)]


def text_block(label, text, min_h=14 * mm):
    t = Table([[[P(label, "lab"), Paragraph(esc(text) if text else '<font color="#9aa3b8">—</font>', ST["n"])]]], colWidths=[FW], rowHeights=None)
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, LINE), ("LEFTPADDING", (0, 0), (-1, -1), 9), ("TOPPADDING", (0, 0), (-1, -1), 6),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("BACKGROUND", (0, 0), (-1, -1), colors.white)]))
    return t


def grid(header, rows, widths, align=None, zebra=True, total_row=False):
    data = [[P(h, "thr" if (align and align[i] == "R") else "th") for i, h in enumerate(header)]]
    for r in rows:
        data.append([c if not isinstance(c, str) else P(c, "r" if (align and align[i] == "R") else "n") for i, c in enumerate(r)])
    t = Table(data, colWidths=widths, repeatRows=1)
    style = [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 5),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
             ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE), ("BOX", (0, 0), (-1, -1), 0.5, LINE)]
    if zebra:
        style += [("BACKGROUND", (0, i), (-1, i), SOFT) for i in range(2, len(data), 2)]
    t.setStyle(TableStyle(style))
    return t


def signatures(ctx, left_label, left_file=None, right_label="La Direction", right_name=None, with_stamp=True):
    def cell(label, sig, name=None, stamp=False):
        parts = [P(label, "lab")]
        imgs = []
        if stamp and ctx.img("stamp"):
            imgs.append(Image(ctx.img("stamp"), 24 * mm, 24 * mm, kind="proportional"))
        if sig:
            imgs.append(Image(sig, 40 * mm, 16 * mm, kind="proportional"))
        if imgs:
            row = Table([imgs], colWidths=[28 * mm if stamp else 44 * mm] * len(imgs))
            row.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
            parts.append(row)
        else:
            parts.append(Spacer(1, 20 * mm))
        if name:
            parts.append(P(name, "b"))
        return parts
    t = Table([[cell(left_label, left_file), cell(right_label, ctx.img("signature"), right_name or ctx.s.get("responsible_name"), with_stamp)]],
              colWidths=[FW / 2, FW / 2])
    t.setStyle(TableStyle([("LINEABOVE", (0, 0), (0, 0), 0.6, LINE), ("LINEABOVE", (1, 0), (1, 0), 0.6, LINE),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 5)]))
    return KeepTogether([Spacer(1, 6 * mm), t])


def sig_file(doc_type, did, role):
    r = D.one("SELECT file FROM signatures WHERE doc_type=? AND doc_id=? AND role=?", (doc_type, did, role))
    p = local_path(r["file"]) if r else None
    return str(p) if p and p.exists() else None


def need(row, label):
    if not row:
        raise ApiError(f"{label} introuvable", 404)
    return row


# --------------------------------------------------------------------------- #
#  Facture / Pro forma / Avoir
# --------------------------------------------------------------------------- #
KIND_LABEL = {"service": "Service", "piece": "Pièce", "main_oeuvre": "Main-d'œuvre"}


def commercial(ctx, dtype, did):
    is_pro = dtype == "proforma"
    tbl = "proformas" if is_pro else "invoices"
    doc = need(D.one(f"""SELECT t.*, c.name cn, c.phone cp, c.email ce, c.address ca, c.id_number cid, v.plate, v.brand, v.model, v.vin, v.mileage vkm,
                         v.year vyear, v.color vcolor FROM {tbl} t JOIN clients c ON c.id=t.client_id LEFT JOIN vehicles v ON v.id=t.vehicle_id
                         WHERE t.id=?""", (did,)), "Document")
    items = D.q(f"SELECT * FROM {'proforma' if is_pro else 'invoice'}_items WHERE {'proforma' if is_pro else 'invoice'}_id=? ORDER BY position,id", (did,))
    kind = "avoir" if (not is_pro and doc["kind"] == "avoir") else ("proforma" if is_pro else "facture")
    title = {"avoir": "Avoir", "proforma": "Facture pro forma", "facture": "Facture"}[kind]
    right = [("Date", fmt_date(doc["issue_date"]))]
    if is_pro:
        right.append(("Valable jusqu'au", fmt_date(doc["valid_until"])))
    elif doc.get("due_date") and kind == "facture":
        right.append(("Échéance", fmt_date(doc["due_date"])))
    wm = None
    if not is_pro:
        if doc["status"] == "annulee":
            wm = ("ANNULÉE", RED)
        elif doc["status"] == "payee":
            wm = ("PAYÉE", GREEN)
        elif doc["status"] == "partielle":
            wm = ("PARTIEL", ORANGE)
        elif kind == "avoir":
            wm = ("AVOIR", BLUE)
    elif doc["status"] == "converti":
        wm = ("CONVERTI", BLUE)
    elif doc["status"] == "refuse":
        wm = ("REFUSÉ", RED)
    half = (FW - 6 * mm) / 2
    cl = [f"<b>{esc(doc['cn'])}</b>"]
    for k in ("cp", "ce", "ca"):
        if doc[k]:
            cl.append(f'<font color="#6B7691">{esc(doc[k])}</font>')
    if doc["cid"]:
        cl.append(f'<font color="#6B7691">N° ID : {esc(doc["cid"])}</font>')
    vh = ["<font color='#6B7691'>Aucun véhicule associé</font>"]
    if doc["plate"]:
        vh = [f"<b>{esc(doc['plate'])}</b> — {esc(doc['brand'])} {esc(doc['model'] or '')}"]
        extra = [x for x in (f"Année {doc['vyear']}" if doc["vyear"] else None, doc["vcolor"], f"{doc['vkm']:,} km".replace(",", " ") if doc["vkm"] else None) if x]
        if extra:
            vh.append(f'<font color="#6B7691">{esc(" · ".join(extra))}</font>')
        if doc["vin"]:
            vh.append(f'<font color="#6B7691">VIN : {esc(doc["vin"])}</font>')
    story = [two_cols(box("FACTURÉ À" if not is_pro else "DESTINATAIRE", cl, half, BLUE), box("VÉHICULE", vh, half, ORANGE)), Spacer(1, 5 * mm)]

    rows = []
    for n, it in enumerate(items, 1):
        rows.append([P(str(n), "s"), Paragraph(f"{esc(it['description'])}<br/><font size='6.5' color='#6B7691'>{KIND_LABEL.get(it['kind'], '')}</font>", ST["n"]),
                     f"{it['qty']:g}", ctx.money(it["unit_price"]), P(ctx.money(it["total"]), "rb")])
    story.append(grid(["#", "Désignation", "Qté", "Prix unitaire", "Total"], rows, [9 * mm, FW - 9 * mm - 18 * mm - 32 * mm - 34 * mm, 18 * mm, 32 * mm, 34 * mm],
                      align=["L", "L", "R", "R", "R"]))
    story.append(Spacer(1, 4 * mm))

    # totaux
    tr = [[P("Sous-total", "n"), P(ctx.money(doc["subtotal"]), "r")]]
    if doc["discount_amount"]:
        lab = f"Remise ({doc['discount_value']:g} %)" if doc["discount_type"] == "percent" else "Remise"
        tr.append([P(lab, "n"), P("- " + ctx.money(doc["discount_amount"]), "r")])
    if doc["tva_rate"]:
        tr.append([P(f"TVA ({doc['tva_rate']:g} %)", "n"), P(ctx.money(doc["tva_amount"]), "r")])
    tt = Table(tr, colWidths=[38 * mm, 40 * mm])
    tt.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    big = Table([[P("TOTAL À PAYER" if kind == "facture" else ("TOTAL ESTIMATIF" if is_pro else "TOTAL AVOIR"), ps("tl", 8, colors.white, True)),
                  P(ctx.money(doc["total"]), ps("tv", 12.5, ORANGE_L, True, TA_RIGHT))]], colWidths=[34 * mm, 44 * mm])
    big.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), NAVY), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 8),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9)]))
    right_stack = [tt, big]
    if kind == "facture":
        pay = Table([[P("Montant payé", "n"), P(ctx.money(doc["paid_amount"]), ps("g", 9, GREEN, True, TA_RIGHT))],
                     [P("Solde restant", "b"), P(ctx.money(doc["balance"]), ps("bal", 10, RED if doc["balance"] > 0 else GREEN, True, TA_RIGHT))]], colWidths=[38 * mm, 40 * mm])
        pay.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("LINEBELOW", (0, 0), (-1, 0), 0.4, LINE)]))
        right_stack.append(pay)
    words = amount_in_words(doc["total"], ctx.cur)
    left = [P("ARRÊTÉ À LA SOMME DE", "lab"),
            Paragraph(f"<b>{esc(words)}</b>", ps("w", 8.5, NAVY, leading=11)), Spacer(1, 3 * mm)]
    if kind == "facture":
        pays = D.q("SELECT paid_at, method, amount, reference FROM payments WHERE invoice_id=? AND voided_at IS NULL ORDER BY paid_at, id", (did,))
        if pays:
            left.append(P("PAIEMENTS REÇUS", "lab"))
            pt = Table([[P(fmt_date(p["paid_at"]), "s"), P(p["method"] + (f" · {p['reference']}" if p["reference"] else ""), "s"), P(ctx.money(p["amount"]), ps("pa", 8, INK, True, TA_RIGHT))] for p in pays],
                       colWidths=[22 * mm, FW - 82 * mm - 22 * mm - 30 * mm, 30 * mm])
            pt.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.3, LINE), ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
            left.append(pt)
    if kind == "avoir" and doc.get("origin_invoice_id"):
        left.append(P("Avoir émis sur la facture " + D.val("SELECT number FROM invoices WHERE id=?", (doc["origin_invoice_id"],), ""), "s"))
    lt = Table([[left, right_stack]], colWidths=[FW - 78 * mm - 4 * mm - 4 * mm, 86 * mm])
    lt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (0, 0), 6), ("RIGHTPADDING", (1, 0), (1, 0), 0)]))
    story.append(KeepTogether([lt]))
    if doc["payment_terms"] or doc["notes"]:
        story.append(Spacer(1, 4 * mm))
        if doc["payment_terms"]:
            story.append(KeepTogether([P("CONDITIONS DE PAIEMENT", "lab"), P(doc["payment_terms"], "s")]))
        if doc["notes"]:
            story.append(Spacer(1, 2 * mm))
            story.append(KeepTogether([P("NOTES", "lab"), P(doc["notes"], "s")]))
    if s_bank := ctx.s.get("bank_info"):
        story.append(Spacer(1, 2 * mm))
        story.append(KeepTogether([P("COORDONNÉES DE PAIEMENT", "lab"), P(s_bank, "s")]))
    sg = sig_file("proforma" if is_pro else "invoice", did, "client")
    story.append(signatures(ctx, "Bon pour accord — Le client" if is_pro else "Le client (réception du véhicule)", sg))
    return make_pdf(ctx, title=title, number=doc["number"], story=story, verify=("proforma" if is_pro else "invoice", did), watermark=wm, right_lines=right)


# --------------------------------------------------------------------------- #
#  Fiche d'entretien
# --------------------------------------------------------------------------- #
def maintenance(ctx, did):
    m = need(D.one("""SELECT t.*, v.plate, v.brand, v.model, v.vin, v.year, v.fuel, c.name cn, c.phone cp, e.full_name mech
                      FROM maintenance_records t JOIN vehicles v ON v.id=t.vehicle_id JOIN clients c ON c.id=t.client_id
                      LEFT JOIN employees e ON e.id=t.mechanic_id WHERE t.id=? AND t.deleted_at IS NULL""", (did,)), "Fiche")
    story = [kv([("CLIENT", m["cn"]), ("TÉLÉPHONE", m["cp"]), ("VÉHICULE", f"{m['brand']} {m['model'] or ''}"), ("IMMATRICULATION", m["plate"]),
                 ("N° DE CHÂSSIS (VIN)", m["vin"]), ("CARBURANT / ANNÉE", " · ".join(x for x in (m["fuel"], str(m["year"] or "")) if x)),
                 ("DATE D'ENTRETIEN", fmt_date(m["service_date"])), ("KILOMÉTRAGE", f"{m['mileage']:,} km".replace(",", " ") if m["mileage"] is not None else None)])]
    story += section("Intervention")
    story.append(kv([("TYPE D'ENTRETIEN", m["service_type"]), ("MÉCANICIEN", m["mech"]), ("HUILE UTILISÉE", m["oil_used"]),
                     ("QUANTITÉ D'HUILE", f"{m['oil_quantity']:g} L" if m["oil_quantity"] else None)]))
    story.append(Spacer(1, 3 * mm))
    story += [text_block("TRAVAUX EFFECTUÉS", m["work_done"]), Spacer(1, 2 * mm), text_block("PIÈCES REMPLACÉES", m["parts_replaced"]),
              Spacer(1, 2 * mm), text_block("OBSERVATIONS TECHNIQUES", m["observations"])]
    nx = Table([[[P("PROCHAIN ENTRETIEN", ps("nx", 7.5, ORANGE_L, True)), P(fmt_date(m["next_service_date"]) or "—", ps("nd", 15, colors.white, True))],
                 [P("OU AU KILOMÉTRAGE", ps("nk", 7.5, ORANGE_L, True)), P(f"{m['next_service_km']:,} km".replace(",", " ") if m["next_service_km"] else "—", ps("nkv", 15, colors.white, True))]]],
               colWidths=[FW / 2, FW / 2])
    nx.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), NAVY), ("LEFTPADDING", (0, 0), (-1, -1), 14), ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 12)]))
    story += [Spacer(1, 5 * mm), nx, signatures(ctx, "Le client", sig_file("maintenance", did, "client"))]
    return make_pdf(ctx, title="Fiche d'entretien", number=m["number"], story=story, verify=("maintenance", did),
                    right_lines=[("Date", fmt_date(m["service_date"]))])


# --------------------------------------------------------------------------- #
#  Ordre de travail
# --------------------------------------------------------------------------- #
def workorder(ctx, did):
    from .api_work import STATUS_LABELS
    w = need(D.one("""SELECT t.*, v.plate, v.brand, v.model, v.vin, c.name cn, c.phone cp, e.full_name mech FROM work_orders t
                      JOIN vehicles v ON v.id=t.vehicle_id JOIN clients c ON c.id=t.client_id LEFT JOIN employees e ON e.id=t.mechanic_id
                      WHERE t.id=? AND t.deleted_at IS NULL""", (did,)), "Ordre de travail")
    story = [kv([("CLIENT", w["cn"]), ("TÉLÉPHONE", w["cp"]), ("VÉHICULE", f"{w['brand']} {w['model'] or ''} — {w['plate']}"), ("KILOMÉTRAGE À L'ENTRÉE", f"{w['mileage_in']:,} km".replace(",", " ") if w["mileage_in"] else None),
                 ("MÉCANICIEN ASSIGNÉ", w["mech"]), ("PRIORITÉ", (w["priority"] or "").capitalize()), ("REÇU LE", fmt_date(w["received_at"])), ("ÉCHÉANCE", fmt_date(w["due_date"])),
                 ("STATUT", STATUS_LABELS.get(w["status"])), ("LIVRÉ LE", fmt_date(w["delivered_at"]))])]
    story += section("Problèmes signalés et travaux")
    story += [text_block("PROBLÈMES SIGNALÉS PAR LE CLIENT", w["reported_problem"]), Spacer(1, 2 * mm), text_block("TRAVAUX À EFFECTUER", w["planned_work"])]
    parts = D.q("SELECT * FROM work_order_parts WHERE work_order_id=?", (did,))
    if parts:
        story += section("Pièces")
        story.append(grid(["Désignation", "Qté", "Prix unitaire", "Total"], [[p["description"], f"{p['qty']:g}", ctx.money(p["unit_price"]), P(ctx.money(p["qty"] * p["unit_price"]), "rb")] for p in parts],
                          [FW - 18 * mm - 32 * mm - 34 * mm, 18 * mm, 32 * mm, 34 * mm], align=["L", "R", "R", "R"]))
    tot = w["labor_cost"] + sum(p["qty"] * p["unit_price"] for p in parts)
    story.append(Spacer(1, 3 * mm))
    story.append(P(f"Main-d'œuvre : {ctx.money(w['labor_cost'])}   ·   Total estimé : {ctx.money(tot)}", ps("tt", 10, NAVY, True, TA_RIGHT)))
    hist = D.q("SELECT entry_date, description FROM interventions WHERE work_order_id=? ORDER BY id", (did,))
    if hist:
        story += section("Suivi des travaux")
        story.append(grid(["Date", "Opération"], [[fmt_date(h["entry_date"]), h["description"]] for h in hist], [28 * mm, FW - 28 * mm]))
    story.append(signatures(ctx, "Le client (autorisation des travaux)", sig_file("workorder", did, "client")))
    return make_pdf(ctx, title="Ordre de travail", number=w["number"], story=story, verify=("workorder", did), right_lines=[("Reçu le", fmt_date(w["received_at"]))])


# --------------------------------------------------------------------------- #
#  Reçu de diagnostic
# --------------------------------------------------------------------------- #
def receipt(ctx, rid):
    r = need(D.one("""SELECT r.*, d.number dn, d.diag_date, d.mileage, d.reported_problems, d.anomalies, d.obd_results, d.recommended_solutions, d.id did,
                      v.plate, v.brand, v.model, v.vin, c.name cn, c.phone cp, e.full_name tech FROM receipts r JOIN diagnostics d ON d.id=r.diagnostic_id
                      JOIN vehicles v ON v.id=d.vehicle_id JOIN clients c ON c.id=d.client_id LEFT JOIN employees e ON e.id=d.technician_id
                      WHERE r.id=? AND d.deleted_at IS NULL""", (rid,)), "Reçu")
    story = [kv([("CLIENT", r["cn"]), ("TÉLÉPHONE", r["cp"]), ("VÉHICULE", f"{r['brand']} {r['model'] or ''}"), ("IMMATRICULATION", r["plate"]),
                 ("N° DIAGNOSTIC", r["dn"]), ("DATE DU DIAGNOSTIC", fmt_date(r["diag_date"])), ("KILOMÉTRAGE", f"{r['mileage']:,} km".replace(",", " ") if r["mileage"] else None),
                 ("TECHNICIEN", r["tech"])])]
    story += section("Constats")
    story += [text_block("PROBLÈMES SIGNALÉS", r["reported_problems"]), Spacer(1, 2 * mm), text_block("ANOMALIES CONSTATÉES", r["anomalies"]),
              Spacer(1, 2 * mm), text_block("RÉSULTATS DU SCANNER OBD", r["obd_results"])]
    codes = D.q("SELECT * FROM diagnostic_codes WHERE diagnostic_id=? ORDER BY id", (r["did"],))
    if codes:
        story += section("Codes défauts")
        story.append(grid(["Code", "Description", "Gravité"], [[P(c["code"], "b"), c["description"] or "", (c["severity"] or "").capitalize()] for c in codes], [24 * mm, FW - 24 * mm - 28 * mm, 28 * mm]))
    story += [Spacer(1, 3 * mm), text_block("SOLUTIONS RECOMMANDÉES", r["recommended_solutions"])]
    paid = bool(r["paid"])
    fee = Table([[P("FRAIS DE DIAGNOSTIC", ps("fl", 8, colors.white, True)), P(ctx.money(r["fee"]), ps("fv", 14, ORANGE_L, True, TA_RIGHT)),
                  P(("ENCAISSÉ — " + (r["payment_method"] or "")) if paid else "À RÉGLER", ps("fs", 8, colors.white, True, TA_RIGHT))]], colWidths=[FW * 0.4, FW * 0.3, FW * 0.3])
    fee.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), NAVY), ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 10), ("LEFTPADDING", (0, 0), (-1, -1), 12), ("RIGHTPADDING", (0, 0), (-1, -1), 12), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story += [Spacer(1, 5 * mm), fee, P("Ce diagnostic peut être transformé en facture pro forma pour les travaux recommandés.", "s"),
              signatures(ctx, "Le client", sig_file("diagnostic", r["did"], "client"), right_name=r["tech"] or ctx.s.get("responsible_name"))]
    return make_pdf(ctx, title="Reçu de diagnostic", number=r["number"], story=story, verify=("receipt", rid), watermark=("ENCAISSÉ", GREEN) if paid else None,
                    right_lines=[("Date", fmt_date(r["issue_date"])), ("Diagnostic", r["dn"])])


# --------------------------------------------------------------------------- #
#  Rapport de diagnostic avancé
# --------------------------------------------------------------------------- #
def _hcolor(v):
    return GREEN if v >= 85 else colors.HexColor("#D98009") if v >= 60 else RED


def _bar(v, width=60 * mm, h=4.2 * mm):
    d = Drawing(width, h)
    from reportlab.graphics.shapes import Rect
    d.add(Rect(0, 0, width, h, fillColor=LINE, strokeColor=None, rx=h / 2, ry=h / 2))
    d.add(Rect(0, 0, max(h, width * v / 100), h, fillColor=_hcolor(v), strokeColor=None, rx=h / 2, ry=h / 2))
    return d


def diagreport(ctx, did):
    r = need(D.one("""SELECT d.*, v.plate, v.brand, v.model, v.vin, v.year, v.model_code, v.engine_code, c.name cn, c.phone cp, e.full_name tech,
                      rc.number rn FROM diagnostics d JOIN vehicles v ON v.id=d.vehicle_id JOIN clients c ON c.id=d.client_id
                      LEFT JOIN employees e ON e.id=d.technician_id LEFT JOIN receipts rc ON rc.diagnostic_id=d.id
                      WHERE d.id=? AND d.deleted_at IS NULL""", (did,)), "Diagnostic")
    try:
        adv = json.loads(r["advanced"]) if r["advanced"] else None
    except ValueError:
        adv = None
    if not adv:
        raise ApiError("Ce diagnostic n'a pas été réalisé avec l'assistant de diagnostic avancé.", 404)
    a = adv.get("analysis") or {}
    veh = f"{r['brand']} {r['model'] or ''}".strip() + (f" ({r['year']})" if r["year"] else "")
    story = [kv([("CLIENT", r["cn"]), ("TÉLÉPHONE", r["cp"]), ("VÉHICULE", veh), ("IMMATRICULATION", r["plate"]),
                 ("VIN / CHÂSSIS", r["vin"]), ("CODE MODÈLE · MOTEUR", " · ".join(x for x in (r["model_code"], r["engine_code"]) if x) or None),
                 ("KILOMÉTRAGE", f"{r['mileage']:,} km".replace(",", " ") if r["mileage"] else None), ("TECHNICIEN", r["tech"])])]
    urg = a.get("urgency")
    ucol = RED if urg == "immobiliser" else colors.HexColor("#D98009") if urg in ("rapide", "surveiller") else GREEN
    health = a.get("health")
    ban = Table([[P("ÉTAT GÉNÉRAL", ps("ul", 8, colors.white, True)), P(f"{health} / 100" if health is not None else "—", ps("uv", 18, colors.white, True)),
                  P(a.get("urgency_label") or "", ps("ut", 10, colors.white, True, TA_RIGHT))]], colWidths=[FW * 0.22, FW * 0.25, FW * 0.53])
    ban.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), ucol), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 9),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 10), ("LEFTPADDING", (0, 0), (-1, -1), 12), ("RIGHTPADDING", (0, 0), (-1, -1), 12)]))
    story += [Spacer(1, 4 * mm), ban]
    if a.get("critical"):
        story.append(P("Points critiques : " + " ; ".join(a["critical"]), ps("crit", 8.5, RED, True, spaceBefore=4)))
    if a.get("systems"):
        story += section("Santé par système")
        rows = [[P(x["label"], "b"), _bar(x["score"]), P(f"{x['score']} %", ps("sc", 9, _hcolor(x["score"]), True, TA_RIGHT))] for x in a["systems"]]
        t = Table(rows, colWidths=[FW * 0.4, 64 * mm, FW * 0.6 - 64 * mm])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        story.append(t)
    if a.get("symptoms"):
        story += section("Symptômes signalés")
        story.append(P(" · ".join(x["label"] for x in a["symptoms"])))
    if a.get("codes"):
        story += section("Codes défaut lus")
        story.append(grid(["Code", "Description", "Gravité", "Historique"],
                          [[P(c["code"], "b"), c["description"], (c["severity"] or "").capitalize(), "Récurrent" if c.get("recurrent") else "—"] for c in a["codes"]],
                          [20 * mm, FW - 20 * mm - 24 * mm - 26 * mm, 24 * mm, 26 * mm]))
    meas = a.get("measures") or []
    if meas:
        story += section("Mesures")
        lab = {"ok": ("Conforme", GREEN), "warn": ("À surveiller", colors.HexColor("#D98009")), "fail": ("Hors limite", RED)}
        story.append(grid(["Mesure", "Résultat", "Statut"], [[m["label"], m["text"], P(lab[m["status"]][0], ps("st" + m["status"], 9, lab[m["status"]][1], True))] for m in meas],
                          [FW * 0.42, FW * 0.38, FW * 0.2]))
        story.append(P("Repères d'atelier indicatifs : les valeurs du constructeur priment.", "s"))
    bad = [c for c in a.get("checks") or [] if c["status"] != "ok"]
    okc = [c for c in a.get("checks") or [] if c["status"] == "ok"]
    if bad or okc:
        story += section("Points de contrôle")
        if bad:
            story.append(grid(["Point contrôlé", "Système", "Constat"], [[c["label"], c["system"].capitalize(), "Défaillant" if c["status"] == "fail" else "À surveiller"] for c in bad],
                              [FW * 0.5, FW * 0.25, FW * 0.25]))
        if okc:
            story.append(P(f"Conformes ({len(okc)}) : " + ", ".join(c["label"] for c in okc), ps("okc", 8, MUTED, spaceBefore=3)))
    if a.get("causes"):
        story += section("Causes probables (analyse croisée)")
        story.append(grid(["#", "Cause probable", "Confiance", "Éléments concordants"],
                          [[str(i + 1), P(c["label"], "b"), f"{c['confidence']} %", "; ".join(c["evidence"][:3])] for i, c in enumerate(a["causes"][:6])],
                          [8 * mm, FW * 0.36, 20 * mm, FW - 8 * mm - FW * 0.36 - 20 * mm]))
    if a.get("actions"):
        story += section("Contrôles et actions recommandés")
        story.append(Paragraph("<br/>".join(f"{i + 1}. {esc(x)}" for i, x in enumerate(a["actions"])), ST["n"]))
    parts = adv.get("parts") or []
    if parts:
        story += section("Pièces proposées")
        story.append(grid(["Désignation", "Qté", "Prix unitaire"], [[p["description"], f"{p.get('qty') or 1:g}", ctx.money(p.get("unit_price") or 0)] for p in parts],
                          [FW * 0.64, FW * 0.12, FW * 0.24], align=["L", "R", "R"]))
    story += [Spacer(1, 3 * mm), P("Ce rapport est une aide au diagnostic : les causes sont classées selon la concordance des éléments relevés et doivent être confirmées par les contrôles indiqués.", "s"),
              signatures(ctx, "Le client", sig_file("diagnostic", did, "client"), right_name=r["tech"] or ctx.s.get("responsible_name"))]
    return make_pdf(ctx, title="Rapport de diagnostic", number=r["number"], story=story, verify=("diagreport", did),
                    right_lines=[("Date", fmt_date(r["diag_date"])), ("Reçu", r["rn"])])


# --------------------------------------------------------------------------- #
#  Bon de cause
# --------------------------------------------------------------------------- #
def cause(ctx, cid):
    c = need(D.one("""SELECT t.*, v.plate, v.brand, v.model, v.vin, cl.name cn, e.full_name mech, w.number won, d.number dn, u.full_name vname
                      FROM repair_causes t JOIN vehicles v ON v.id=t.vehicle_id JOIN clients cl ON cl.id=v.client_id LEFT JOIN employees e ON e.id=t.mechanic_id
                      LEFT JOIN work_orders w ON w.id=t.work_order_id LEFT JOIN diagnostics d ON d.id=t.diagnostic_id LEFT JOIN users u ON u.id=t.validated_by
                      WHERE t.id=? AND t.deleted_at IS NULL""", (cid,)), "Bon de cause")
    story = [kv([("VÉHICULE", f"{c['brand']} {c['model'] or ''} — {c['plate']}"), ("PROPRIÉTAIRE", c["cn"]), ("ORDRE DE TRAVAIL LIÉ", c["won"]), ("DIAGNOSTIC LIÉ", c["dn"]),
                 ("DATE D'OUVERTURE", fmt_date(c["opened_at"])), ("DATE DE CLÔTURE", fmt_date(c["closed_at"])), ("MÉCANICIEN RESPONSABLE", c["mech"]), ("STATUT", (c["status"] or "").capitalize())])]
    story += section("Analyse de la panne")
    story += [text_block("DESCRIPTION DE LA PANNE", c["failure_description"]), Spacer(1, 2 * mm), text_block("CAUSE PROBABLE", c["probable_cause"]),
              Spacer(1, 2 * mm), text_block("CAUSE CONFIRMÉE", c["confirmed_cause"]), Spacer(1, 2 * mm), text_block("DIAGNOSTIC TECHNIQUE", c["technical_diagnosis"])]
    story += section("Opérations correctives")
    story += [text_block("TRAVAUX CORRECTIFS", c["corrective_work"]), Spacer(1, 2 * mm), text_block("PIÈCES NÉCESSAIRES", c["parts_needed"])]
    ok = bool(c["validated_at"])
    val = Table([[[P("VALIDATION DU CHEF MÉCANICIEN", ps("v1", 7.5, ORANGE_L, True)),
                   P(("Validé par " + (c["vname"] or "") + " le " + fmt_date(c["validated_at"])) if ok else "En attente de validation", ps("v2", 11, colors.white, True))]]], colWidths=[FW])
    val.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), GREEN if ok else NAVY), ("LEFTPADDING", (0, 0), (-1, -1), 14), ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 11)]))
    story += [Spacer(1, 5 * mm), val, signatures(ctx, "Mécanicien responsable", None, "Chef mécanicien", c["vname"], with_stamp=ok)]
    return make_pdf(ctx, title="Bon de cause", number=c["number"], story=story, verify=("cause", cid), right_lines=[("Ouvert le", fmt_date(c["opened_at"]))])


# --------------------------------------------------------------------------- #
#  Cotation stagiaire
# --------------------------------------------------------------------------- #
def evaluation(ctx, eid):
    from .api_crud import CRITERIA_LABELS, MAXES
    e = need(D.one("""SELECT e.*, t.full_name, t.photo, t.school, t.field, t.start_date, t.end_date, t.matricule, s.full_name sup, u.full_name evaluator
                      FROM trainee_evaluations e JOIN trainees t ON t.id=e.trainee_id LEFT JOIN employees s ON s.id=t.supervisor_id LEFT JOIN users u ON u.id=e.evaluator_id
                      WHERE e.id=? AND e.deleted_at IS NULL""", (eid,)), "Cotation")
    photo = local_path(e["photo"]) if e["photo"] else None
    ph = Image(str(photo), 28 * mm, 34 * mm, kind="proportional") if photo and photo.exists() else Table([[P("PHOTO", ps("ph", 7, MUTED, True, TA_CENTER))]], colWidths=[28 * mm], rowHeights=[34 * mm],
                                                                                               style=[("BOX", (0, 0), (-1, -1), 0.6, LINE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BACKGROUND", (0, 0), (-1, -1), SOFT)])
    ident = kv([("STAGIAIRE", e["full_name"]), ("MATRICULE", e["matricule"]), ("ÉTABLISSEMENT", e["school"]), ("FILIÈRE", e["field"]),
                ("PÉRIODE DE STAGE", f"{fmt_date(e['start_date'])} → {fmt_date(e['end_date'])}".replace("→", "au")), ("ENCADREUR", e["sup"])], cols=2)
    head = Table([[ph, ident]], colWidths=[34 * mm, FW - 34 * mm])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story = [head, Spacer(1, 3 * mm), kv([("DATE DE COTATION", fmt_date(e["eval_date"])), ("PÉRIODE ÉVALUÉE", e["period_label"]), ("MAÎTRISE DES OUTILS", e["tools_mastery"]), ("ÉVALUATEUR", e["evaluator"])], cols=2)]
    story += section("Grille de notation")
    rows = []
    for k, mx in MAXES.items():
        pct = e[k] / mx
        bar = Drawing(46 * mm, 4 * mm)
        from reportlab.graphics.shapes import Rect
        bar.add(Rect(0, 0.5 * mm, 46 * mm, 3 * mm, fillColor=LINE, strokeColor=None))
        bar.add(Rect(0, 0.5 * mm, 46 * mm * pct, 3 * mm, fillColor=GREEN if pct >= 0.7 else (ORANGE if pct >= 0.5 else RED), strokeColor=None))
        rows.append([CRITERIA_LABELS[k], bar, P(f"{e[k]:g}", "rb"), P(f"/ {mx}", "r")])
    rows.append([P("TOTAL", "b"), "", P(f"{e['total']:g}", ps("tot", 10, NAVY, True, TA_RIGHT)), P("/ 100", "r")])
    t = grid(["Critères", "Niveau", "Note", "Maximum"], rows, [FW - 46 * mm - 52 * mm, 50 * mm, 20 * mm, 22 * mm - 0.1 * mm][:4] if False else [FW - 96 * mm, 52 * mm, 22 * mm, 22 * mm], align=["L", "L", "R", "R"])
    t.setStyle(TableStyle([("BACKGROUND", (0, len(rows)), (-1, len(rows)), colors.HexColor("#E6EBF7")), ("LINEABOVE", (0, len(rows)), (-1, len(rows)), 1, NAVY)]))
    story.append(t)
    allev = D.q("SELECT total FROM trainee_evaluations WHERE trainee_id=? AND deleted_at IS NULL", (e["trainee_id"],))
    avg = round(sum(x["total"] for x in allev) / len(allev), 1) if allev else e["total"]
    col = GREEN if e["total"] >= 70 else (ORANGE if e["total"] >= 50 else RED)
    res = Table([[[P("NOTE FINALE", ps("r1", 7.5, ORANGE_L, True)), P(f"{e['total']:g} / 100", ps("r2", 18, colors.white, True))],
                  [P("NOTE SUR 20", ps("r3", 7.5, ORANGE_L, True)), P(f"{e['note20']:g} / 20", ps("r4", 18, colors.white, True))],
                  [P(f"MOYENNE ({len(allev)} cotation{'s' if len(allev) > 1 else ''})", ps("r5", 7.5, ORANGE_L, True)), P(f"{avg:g} / 100", ps("r6", 18, colors.white, True))],
                  [P("APPRÉCIATION", ps("r7", 7.5, ORANGE_L, True)), P(e["appreciation"] or "", ps("r8", 18, colors.white, True))]]], colWidths=[FW * 0.23, FW * 0.23, FW * 0.28, FW * 0.26])
    res.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), NAVY), ("LINEBELOW", (0, 0), (-1, -1), 3, col), ("LEFTPADDING", (0, 0), (-1, -1), 12), ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 12)]))
    story += [Spacer(1, 5 * mm), res, Spacer(1, 3 * mm), text_block("OBSERVATIONS DE L'ENCADREUR", e["comments"]),
              signatures(ctx, "L'encadreur", None, "La Direction", None)]
    return make_pdf(ctx, title="Fiche de cotation", number=e["number"], story=story, verify=("evaluation", eid), right_lines=[("Date", fmt_date(e["eval_date"]))])


# --------------------------------------------------------------------------- #
#  Rapport garage
# --------------------------------------------------------------------------- #
def report(ctx, rid):
    r = need(D.one("SELECT * FROM garage_reports WHERE id=?", (rid,)), "Rapport")
    d = json.loads(r["data_json"])
    kpi = lambda label, val, col=NAVY: Table([[P(label, ps("k1", 7, MUTED, True)), ], [P(val, ps("k2", 13, col, True))]], colWidths=[(FW - 9 * mm) / 4],
                                               style=[("BACKGROUND", (0, 0), (-1, -1), SOFT), ("LINEBEFORE", (0, 0), (0, -1), 2.5, col if col != NAVY else BLUE), ("LEFTPADDING", (0, 0), (-1, -1), 9),
                                                      ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)])
    row = Table([[kpi("RECETTES ENCAISSÉES", ctx.money(d["revenue"]), GREEN), kpi("DÉPENSES", ctx.money(d["expenses"]), RED),
                  kpi("BÉNÉFICE ESTIMÉ", ctx.money(d["profit"]), GREEN if d["profit"] >= 0 else RED), kpi("FACTURÉ", ctx.money(d["invoiced"]), BLUE)]],
                colWidths=[(FW) / 4] * 4)
    row.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    story = [P(f"Période : du {fmt_date(d['from'])} au {fmt_date(d['to'])}", ps("pp", 10, NAVY, True)), Spacer(1, 3 * mm), row]
    if d["series"]:
        story += section("Recettes et dépenses")
        dr = Drawing(FW, 62 * mm)
        ch = VerticalBarChart()
        ch.x, ch.y, ch.width, ch.height = 30, 22, FW - 45, 36 * mm
        ch.data = [[s["revenue"] for s in d["series"]], [s["expenses"] for s in d["series"]]]
        ch.categoryAxis.categoryNames = [s["label"][-5:] if d["granularity"] == "jour" else s["label"] for s in d["series"]]
        ch.categoryAxis.labels.fontSize = 6.5
        ch.categoryAxis.labels.fontName = ch.valueAxis.labels.fontName = "Helvetica"
        ch.categoryAxis.labels.angle = 30 if len(d["series"]) > 8 else 0
        ch.categoryAxis.labels.dy = -6
        ch.valueAxis.labels.fontSize = 6.5
        ch.valueAxis.valueMin = 0
        ch.bars[0].fillColor, ch.bars[1].fillColor = BLUE, ORANGE
        ch.bars.strokeColor = None
        ch.groupSpacing = 6
        ch.valueAxis.gridStrokeColor = LINE
        ch.valueAxis.visibleGrid = True
        dr.add(ch)
        lg = Legend()
        lg.x, lg.y, lg.fontSize, lg.alignment, lg.fontName = FW - 120, 60 * mm, 7.5, "right", "Helvetica"
        lg.colorNamePairs = [(BLUE, "Recettes"), (ORANGE, "Dépenses")]
        lg.dx = lg.dy = 6
        lg.columnMaximum = 1
        dr.add(lg)
        story.append(dr)
    pies = []
    for title_, data_ in (("Dépenses par catégorie", d["by_category"]), ("Encaissements par mode", d["by_method"])):
        if data_:
            dd = Drawing(FW / 2 - 3 * mm, 50 * mm)
            dd.add(String(0, 44 * mm, title_, fontName="Helvetica-Bold", fontSize=8, fillColor=NAVY))
            pie = Pie()
            pie.x, pie.y, pie.width, pie.height = 0, 4 * mm, 34 * mm, 34 * mm
            pie.data = [x["value"] for x in data_[:6]]
            pie.labels = None
            pal = [BLUE, ORANGE, NAVY, GREEN, colors.HexColor("#8E6CEF"), MUTED]
            for i in range(len(pie.data)):
                pie.slices[i].fillColor = pal[i]
                pie.slices[i].strokeColor = colors.white
            dd.add(pie)
            lg = Legend()
            lg.x, lg.y, lg.fontSize, lg.dx, lg.dy, lg.columnMaximum, lg.fontName = 40 * mm, 36 * mm, 7, 6, 6, 6, "Helvetica"
            lg.colorNamePairs = [(pal[i], safe(f"{x['label']} — {ctx.money(x['value'])}")[:34]) for i, x in enumerate(data_[:6])]
            dd.add(lg)
            pies.append(dd)
    if pies:
        story += section("Répartition")
        story.append(Table([pies + [""] * (2 - len(pies))], colWidths=[FW / 2] * 2, style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    story += section("Activité du garage")
    story.append(kv([("VÉHICULES REÇUS", str(d["received"])), ("TRAVAUX TERMINÉS", str(d["finished"])), ("VÉHICULES LIVRÉS", str(d["delivered"])),
                     ("FICHES D'ENTRETIEN", str(d["maintenance"])), ("DIAGNOSTICS", str(d["diagnostics"])), ("FACTURES ÉMISES", str(d["invoices_count"]))], cols=3))
    if d["mechanics"]:
        story += section("Performance des mécaniciens")
        story.append(grid(["Mécanicien", "Reçus", "Terminés", "Main-d'œuvre"], [[m["name"], str(m["assigned"]), str(m["completed"]), ctx.money(m["labor"])] for m in d["mechanics"]],
                          [FW - 90 * mm, 22 * mm, 22 * mm, 46 * mm], align=["L", "R", "R", "R"]))
    if d["works"]:
        story += section("Travaux réalisés")
        story.append(grid(["N°", "Véhicule", "Client", "Terminé le", "Total"], [[w["number"], w["plate"], w["client"], fmt_date(w["done"]), ctx.money(w["total"])] for w in d["works"]],
                          [28 * mm, 26 * mm, FW - 28 * mm - 26 * mm - 26 * mm - 32 * mm, 26 * mm, 32 * mm], align=["L", "L", "L", "L", "R"]))
    if d["top_clients"]:
        story += section("Meilleurs clients")
        story.append(grid(["Client", "Facturé"], [[x["label"], ctx.money(x["value"])] for x in d["top_clients"]], [FW - 40 * mm, 40 * mm], align=["L", "R"]))
    story.append(P(f"Créances en cours (toutes factures impayées) : {ctx.money(d['unpaid'])}", ps("un", 8.5, MUTED, True)))
    story.append(signatures(ctx, "Établi par", None, ctx.s.get("responsible_title") or "La Direction"))
    return make_pdf(ctx, title=r["title"] or "Rapport garage", number=r["number"], story=story, verify=None, right_lines=[("Période", f"{fmt_date(d['from'])} - {fmt_date(d['to'])}")])


# --------------------------------------------------------------------------- #
#  Étiquette pare-brise (dimensions personnalisables)
# --------------------------------------------------------------------------- #
def label(ctx, lid):
    L = need(D.one("""SELECT t.*, v.plate, v.brand, v.model FROM maintenance_labels t JOIN vehicles v ON v.id=t.vehicle_id WHERE t.id=? AND t.deleted_at IS NULL""", (lid,)), "Étiquette")
    w, h = L["width_mm"] * mm, L["height_mm"] * mm
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(w, h))
    c.setTitle(f"Étiquette {L['number']}")
    k = min(w / (80 * mm), h / (50 * mm))   # échelle relative au format de référence 80 × 50
    c.setFillColor(colors.white)
    c.rect(0, 0, w, h, stroke=0, fill=1)
    c.setFillColor(NAVY)
    c.roundRect(1.2 * mm, 1.2 * mm, w - 2.4 * mm, h - 2.4 * mm, 3 * mm * k, stroke=0, fill=1)
    gradient_bar(c, 3 * mm * k, h - 15.2 * mm * k, w - 6 * mm * k, 0.9 * mm * k)
    d = 11.5 * mm * k
    c.setFillColor(colors.white)
    c.circle(3.2 * mm * k + d / 2, h - 3.2 * mm * k - d / 2 - 0.2 * mm, d / 2 + 0.6 * mm * k, stroke=0, fill=1)
    try:
        c.drawImage(ImageReader(ctx.logo_path()), 3.2 * mm * k, h - 3.2 * mm * k - d - 0.2 * mm, d, d, mask="auto")
    except Exception:
        pass
    x0 = 3.2 * mm * k + d + 2.5 * mm * k
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 10.5 * k)
    c.drawString(x0, h - 8 * mm * k, safe(ctx.s["garage_name"]).upper())
    c.setFillColor(ORANGE_L)
    c.setFont("Helvetica-Bold", 5.6 * k)
    c.drawString(x0, h - 11.6 * mm * k, safe(ctx.s["garage_tagline"]).upper())
    # plaque
    c.setFillColor(colors.white)
    c.roundRect(3.2 * mm * k, h - 25.5 * mm * k, 36 * mm * k, 8.2 * mm * k, 1.5 * mm * k, stroke=0, fill=1)
    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 11.5 * k)
    c.drawCentredString(3.2 * mm * k + 18 * mm * k, h - 23 * mm * k, safe(L["plate"]))
    c.setFillColor(colors.HexColor("#B9C6E4"))
    c.setFont("Helvetica", 6.3 * k)
    c.drawString(3.2 * mm * k, h - 29.3 * mm * k, safe(f"{L['brand']} {L['model'] or ''}")[:26])
    c.drawString(3.2 * mm * k, h - 33 * mm * k, safe(f"Dernière vidange : {fmt_date(L['last_service_date'])}"))
    c.drawString(3.2 * mm * k, h - 36.4 * mm * k, safe(f"Kilométrage : {L['mileage']:,} km".replace(",", " ")) if L["mileage"] is not None else "")
    c.drawString(3.2 * mm * k, h - 39.8 * mm * k, safe(f"Huile : {L['oil_type'] or '—'}")[:34])
    # prochaine vidange
    bx = 43 * mm * k
    c.setFillColor(ORANGE)
    c.roundRect(bx, h - 36 * mm * k, w - bx - 3.2 * mm * k, 19 * mm * k, 2 * mm * k, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 5.8 * k)
    c.drawCentredString(bx + (w - bx - 3.2 * mm * k) / 2, h - 21.2 * mm * k, "PROCHAINE VIDANGE")
    c.setFont("Helvetica-Bold", 10 * k)
    c.drawCentredString(bx + (w - bx - 3.2 * mm * k) / 2, h - 26.8 * mm * k, safe(fmt_date(L["next_service_date"]) or "—"))
    c.setFont("Helvetica-Bold", 9 * k)
    c.drawCentredString(bx + (w - bx - 3.2 * mm * k) / 2, h - 32.2 * mm * k, safe(f"{L['next_service_km']:,} km".replace(",", " ")) if L["next_service_km"] else "—")
    # QR + téléphone
    qs = 10 * mm * k
    draw_qr(c, ctx.verify_url("label", lid), w - 3.2 * mm * k - qs, 3.2 * mm * k + 0.6 * mm, qs)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 6.6 * k)
    c.drawString(3.2 * mm * k, 4.6 * mm * k, safe("Tél : " + (ctx.s["phones"] or ""))[:48])
    c.showPage()
    c.save()
    return buf.getvalue()


BUILDERS = {"invoice": lambda c, i: commercial(c, "invoice", i), "proforma": lambda c, i: commercial(c, "proforma", i),
            "maintenance": maintenance, "workorder": workorder, "receipt": receipt, "diagreport": diagreport, "cause": cause, "evaluation": evaluation,
            "report": report, "label": label}


def build(dtype, did, base_url):
    if dtype not in BUILDERS:
        raise ApiError("Type de document inconnu", 404)
    return BUILDERS[dtype](Ctx(base_url), did)
