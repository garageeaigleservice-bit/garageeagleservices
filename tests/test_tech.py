"""Diagnostic avancé, décodage VIN et recherche de pièces exactes."""
import pytest
from server import techdata as T


# ---------------- Décodeur ----------------
def test_vin_checkdigit_and_year():
    d = T.decode("1HGCM82633A004352")          # VIN d'exemple classique (chiffre de contrôle valide)
    assert d["kind"] == "vin" and d["valid"] and d["check_digit"]["ok"] and d["year"] == 2003 and d["country"] == "États-Unis"


def test_vin_rejects_forbidden_letters():
    d = T.decode("JTEBUOFJ10K12345X")
    assert not d["valid"] and "I, O ou Q" in d["warnings"][0]


def test_japanese_frame_number():
    d = T.decode("KUN25-0123456")
    assert d["kind"] == "frame" and d["brand"] == "Toyota" and d["model"] == "Hilux" and d["engine_code"] == "2KD-FTV"
    assert T.decode("GUN126 8001234")["model_code"] == "GUN126"
    assert T.decode("WGY61-012345")["model"] == "Patrol"


def test_dtc_lookup():
    assert T.lookup_dtc("p0301")["description"].endswith("cylindre 1")
    u = T.lookup_dtc("P1299")
    assert u and not u["known"] and "constructeur" in u["description"]
    assert T.lookup_dtc("X9999") is None


# ---------------- Moteur d'analyse ----------------
def test_analysis_cross_checks():
    a = T.analyze(["perte_puissance"], ["P0299"], {"ltft": "15"}, {"moteur": {"filtre_air": "fail"}})
    top = [c["id"] for c in a["causes"][:3]]
    assert "turbo" in top or "prise_air" in top or "filtre_air" in top
    assert a["health"] < 100 and a["urgency"] in ("rapide", "surveiller")


def test_analysis_critical_immobilise():
    a = T.analyze(["pedale_molle"], [], {"pads_front": "2"}, {})
    assert a["urgency"] == "immobiliser" and a["critical"]


def test_measure_eval():
    assert T.eval_measure("charge", "14.2")["status"] == "ok"
    assert T.eval_measure("charge", "12.6")["status"] == "fail"
    assert T.eval_measure("compression", "28;27;21;28")["status"] == "fail"


# ---------------- API ----------------
@pytest.fixture(scope="module")
def setup(admin):
    cid = admin.post("/api/clients", {"name": "Client Tech", "kind": "particulier", "phone": "+243810000222"}).json["id"]
    vid = admin.post("/api/vehicles", {"client_id": cid, "brand": "Toyota", "model": "Hilux", "plate": "TECH 001", "year": 2018,
                                       "vin": "MR0HA3CD5J0999999", "model_code": "GUN126", "engine_code": "1GD-FTV"}).json["id"]
    pid = admin.post("/api/parts", {"oem_ref": "T-PAD-1", "name": "Plaquettes test", "category": "Freinage"}).json["id"]
    admin.post(f"/api/parts/{pid}/fitments", {"brand": "Toyota", "model": "Hilux", "model_code": "GUN12", "year_from": 2015})
    pid2 = admin.post("/api/parts", {"oem_ref": "T-OF-1", "name": "Filtre test 1KD", "category": "Filtres"}).json["id"]
    admin.post(f"/api/parts/{pid2}/fitments", {"brand": "Toyota", "engine_code": "1KD-FTV"})
    return dict(cid=cid, vid=vid, pid=pid, pid2=pid2)


def test_parts_search_exact_and_exclusion(admin, setup):
    r = admin.get(f"/api/parts/search?vehicle_id={setup['vid']}")
    assert r.status_code == 200
    refs = {x["oem_ref"]: x for x in r.json["results"]}
    assert refs["T-PAD-1"]["level"] == "exacte"
    assert "T-OF-1" not in refs            # autre moteur : exclu
    old = admin.get("/api/parts/search?vin=GUN126-8001234&year=2012").json
    assert "T-PAD-1" not in {x["oem_ref"] for x in old["results"]}   # hors plage d'années


def test_vin_learning_and_confirm(admin, setup):
    d = admin.get("/api/vin/decode?vin=MR0HA3CD1J0555555").json        # même préfixe que le véhicule enregistré
    assert d["match"] and d["match"]["by"] == "vin_prefix" and d["engine_code"] == "1GD-FTV"
    assert admin.post(f"/api/parts/{setup['pid']}/confirm", {"vehicle_id": setup["vid"], "exact_vin": True}).status_code == 200
    top = admin.get("/api/parts/search?vin=MR0HA3CD5J0999999").json["results"][0]
    assert top["oem_ref"] == "T-PAD-1" and top["score"] >= 100


def test_advanced_diagnostic_flow(admin, setup):
    body = {"client_id": setup["cid"], "vehicle_id": setup["vid"], "fee": 20, "symptoms": ["bruit_freinage"], "codes": ["P0299", "bad"],
            "measures": {"pads_front": "2"}, "checks": {"freinage": {"plaquettes": "fail"}},
            "selected_parts": [{"part_id": setup["pid"], "description": "Plaquettes test", "qty": 1, "unit_price": 40}]}
    r = admin.post("/api/diagnostics/advanced", body)
    assert r.status_code == 201, r.json
    d = r.json
    assert d["urgency"] == "immobiliser" and d["health_score"] is not None and d["receipt_number"]
    assert [c["code"] for c in d["codes"]] == ["P0299"] and d["anomalies"]
    assert admin.get(f"/api/documents/diagreport/{d['id']}/pdf").status_code == 200
    pro = admin.post(f"/api/diagnostics/{d['id']}/to-proforma").json
    items = admin.get(f"/api/proformas/{pro['id']}").json["items"]
    assert any(i["kind"] == "piece" and i["unit_price"] == 40 for i in items)
    again = admin.post("/api/diag/analyze", {"vehicle_id": setup["vid"], "codes": ["P0299"]}).json
    assert again["codes"][0].get("recurrent")


def test_advanced_requires_data(admin, setup):
    r = admin.post("/api/diagnostics/advanced", {"client_id": setup["cid"], "vehicle_id": setup["vid"]})
    assert r.status_code == 422


def test_parts_rbac(make_user, setup):
    sto = make_user("encad1", "encadreur")
    assert sto.get("/api/parts/search?vin=KUN25-0123456").status_code == 403
    meca = make_user("meca2", "mecanicien")
    assert meca.get("/api/parts/search?vin=KUN25-0123456").status_code == 200
    assert meca.post("/api/parts", {"oem_ref": "X", "name": "x"}).status_code == 403
    assert meca.post("/api/parts/import", {"csv": "a;b"}).status_code == 403


def test_csv_import(admin):
    csv = ("reference;designation;categorie;marque_vehicule;modele;code_modele;code_moteur;annee_debut;annee_fin;equivalences\n"
           "IMP-1;Filtre importé;Filtres;Toyota;Prado;GDJ15;1GD-FTV;2015;;Denso:D-1|Sakura:S-1\n"
           "IMP-1;Filtre importé;Filtres;Toyota;Fortuner;GUN15;1GD-FTV;2015;;\n"
           ";sans ref;;;;;;;;\n")
    r = admin.post("/api/parts/import", {"csv": csv}).json
    assert r["created"] == 1 and r["updated"] == 1 and r["fitments"] == 2 and len(r["errors"]) == 1
    res = admin.get("/api/parts/search?vin=GDJ150-0012345").json["results"]
    assert any(x["oem_ref"] == "IMP-1" and x["level"] == "exacte" for x in res)
