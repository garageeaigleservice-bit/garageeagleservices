"""Données de démonstration réalistes (garage de Mbuji-Mayi), créées via l'API réelle
pour appliquer toutes les règles métier. Usage : python -m server.seed_demo [--force]

ATTENTION : ces comptes ont un mot de passe connu (démo). Ne pas utiliser en production.
"""
import os
import random
import sys
from datetime import date, timedelta

os.environ.setdefault("EAGLE_NO_WORKER", "1")
DEMO_PW = "Demo@Eagle2026"


def main(force=False):
    from . import db as D
    from .app import create_app
    from .security import hash_password

    app = create_app(background=False)
    random.seed(42)
    today = date.today()
    d = lambda n: (today - timedelta(days=n)).isoformat()

    with app.app_context():
        if D.val("SELECT count(*) FROM clients", (), 0) and not force:
            print("La base contient déjà des données. Utilisez --force pour ajouter la démo quand même.")
            return
        D.ex("UPDATE users SET password_hash=?, must_change_password=0 WHERE username='admin'", (hash_password(DEMO_PW),))
        D.commit()

    c = app.test_client()
    tokens = {}

    def login(who):
        if who not in tokens:
            r = c.post("/api/auth/login", json={"identifier": who, "password": DEMO_PW})
            assert r.status_code == 200, (who, r.json)
            tokens[who] = {"Authorization": "Bearer " + r.json["access_token"]}
        return tokens[who]

    def api(method, path, body=None, who="admin", ok=True):
        r = getattr(c, method)(path, json=body, headers=login(who))
        if ok and r.status_code >= 300:
            raise SystemExit(f"{method.upper()} {path} → {r.status_code} {r.json}\n{body}")
        return r.json

    # ---- Personnel ------------------------------------------------------- #
    staff_def = [
        ("Joseph Mulumba", "direction", "Directeur général", "Gestion générale"), ("Léon Kabongo", "chef_mecanicien", "Chef mécanicien", "Moteur & diagnostic"),
        ("Fiston Tshilumba", "mecanicien", "Mécanicien", "Mécanique générale"), ("Héritier Mbuyamba", "mecanicien", "Mécanicien", "Freinage & trains roulants"),
        ("Trésor Kanyinda", "mecanicien", "Électricien auto", "Électricité & électronique"), ("Godé Mpoyi", "mecanicien", "Mécanicien", "Climatisation"),
        ("Nadège Kapinga", "secretaire", "Secrétaire", None), ("Bienvenu Muamba", "comptable", "Comptable", None), ("Pascal Lukusa", "encadreur", "Encadreur", "Formation pratique")]
    emp = {}
    for i, (n, k, pos, sp) in enumerate(staff_def):
        r = api("post", "/api/staff", {"full_name": n, "kind": k, "position": pos, "specialty": sp, "phone": f"+24381{random.randint(1000000, 9999999)}",
                                       "hire_date": d(300 - i * 12), "salary": 150 if k == "mecanicien" else 300})
        emp[n] = r["id"]
    mechs = [emp[n] for n, k, *_ in staff_def if k in ("mecanicien", "chef_mecanicien")]

    # ---- Fournisseurs & stock ------------------------------------------- #
    sup = {}
    for n, ph in [("Auto Pièces Kasaï", "+243990001122"), ("Lubrifiants du Centre", "+243810004455"), ("Garage Import Lubumbashi", "+243970123456"), ("Batteries Plus RDC", "+243820987654")]:
        sup[n] = api("post", "/api/suppliers", {"name": n, "phone": ph, "contact": "Service commercial"})["id"]
    stock_def = [
        ("LUB-5W30", "Huile moteur 5W-30 (bidon 5 L)", "Lubrifiants", "bidon", 26, 8, 28, 38, "Lubrifiants du Centre"),
        ("LUB-10W40", "Huile moteur 10W-40 (bidon 5 L)", "Lubrifiants", "bidon", 20, 8, 24, 33, "Lubrifiants du Centre"),
        ("LUB-ATF", "Huile de boîte ATF (litre)", "Lubrifiants", "litre", 30, 10, 7, 11, "Lubrifiants du Centre"),
        ("FLT-HUI", "Filtre à huile", "Filtres", "pièce", 40, 12, 4, 8, "Auto Pièces Kasaï"), ("FLT-AIR", "Filtre à air", "Filtres", "pièce", 28, 10, 6, 12, "Auto Pièces Kasaï"),
        ("FLT-GAS", "Filtre à gasoil", "Filtres", "pièce", 22, 8, 8, 15, "Auto Pièces Kasaï"), ("FLT-HAB", "Filtre d'habitacle", "Filtres", "pièce", 15, 6, 5, 10, "Auto Pièces Kasaï"),
        ("FRN-PAV", "Plaquettes de frein avant", "Freinage", "jeu", 14, 5, 22, 40, "Garage Import Lubumbashi"), ("FRN-PAR", "Plaquettes de frein arrière", "Freinage", "jeu", 2, 4, 18, 34, "Garage Import Lubumbashi"),
        ("FRN-DIS", "Disque de frein avant", "Freinage", "pièce", 8, 4, 30, 55, "Garage Import Lubumbashi"), ("FRN-LIQ", "Liquide de frein DOT4 (500 ml)", "Freinage", "pièce", 18, 6, 4, 8, "Auto Pièces Kasaï"),
        ("BAT-70", "Batterie 12V 70 Ah", "Électricité", "pièce", 9, 3, 75, 110, "Batteries Plus RDC"), ("BAT-100", "Batterie 12V 100 Ah", "Électricité", "pièce", 1, 3, 105, 150, "Batteries Plus RDC"),
        ("BGE-NGK", "Bougie d'allumage NGK", "Allumage", "pièce", 48, 16, 3, 7, "Auto Pièces Kasaï"), ("CRS-ACC", "Courroie d'accessoires", "Distribution", "pièce", 10, 4, 14, 28, "Auto Pièces Kasaï"),
        ("KIT-DIS", "Kit de distribution complet", "Distribution", "kit", 5, 2, 90, 160, "Garage Import Lubumbashi"), ("AMO-AV", "Amortisseur avant", "Suspension", "pièce", 12, 4, 38, 70, "Garage Import Lubumbashi"),
        ("AMP-H4", "Ampoule H4 55/60 W", "Électricité", "pièce", 30, 10, 2, 5, "Auto Pièces Kasaï"), ("LIQ-REF", "Liquide de refroidissement (5 L)", "Entretien", "bidon", 14, 5, 12, 22, "Lubrifiants du Centre"),
        ("PNE-265", "Pneu 265/65 R17", "Pneumatiques", "pièce", 8, 4, 95, 140, "Garage Import Lubumbashi"), ("BAL-ESS", "Balai d'essuie-glace", "Entretien", "pièce", 20, 6, 3, 7, "Auto Pièces Kasaï"),
        ("GAZ-CLM", "Gaz climatisation R134a (recharge)", "Climatisation", "recharge", 10, 4, 12, 30, "Garage Import Lubumbashi")]
    stock = {}
    for sku, n, cat, u, q, mn, cp, sp, sn in stock_def:
        r = api("post", "/api/stock", {"sku": sku, "name": n, "category": cat, "unit": u, "qty": q, "min_qty": mn, "cost_price": cp, "sale_price": sp, "supplier_id": sup[sn]})
        stock[sku] = (r["id"], n, sp, q <= mn)

    # ---- Utilisateurs --------------------------------------------------- #
    roles = {r["code"]: r["id"] for r in api("get", "/api/roles/options")["items"]}
    trainee_ids = {}
    for n, sch, fld, sup_n in [("Merveille Kasongo", "ISTA Mbuji-Mayi", "Mécanique automobile", "Pascal Lukusa"), ("Gédéon Tshiala", "ITI Diulu", "Électricité automobile", "Pascal Lukusa"),
                               ("Ruth Mwanza", "Institut Technique Kasaï", "Mécanique générale", "Pascal Lukusa"), ("Jonathan Ntumba", "ISP Mbuji-Mayi", "Électromécanique", "Léon Kabongo")]:
        trainee_ids[n] = api("post", "/api/trainees", {"full_name": n, "school": sch, "field": fld, "start_date": d(120), "end_date": (today + timedelta(days=60)).isoformat(),
                                                      "supervisor_id": emp[sup_n], "phone": f"+24399{random.randint(1000000, 9999999)}"})["id"]
    users = [("directeur", "Joseph Mulumba", "directeur", emp["Joseph Mulumba"], None), ("secretaire", "Nadège Kapinga", "secretaire", emp["Nadège Kapinga"], None),
             ("comptable", "Bienvenu Muamba", "comptable", emp["Bienvenu Muamba"], None), ("chef", "Léon Kabongo", "chef_mecanicien", emp["Léon Kabongo"], None),
             ("mecanicien", "Fiston Tshilumba", "mecanicien", emp["Fiston Tshilumba"], None), ("encadreur", "Pascal Lukusa", "encadreur", emp["Pascal Lukusa"], None),
             ("stagiaire", "Merveille Kasongo", "stagiaire", None, trainee_ids["Merveille Kasongo"])]
    for un, fn, rc, eid, tid in users:
        api("post", "/api/users", {"username": un, "full_name": fn, "role_id": roles[rc], "employee_id": eid, "trainee_id": tid, "password": DEMO_PW, "email": f"{un}@eagle-services.cd"})
    with app.app_context():
        D.ex("UPDATE users SET must_change_password=0")
        D.commit()

    # ---- Clients & véhicules -------------------------------------------- #
    cl_def = [("Jean-Claude Mukendi", "particulier"), ("Marie-Louise Kabeya", "particulier"), ("Patrick Tshimanga", "particulier"), ("Espérance Mbuyi", "particulier"),
              ("Dieudonné Kalala", "particulier"), ("Christelle Ngoyi", "particulier"), ("Alain Tshibangu", "particulier"), ("Rachel Ilunga", "particulier"),
              ("Papy Mutombo", "particulier"), ("Sylvie Kazadi", "particulier"), ("Transport Kasaï Express SARL", "entreprise"), ("Clinique Bonne Santé", "entreprise"),
              ("Diamant Logistics", "entreprise"), ("ONG Espoir du Kasaï", "entreprise")]
    clients = []
    for n, k in cl_def:
        ph = f"+24381{random.randint(1000000, 9999999)}" if random.random() < .6 else f"+24399{random.randint(1000000, 9999999)}"
        clients.append(api("post", "/api/clients", {"name": n, "kind": k, "phone": ph, "email": None if k == "particulier" else n.split()[0].lower() + "@mail.cd",
                                                    "address": random.choice(["Av. Kasaï N°12, C/Diulu", "Av. de la Libération N°45, C/Bipemba", "Av. Lumumba N°8, C/Muya", "Av. Miba N°102, C/Diulu"])})["id"])
    veh_def = [("Toyota", "Hilux", 2018, "Diesel", "Pick-up", "Blanc"), ("Toyota", "Land Cruiser Prado", 2016, "Diesel", "4x4", "Gris"), ("Toyota", "Hiace", 2015, "Diesel", "Minibus", "Blanc"),
               ("Toyota", "Corolla", 2012, "Essence", "Berline", "Argent"), ("Nissan", "Navara", 2019, "Diesel", "Pick-up", "Noir"), ("Mitsubishi", "L200", 2017, "Diesel", "Pick-up", "Rouge"),
               ("Suzuki", "Vitara", 2020, "Essence", "SUV", "Bleu"), ("Hyundai", "Tucson", 2018, "Diesel", "SUV", "Blanc"), ("Isuzu", "D-Max", 2019, "Diesel", "Pick-up", "Gris"),
               ("Toyota", "RAV4", 2014, "Essence", "SUV", "Noir"), ("Honda", "CR-V", 2013, "Essence", "SUV", "Argent"), ("Kia", "Sportage", 2017, "Diesel", "SUV", "Blanc"),
               ("Ford", "Ranger", 2020, "Diesel", "Pick-up", "Orange"), ("Mercedes-Benz", "Sprinter", 2016, "Diesel", "Minibus", "Blanc"), ("Toyota", "Fortuner", 2019, "Diesel", "SUV", "Gris"),
               ("Nissan", "Patrol", 2010, "Essence", "4x4", "Beige"), ("Renault", "Duster", 2018, "Diesel", "SUV", "Vert"), ("Toyota", "Land Cruiser 79", 2021, "Diesel", "4x4", "Blanc")]
    vehicles = []
    for i, (b, m, y, f, t, col) in enumerate(veh_def):
        owner = clients[i % len(clients)] if i < len(clients) else clients[10 + (i % 4)]
        vehicles.append((api("post", "/api/vehicles", {"client_id": owner, "brand": b, "model": m, "year": y, "fuel": f, "vtype": t, "color": col,
                                                      "plate": f"{random.randint(1000, 9999)} {random.choice('ABCDEFGHKLMNPRST')}{random.choice('ABCDEFGHKLMNPRST')} 08",
                                                      "vin": "".join(random.choices("ABCDEFGHJKLMNPRSTUVWXYZ0123456789", k=17)), "mileage": random.randint(35000, 210000)})["id"], owner))

    # ---- Entretiens anciens (alertes de rappel) ------------------------- #
    for i, (vid, owner) in enumerate(vehicles[:12]):
        km = api("get", f"/api/vehicles/{vid}")["mileage"]
        age = [210, 190, 175, 150, 120, 95, 60, 40, 25, 15, 8, 3][i]
        typ = "Vidange" if i % 4 else "Révision générale"
        api("post", "/api/maintenance", {"vehicle_id": vid, "service_date": d(age), "mileage": max(km - age * 40, 1000), "service_type": typ,
                                         "work_done": "Vidange moteur, remplacement des filtres, contrôle des niveaux et de l'éclairage." if typ == "Vidange" else "Révision complète : freins, suspension, courroies, niveaux, diagnostic électronique.",
                                         "parts_replaced": "Filtre à huile, filtre à air" if typ == "Vidange" else "Filtre à huile, filtre à air, filtre à gasoil, plaquettes avant",
                                         "oil_used": "5W-30 synthétique" if i % 2 else "10W-40", "oil_quantity": random.choice([5, 6, 7]),
                                         "observations": random.choice(["RAS", "Prévoir changement des pneus avant au prochain passage.", "Légère fuite d'huile au joint de culasse à surveiller.", "Batterie faible, à contrôler."]),
                                         "mechanic_id": random.choice(mechs)})

    # ---- Ordres de travail, factures, paiements ------------------------- #
    templates = [
        ("Vidange et remplacement des filtres", "Vidange moteur, filtre à huile, filtre à air", [("LUB-5W30", 1), ("FLT-HUI", 1), ("FLT-AIR", 1)], 15),
        ("Freins qui grincent à l'arrière", "Remplacement plaquettes avant + contrôle des disques", [("FRN-PAV", 1), ("FRN-LIQ", 1)], 40),
        ("Voyant moteur allumé", "Diagnostic OBD et remise à zéro des défauts", [], 30),
        ("La batterie ne tient plus la charge", "Remplacement batterie, contrôle alternateur", [("BAT-70", 1)], 10),
        ("La climatisation ne refroidit plus", "Recherche de fuite et recharge gaz", [("GAZ-CLM", 1)], 60),
        ("Bruit au niveau du train avant", "Remplacement des amortisseurs avant", [("AMO-AV", 2)], 55),
        ("Surchauffe du moteur", "Purge, remplacement liquide de refroidissement", [("LIQ-REF", 1)], 45),
        ("Démarrage difficile à froid", "Remplacement des bougies et contrôle allumage", [("BGE-NGK", 4)], 25),
        ("Courroie de distribution à remplacer", "Kit de distribution complet", [("KIT-DIS", 1), ("LIQ-REF", 1)], 120),
        ("Feux avant défaillants", "Remplacement des ampoules et contrôle du faisceau", [("AMP-H4", 2)], 20),
        ("Entretien complet avant long voyage", "Vidange, filtres, contrôle freins et pneus", [("LUB-10W40", 1), ("FLT-HUI", 1), ("FLT-AIR", 1), ("FLT-GAS", 1)], 35)]
    methods = ["Espèces", "Espèces", "Mobile money", "Mobile money", "Banque", "Carte"]
    delivered_invoices = []
    for k in range(34):
        age = int(random.triangular(1, 230, 70)) if k < 28 else random.choice([0, 0, 1, 2, 3])
        tpl = random.choice(templates)
        vid, owner = random.choice(vehicles)
        v = api("get", f"/api/vehicles/{vid}")
        parts = [{"stock_item_id": stock[s][0], "description": stock[s][1], "qty": q, "unit_price": stock[s][2]} for s, q in tpl[2]]
        mech = random.choice(mechs)
        wo = api("post", "/api/workorders", {"client_id": owner, "vehicle_id": vid, "mechanic_id": mech, "reported_problem": tpl[0], "planned_work": tpl[1], "labor_cost": tpl[3],
                                           "priority": random.choice(["normale", "normale", "haute", "urgente"]), "received_at": d(age), "mileage_in": v["mileage"] + random.randint(0, 800),
                                           "due_date": d(age - 2), "parts": parts})
        # progression de l'état selon l'ancienneté
        flow = ["diagnostic", "reparation", "termine", "livre"] if age > 6 else random.choice([[], ["diagnostic"], ["diagnostic", "reparation"], ["diagnostic", "reparation", "attente_pieces"], ["diagnostic", "reparation", "termine"]])
        for st in flow:
            api("post", f"/api/workorders/{wo['id']}/status", {"status": st})
        if flow:
            api("post", f"/api/workorders/{wo['id']}/progress", {"description": random.choice(["Pièces contrôlées et montées.", "Essai routier effectué, RAS.", "Démontage et contrôle en cours.", "Client informé de l'avancement par téléphone."])})
        with app.app_context():
            if "termine" in flow:
                D.ex("UPDATE work_orders SET finished_at=? WHERE id=?", (d(max(age - 1, 0)), wo["id"]))
            if "livre" in flow:
                D.ex("UPDATE work_orders SET delivered_at=? WHERE id=?", (d(max(age - 2, 0)), wo["id"]))
            D.commit()
        if "termine" in flow or flow[-1:] == ["reparation"]:
            items = [{"kind": "main_oeuvre", "description": "Main-d'œuvre — " + tpl[1], "qty": 1, "unit_price": tpl[3]}] + [
                {"kind": "piece", "description": p["description"], "qty": p["qty"], "unit_price": p["unit_price"],
                 "stock_item_id": None if stock[s][3] else p["stock_item_id"]} for p, (s, _) in zip(parts, tpl[2])]
            issue = d(max(age - 2, 0))
            disc = random.choice([0, 0, 0, 5, 10])
            inv = api("post", "/api/invoices", {"client_id": owner, "vehicle_id": vid, "work_order_id": wo["id"], "issue_date": issue, "due_date": (date.fromisoformat(issue) + timedelta(days=7)).isoformat(),
                                                "discount_type": "percent", "discount_value": disc, "items": items})
            delivered_invoices.append((inv, issue))
            roll = random.random()
            total = inv["total"]
            pay_day = date.fromisoformat(issue)
            if roll < 0.62:
                api("post", f"/api/invoices/{inv['id']}/payments", {"amount": total, "method": random.choice(methods), "paid_at": min(pay_day, today).isoformat(), "reference": None})
            elif roll < 0.82:
                api("post", f"/api/invoices/{inv['id']}/payments", {"amount": round(total * random.choice([.4, .5, .6]), 2), "method": random.choice(methods), "paid_at": min(pay_day, today).isoformat()})

    # ---- Pro forma ------------------------------------------------------ #
    pros = []
    for i in range(6):
        vid, owner = random.choice(vehicles)
        tpl = random.choice(templates)
        items = [{"kind": "main_oeuvre", "description": "Main-d'œuvre — " + tpl[1], "qty": 1, "unit_price": tpl[3]}] + [
            {"kind": "piece", "description": stock[s][1], "qty": q, "unit_price": stock[s][2]} for s, q in tpl[2]]
        pros.append(api("post", "/api/proformas", {"client_id": owner, "vehicle_id": vid, "issue_date": d(random.randint(0, 9)), "discount_type": "percent", "discount_value": 0, "items": items}))
    api("post", f"/api/proformas/{pros[0]['id']}/status", {"status": "envoye"})
    api("post", f"/api/proformas/{pros[1]['id']}/status", {"status": "valide"})
    api("post", f"/api/proformas/{pros[2]['id']}/status", {"status": "valide"})
    api("post", f"/api/proformas/{pros[2]['id']}/convert")
    api("post", f"/api/proformas/{pros[3]['id']}/status", {"status": "refuse"})

    # remise importante demandée par la secrétaire → en attente d'autorisation
    vid, owner = vehicles[4]
    api("post", "/api/invoices", {"client_id": owner, "vehicle_id": vid, "discount_type": "percent", "discount_value": 25, "due_date": (today + timedelta(days=7)).isoformat(),
                                  "items": [{"kind": "piece", "description": "Pneu 265/65 R17", "qty": 4, "unit_price": 140}, {"kind": "main_oeuvre", "description": "Montage et équilibrage", "qty": 4, "unit_price": 8}]}, who="secretaire")

    # ---- Diagnostics + reçus + bons de cause ---------------------------- #
    diag_def = [("Voyant moteur allumé, perte de puissance", "Capteur de pression turbo défectueux, durites poreuses", "P0299 sous-alimentation turbo ; P0101 débitmètre d'air", [("P0299", "Turbo — sous-alimentation", "élevée"), ("P0101", "Débitmètre d'air — plage/performance", "moyenne")], "Remplacer durites turbo et nettoyer le débitmètre.", 20),
                ("Démarreur qui ne tourne plus", "Batterie sulfatée, cosse corrodée", "Tension batterie 10,8 V à l'arrêt", [("U0100", "Perte de communication ECM", "faible")], "Remplacer batterie, nettoyer les cosses.", 10),
                ("Voyant ABS allumé", "Capteur de roue AV gauche encrassé", "C0035 capteur vitesse roue AV gauche", [("C0035", "Capteur vitesse roue AV gauche", "moyenne")], "Nettoyer ou remplacer le capteur.", 15),
                ("Consommation excessive de carburant", "Sonde lambda vieillissante", "P0171 mélange trop pauvre ; P0420 catalyseur", [("P0171", "Mélange trop pauvre (banc 1)", "moyenne"), ("P0420", "Efficacité catalyseur", "élevée")], "Remplacer la sonde lambda amont.", 20),
                ("Ralenti instable", "Vanne EGR encrassée", "P0401 débit EGR insuffisant", [("P0401", "Débit EGR insuffisant", "moyenne")], "Nettoyage vanne EGR.", 15),
                ("Climatisation en panne", "Compresseur bruyant, manque de gaz", "Pression BP 0,8 bar", [], "Recherche de fuite puis recharge.", 10)]
    diags = []
    for i, (prob, anom, obd, codes, sol, fee) in enumerate(diag_def):
        vid, owner = vehicles[(i * 3) % len(vehicles)]
        diags.append(api("post", "/api/diagnostics", {"client_id": owner, "vehicle_id": vid, "diag_date": d(i * 5), "mileage": 90000 + i * 7000, "reported_problems": prob, "anomalies": anom,
                                                      "obd_results": obd, "codes": [{"code": a, "description": b, "severity": s} for a, b, s in codes], "recommended_solutions": sol, "fee": fee,
                                                      "technician_id": emp["Léon Kabongo"]}, who="chef"))
    api("post", f"/api/receipts/{diags[0]['receipt_id']}/collect", {"method": "Espèces"})
    api("post", f"/api/diagnostics/{diags[1]['id']}/to-proforma")
    causes = []
    for i in range(4):
        dg = diags[i]
        causes.append(api("post", "/api/causes", {"vehicle_id": dg["vehicle_id"], "diagnostic_id": dg["id"], "failure_description": diag_def[i][0], "probable_cause": diag_def[i][1],
                                                  "confirmed_cause": diag_def[i][1] if i < 2 else None, "technical_diagnosis": diag_def[i][2],
                                                  "corrective_work": diag_def[i][4] if i < 2 else None, "parts_needed": "Selon diagnostic", "mechanic_id": emp["Fiston Tshilumba"]}, who="mecanicien"))
    api("post", f"/api/causes/{causes[0]['id']}/validate", who="chef")

    # ---- Cotations ------------------------------------------------------ #
    for n, tid in trainee_ids.items():
        for k, dd in enumerate([60, 20]):
            api("post", "/api/evaluations", {"trainee_id": tid, "eval_date": d(dd), "period_label": "Mi-parcours" if k == 0 else "Évaluation continue",
                                             "theory": random.randint(11, 19), "practical": random.randint(10, 19), "discipline": random.randint(12, 20), "punctuality": random.randint(6, 10),
                                             "safety": random.randint(9, 15), "teamwork": random.randint(9, 15), "tools_mastery": random.choice(["Excellente", "Bonne", "Bonne", "Moyenne"]),
                                             "comments": random.choice(["Stagiaire sérieux et motivé, progression régulière.", "Bon esprit d'équipe. Doit gagner en autonomie sur les diagnostics.", "Très bonne maîtrise des outils, à encourager."])},
                who="directeur" if n == "Jonathan Ntumba" else "encadreur")

    # ---- Dépenses, achats ------------------------------------------------ #
    for m in range(8):
        base = today.replace(day=1)
        y, mo = base.year, base.month - m
        while mo <= 0:
            mo, y = mo + 12, y - 1
        first = date(y, mo, 1)
        if first > today:
            continue
        for cat, desc, amt, meth, day_ in [("Loyer", "Loyer du garage", 400, "Banque", 3), ("Électricité", "Facture SNEL", random.randint(90, 150), "Mobile money", 8),
                                           ("Salaires", "Salaires du personnel", random.randint(900, 1100), "Espèces", 27), ("Transport", "Carburant & déplacements", random.randint(40, 90), "Espèces", 14),
                                           ("Internet / Téléphone", "Forfait internet", 35, "Mobile money", 10), ("Outillage", random.choice(["Clés dynamométriques", "Valise de diagnostic", "Cric hydraulique", "Compresseur"]), random.randint(30, 160), "Espèces", 18)]:
            dt = first + timedelta(days=day_)
            if dt <= today - timedelta(days=0):
                api("post", "/api/expenses", {"category": cat, "description": desc, "amount": amt, "method": meth, "expense_date": dt.isoformat()}, who="comptable")
    pur = api("post", "/api/purchases", {"supplier_id": sup["Batteries Plus RDC"], "order_date": d(4), "items": [{"stock_item_id": stock["BAT-100"][0], "description": "Batterie 12V 100 Ah", "qty": 4, "unit_cost": 105}]}, who="comptable")
    api("post", f"/api/purchases/{pur['id']}/receive", {"record_expense": 1, "method": "Banque"}, who="comptable")
    api("post", "/api/purchases", {"supplier_id": sup["Garage Import Lubumbashi"], "order_date": d(1), "items": [{"stock_item_id": stock["FRN-PAR"][0], "description": "Plaquettes de frein arrière", "qty": 6, "unit_cost": 18}]}, who="comptable")

    # ---- Étiquettes, rapport, clôtures de caisse ------------------------ #
    for vid, _ in vehicles[:3]:
        api("post", "/api/labels", {"vehicle_id": vid, "width_mm": 80, "height_mm": 50, "oil_type": "5W-30 synthétique"}, who="chef")
    api("post", "/api/reports", {"period_type": "mois"}, who="comptable")
    for k in range(6, 0, -1):
        day = d(k)
        info = api("get", f"/api/cash?date={day}", who="comptable")
        api("post", "/api/cash/close", {"date": day, "counted_balance": max(info["expected"], 0)}, who="comptable", ok=False)

    with app.app_context():
        D.commit()
    from .seed_parts import main as seed_parts
    seed_parts()
    print("Démo chargée.")
    print(f"Comptes (mot de passe : {DEMO_PW}) : admin, directeur, secretaire, comptable, chef, mecanicien, encadreur, stagiaire")


if __name__ == "__main__":
    main("--force" in sys.argv)
