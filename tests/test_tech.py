"""Diagnostic avancé, décodage VIN et recherche de pièces exactes."""
import pytest
from server import techdata as T


# ---------------- Décodeur ----------------
def test_vin_checkdigit_and_year():
    d = T.decode("1HGCM82633A004352")          # VIN d'exemple classique (chiffre de contrôle valide)
    assert d["kind"] == "vin" and d["valid"] and d["check_digit"]["ok"] and d["year"] == 2003 and d["country"] == "États-Unis"


def test_vin_rejects_forbidden_letters():
    d = T.decode("JTEBUOFJ10K12345X")      # O saisi à la place de 0 : corrigé et signalé
    assert d["valid"] and d["normalized"] == "JTEBU0FJ10K12345X" and "I, O ni Q" in d["warnings"][0]
    d = T.decode("JTEBU0FJ10K12345")        # 16 caractères : invalide
    assert not d["valid"]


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


def test_vin_typo_autocorrected():
    d = T.decode("JTEBD9EJXOKO17499", [])
    assert d["valid"] and d["normalized"] == "JTEBD9EJX0K017499" and d.get("corrected")


def test_online_decode_enriches(admin, monkeypatch):
    import io, json as _j
    from server import api_tech
    payload = {"Results": [{"Make": "TOYOTA", "Model": "RAV4", "Series": "ASA44L/ASA42L/AVA44L", "EngineModel": "2AZ-FE",
                            "DisplacementL": "2.4", "EngineCylinders": "4", "FuelTypePrimary": "Gasoline", "ModelYear": "",
                            "BodyClass": "Sport Utility Vehicle (SUV)", "DriveType": "4x2", "ErrorCode": "1,11,400"}]}
    calls = []

    def fake(req, timeout=0):
        calls.append(req.full_url)
        return io.BytesIO(_j.dumps(payload).encode())
    monkeypatch.setenv("EAGLE_ONLINE_DECODE", "1")
    monkeypatch.setattr(api_tech.urllib.request, "urlopen", fake)
    api_tech._MEM.clear()
    r = admin.get("/api/vin/decode?vin=JTMZD9EV80J009981")
    assert r.status_code == 200, r.json
    d = r.json
    assert d["brand"] == "Toyota" and d["model"] == "RAV4" and d["model_code"] == "ASA44L" and d["engine_code"] == "2AZ-FE"
    assert d["fuel"] == "Essence" and d["online"]["displacement"] == "2.4 L"
    api_tech._MEM.clear()
    admin.get("/api/vin/decode?vin=JTMZD9EV80J009981")   # 2e appel : servi par le cache en base
    assert len(calls) == 1
    s = admin.get("/api/parts/search?vin=JTMZD9EV80J009981").json
    assert s["profile"]["model"] == "RAV4" and any("partsouq.com/en/catalog/toyota" in x["url"] for x in s["external"])


def test_online_decode_unavailable_is_silent(admin, monkeypatch):
    from server import api_tech

    def boom(req, timeout=0):
        raise OSError("hors ligne")
    monkeypatch.setenv("EAGLE_ONLINE_DECODE", "1")
    monkeypatch.setattr(api_tech.urllib.request, "urlopen", boom)
    api_tech._MEM.clear()
    r = admin.get("/api/vin/decode?vin=JTEBD9EJX0K017499")
    assert r.status_code == 200 and r.json["brand"] == "Toyota" and "online" not in r.json


def test_wmi_all_brands_and_brand_split():
    assert T.decode("WDB9066331S123456")["brand"] == "Mercedes-Benz"
    assert T.decode("LGWEF4A51KF123456")["brand"].startswith("Great Wall")
    d = T.decode("MR0HA3CD5J0123456", [])
    assert d["brand"] == "Toyota" and d["assembly"] == "Thaïlande"


def test_quick_add_reference_with_exact_fitment(admin):
    vin = "WDB9066331S765432"
    body = {"oem_ref": "A 000 420 18 20", "name": "Plaquettes avant Sprinter", "category": "Freinage", "scope": "vin",
            "brand": "Mercedes-Benz", "model": "Sprinter", "vin": vin}
    r = admin.post("/api/parts/quick", body)
    assert r.status_code == 201 and r.json["created"], r.json
    r2 = admin.post("/api/parts/quick", body)                    # même référence, même véhicule : pas de doublon
    assert r2.status_code == 201 and not r2.json["created"] and not r2.json["fitment_added"]
    s = admin.get(f"/api/parts/search?vin={vin}").json
    hit = [x for x in s["results"] if x["id"] == r.json["id"]]
    assert hit and hit[0]["level"] == "exacte"
    assert any("partsouq.com/en/catalogs/vin/" + vin in x["url"] for x in s["external"])
    other = admin.get("/api/parts/search?vin=WDB9066331S000001").json   # même préfixe VIN → exacte aussi
    assert any(x["id"] == r.json["id"] and x["level"] == "exacte" for x in other["results"])


PNG_1PX = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                        "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


def test_part_photo_from_link_and_gallery(admin, monkeypatch):
    import io
    from server import api_tech

    class FakeOpener:
        def open(self, req, timeout=0):
            return io.BytesIO(PNG_1PX)
    monkeypatch.setattr(api_tech, "_public_host", lambda h: True)
    monkeypatch.setattr(api_tech.urllib.request, "build_opener", lambda *a: FakeOpener())
    vin = "JTMZD9EV80J004444"
    r = admin.post("/api/parts/quick", {"oem_ref": "PHOTO-TEST-1", "name": "Disque avant", "category": "Freinage", "scope": "vin",
                                        "brand": "Toyota", "model": "RAV4", "vin": vin, "photo_link": "https://exemple.com/disque.png"})
    assert r.status_code == 201, r.json
    s = admin.get(f"/api/parts/search?vin={vin}").json
    hit = [x for x in s["results"] if x["id"] == r.json["id"]][0]
    assert hit["photo_url"] and "/files/" in hit["photo_url"]
    assert admin.get(hit["photo_url"]).status_code == 200


def test_part_photo_link_refuses_internal_addresses(admin):
    pid = admin.post("/api/parts", {"oem_ref": "SSRF-1", "name": "Test"}).json["id"]
    for url in ("http://127.0.0.1/x.png", "http://169.254.169.254/latest", "file:///etc/passwd", "ftp://exemple.com/a.png"):
        r = admin.post(f"/api/parts/{pid}/photo-url", {"url": url})
        assert r.status_code == 422, url
