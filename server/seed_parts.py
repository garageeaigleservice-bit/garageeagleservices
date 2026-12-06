"""Données de démonstration du catalogue de pièces et du diagnostic avancé.
Usage : python -m server.seed_parts   (appelé aussi par seed_demo)

ATTENTION : références « DEMO-… » fictives, destinées uniquement à la démonstration.
Remplacez-les par votre catalogue réel (import CSV dans Pièces & VIN → Catalogue)."""
import os
import sys

os.environ.setdefault("EAGLE_NO_WORKER", "1")
DEMO_PW = "Demo@Eagle2026"

VEHICLES = {  # plaque : (VIN / châssis de démonstration, code modèle, code moteur)
    "8428 NF 08": ("MR0HA3CD5J0123456", "GUN126", "1GD-FTV"),
    "6168 PK 08": ("GDJ150-0012345", "GDJ150", "1GD-FTV"),
    "9348 TC 08": ("KDH201-8012345", "KDH201", "2KD-FTV"),
    "2827 LR 08": ("ZRE142-6012345", "ZRE142", None),
    "5371 FD 08": ("MR0GA3FS5K0123456", "GUN156", "1GD-FTV"),
    "9977 AL 08": ("VDJ79-0123456", "VDJ79", "1VD-FTV"),
    "6425 AD 08": ("WGY61-012345", "Y61", None),
}

PARTS = [  # ref, désignation, catégorie, marque, sku stock, compatibilités, équivalences
    ("DEMO-OF-1GD", "Filtre à huile — moteurs 1GD / 2GD-FTV", "Filtres", "Toyota", "FLT-HUI",
     [dict(brand="Toyota", engine_code="1GD-FTV"), dict(brand="Toyota", engine_code="2GD-FTV")], [("Denso", "DEMO-DN-150"), ("Sakura", "DEMO-SK-1GD")]),
    ("DEMO-OF-1KD", "Filtre à huile — moteurs 1KD / 2KD-FTV", "Filtres", "Toyota", None,
     [dict(brand="Toyota", engine_code="1KD-FTV"), dict(brand="Toyota", engine_code="2KD-FTV")], [("Sakura", "DEMO-SK-1KD")]),
    ("DEMO-AF-GUN", "Filtre à air — Hilux / Fortuner (GUN)", "Filtres", "Toyota", "FLT-AIR",
     [dict(brand="Toyota", model="Hilux", model_code="GUN12", year_from=2015), dict(brand="Toyota", model="Fortuner", model_code="GUN15", year_from=2015)], []),
    ("DEMO-FF-1GD", "Filtre à gasoil — moteurs 1GD / 2GD-FTV", "Filtres", "Toyota", "FLT-GAS",
     [dict(brand="Toyota", engine_code="1GD-FTV"), dict(brand="Toyota", engine_code="2GD-FTV")], []),
    ("DEMO-PAD-GUN12", "Plaquettes de frein avant — Hilux 8e gén.", "Freinage", "Toyota", "FRN-PAV",
     [dict(brand="Toyota", model="Hilux", model_code="GUN12", year_from=2015, position="Essieu avant", qty=1)], [("Akebono", "DEMO-AK-GUN")]),
    ("DEMO-PAD-KUN", "Plaquettes de frein avant — Hilux 7e gén.", "Freinage", "Toyota", None,
     [dict(brand="Toyota", model="Hilux", model_code="KUN", year_from=2004, year_to=2015, position="Essieu avant", qty=1)], []),
    ("DEMO-DISC-GUN12", "Disque de frein avant — Hilux 8e gén.", "Freinage", "Toyota", "FRN-DIS",
     [dict(brand="Toyota", model="Hilux", model_code="GUN12", year_from=2015, position="Essieu avant", qty=2)], []),
    ("DEMO-SHOCK-J150", "Amortisseur avant — Land Cruiser Prado J150", "Suspension", "Toyota", "AMO-AV",
     [dict(brand="Toyota", model="Land Cruiser Prado", model_code="GDJ15", qty=2), dict(brand="Toyota", model="Land Cruiser Prado", model_code="KDJ15", qty=2)], [("KYB", "DEMO-KYB-150")]),
    ("DEMO-TB-1KD", "Kit de distribution — moteurs 1KD / 2KD-FTV", "Distribution", "Toyota", "KIT-DIS",
     [dict(brand="Toyota", engine_code="1KD-FTV"), dict(brand="Toyota", engine_code="2KD-FTV")], []),
    ("DEMO-BELT-1GD", "Courroie d'accessoires — moteur 1GD-FTV", "Distribution", "Toyota", "CRS-ACC", [dict(brand="Toyota", engine_code="1GD-FTV")], []),
    ("DEMO-PAD-LC70", "Plaquettes de frein avant — Land Cruiser 70", "Freinage", "Toyota", None,
     [dict(brand="Toyota", model="Land Cruiser 70", model_code="VDJ7"), dict(brand="Toyota", model="Land Cruiser 70", model_code="HZJ7")], []),
    ("DEMO-SPARK-ZR", "Bougie d'allumage — Corolla E140/E150", "Allumage", "NGK", "BGE-NGK", [dict(brand="Toyota", model="Corolla", model_code="ZRE1", qty=4)], []),
    ("DEMO-TYRE-265", "Pneu 265/65 R17", "Pneumatiques", "—", "PNE-265",
     [dict(brand="Toyota", model="Hilux", model_code="GUN12"), dict(brand="Toyota", model="Land Cruiser Prado", model_code="GDJ15"), dict(brand="Toyota", model="Fortuner", model_code="GUN15")], []),
    ("DEMO-BAT-70", "Batterie 12V 70 Ah", "Électricité", "—", "BAT-70", [dict()], []),
    ("DEMO-H4", "Ampoule H4 55/60 W", "Électricité", "—", "AMP-H4", [dict()], []),
]


def main():
    from . import db as D
    from .app import create_app
    app = create_app(background=False)
    c = app.test_client()
    r = c.post("/api/auth/login", json={"identifier": "admin", "password": DEMO_PW})
    if r.status_code != 200:
        raise SystemExit("Connexion admin (mot de passe de démo) impossible : chargez d'abord la démo (python -m server.seed_demo).")
    h = {"Authorization": "Bearer " + r.json["access_token"]}

    def api(m, path, body=None, ok=True):
        rr = getattr(c, m)(path, json=body, headers=h)
        if ok and rr.status_code >= 300:
            raise SystemExit(f"{m.upper()} {path} → {rr.status_code} {rr.json}")
        return rr.json

    with app.app_context():
        if D.val("SELECT count(*) FROM parts", (), 0):
            print("Catalogue de pièces déjà présent : rien à faire.")
            return
        vids = {v["plate"]: v["id"] for v in D.q("SELECT id, plate FROM vehicles WHERE deleted_at IS NULL")}
        sku = {s["sku"]: s["id"] for s in D.q("SELECT id, sku FROM stock_items WHERE deleted_at IS NULL")}
    for plate, (vin, mc, ec) in VEHICLES.items():
        if plate in vids:
            api("put", f"/api/vehicles/{vids[plate]}", {"vin": vin, "model_code": mc, "engine_code": ec})
    pid_by_ref = {}
    for ref, name, cat, brand, s, fits, xrefs in PARTS:
        p = api("post", "/api/parts", {"oem_ref": ref, "name": name, "category": cat, "part_brand": brand, "stock_item_id": sku.get(s) if s else None,
                                      "notes": "Donnée de démonstration — référence fictive."})
        pid_by_ref[ref] = p["id"]
        for f in fits:
            api("post", f"/api/parts/{p['id']}/fitments", f)
        for mk, rf in xrefs:
            api("post", f"/api/parts/{p['id']}/crossrefs", {"maker": mk, "ref": rf})
    hilux = vids.get("8428 NF 08")
    if hilux:
        api("post", f"/api/parts/{pid_by_ref['DEMO-PAD-GUN12']}/confirm", {"vehicle_id": hilux, "exact_vin": True})
        with app.app_context():
            v = D.one("SELECT client_id FROM vehicles WHERE id=?", (hilux,))
            tech = D.val("SELECT id FROM employees WHERE kind='chef_mecanicien' LIMIT 1")
        api("post", "/api/diagnostics/advanced", {
            "client_id": v["client_id"], "vehicle_id": hilux, "mileage": 91250, "fee": 25, "technician_id": tech,
            "symptoms": ["perte_puissance", "fumee_noire", "bruit_freinage"], "codes": ["P0299", "P0101"],
            "measures": {"batt_rest": "12.5", "charge": "14.1", "ltft": "4", "pads_front": "2.5", "brake_fluid": "1.5", "tread": "4.2"},
            "checks": {"moteur": {"huile": "ok", "filtre_air": "fail", "courroie": "ok"}, "freinage": {"plaquettes": "fail", "disques": "warn", "liquide": "ok"},
                       "trains": {"amortisseurs": "ok", "rotules": "ok"}},
            "selected_parts": [{"part_id": pid_by_ref["DEMO-AF-GUN"], "stock_item_id": sku.get("FLT-AIR"), "description": "Filtre à air — Hilux / Fortuner (GUN)", "qty": 1, "unit_price": 12},
                               {"part_id": pid_by_ref["DEMO-PAD-GUN12"], "stock_item_id": sku.get("FRN-PAV"), "description": "Plaquettes de frein avant — Hilux 8e gén.", "qty": 1, "unit_price": 40}]})
    with app.app_context():
        D.commit()
    print(f"Catalogue de démonstration : {len(PARTS)} pièces, {len(VEHICLES)} véhicules codifiés, 1 diagnostic avancé.")


if __name__ == "__main__":
    main()
    sys.exit(0)
