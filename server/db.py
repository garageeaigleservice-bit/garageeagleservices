"""Base de données relationnelle EAGLE SERVICES.

Moteur : SQLite (WAL, clés étrangères, triggers d'intégrité) pour une installation
autonome. Le schéma est volontairement relationnel et portable vers PostgreSQL
(voir docs/schema_postgresql.sql).
"""
import json
import sqlite3
import threading
from datetime import date

from flask import g, has_app_context

from .config import DATABASE_URL, DB_PATH

IS_PG = bool(DATABASE_URL)

# --------------------------------------------------------------------------- #
#  Permissions & rôles (RBAC)
# --------------------------------------------------------------------------- #
PERMISSIONS = [
    ("dashboard.view", "Voir le tableau de bord", "Général"),
    ("finance.view", "Voir les chiffres financiers (bénéfices, dépenses)", "Général"),
    ("clients.read", "Consulter les clients", "Clients"),
    ("clients.write", "Créer / modifier les clients", "Clients"),
    ("clients.delete", "Supprimer les clients", "Clients"),
    ("vehicles.read", "Consulter les véhicules", "Véhicules"),
    ("vehicles.write", "Créer / modifier les véhicules", "Véhicules"),
    ("vehicles.delete", "Supprimer les véhicules", "Véhicules"),
    ("workorders.read", "Voir tous les ordres de travail", "Interventions"),
    ("workorders.read_own", "Voir ses propres ordres de travail", "Interventions"),
    ("workorders.write", "Créer / modifier les ordres de travail", "Interventions"),
    ("workorders.progress", "Faire avancer ses interventions", "Interventions"),
    ("workorders.delete", "Supprimer les ordres de travail", "Interventions"),
    ("diagnostics.read", "Consulter les diagnostics et reçus", "Documents techniques"),
    ("diagnostics.write", "Créer / modifier les diagnostics", "Documents techniques"),
    ("causes.read", "Consulter les bons de cause", "Documents techniques"),
    ("causes.write", "Créer / modifier les bons de cause", "Documents techniques"),
    ("causes.validate", "Valider les bons de cause (chef mécanicien)", "Documents techniques"),
    ("maintenance.read", "Consulter les fiches d'entretien", "Documents techniques"),
    ("maintenance.write", "Créer / modifier les fiches d'entretien", "Documents techniques"),
    ("labels.read", "Consulter les étiquettes", "Documents techniques"),
    ("labels.write", "Créer / imprimer les étiquettes", "Documents techniques"),
    ("invoices.read", "Consulter les factures", "Facturation"),
    ("invoices.write", "Créer / modifier les factures", "Facturation"),
    ("invoices.cancel", "Annuler une facture", "Facturation"),
    ("invoices.credit", "Émettre un avoir", "Facturation"),
    ("invoices.delete", "Supprimer une facture (non payée)", "Facturation"),
    ("discounts.approve", "Autoriser les remises importantes", "Facturation"),
    ("proformas.read", "Consulter les pro forma", "Facturation"),
    ("proformas.write", "Créer / modifier les pro forma", "Facturation"),
    ("payments.read", "Consulter les paiements", "Finance"),
    ("payments.write", "Enregistrer des paiements", "Finance"),
    ("payments.void", "Annuler un paiement", "Finance"),
    ("expenses.read", "Consulter les dépenses", "Finance"),
    ("expenses.write", "Enregistrer des dépenses", "Finance"),
    ("expenses.void", "Annuler une dépense", "Finance"),
    ("cash.read", "Consulter la caisse", "Finance"),
    ("cash.close", "Clôturer la caisse journalière", "Finance"),
    ("cash.reopen", "Rouvrir une journée de caisse", "Finance"),
    ("reports.read", "Consulter les rapports", "Rapports"),
    ("reports.generate", "Générer les rapports garage", "Rapports"),
    ("stock.read", "Consulter le stock", "Stock & achats"),
    ("stock.write", "Gérer le stock", "Stock & achats"),
    ("purchases.read", "Consulter fournisseurs et achats", "Stock & achats"),
    ("purchases.write", "Gérer fournisseurs et achats", "Stock & achats"),
    ("trainees.read", "Consulter les stagiaires", "Stagiaires"),
    ("trainees.write", "Gérer les stagiaires", "Stagiaires"),
    ("evaluations.read", "Consulter les cotations", "Stagiaires"),
    ("evaluations.write", "Coter les stagiaires", "Stagiaires"),
    ("trainee.self", "Accéder à son propre dossier de stagiaire", "Stagiaires"),
    ("staff.read", "Consulter le personnel", "Personnel"),
    ("staff.write", "Gérer le personnel", "Personnel"),
    ("users.manage", "Gérer les comptes utilisateurs", "Sécurité"),
    ("roles.manage", "Modifier la matrice des permissions", "Sécurité"),
    ("audit.read", "Consulter le journal d'audit", "Sécurité"),
    ("backup.manage", "Gérer les sauvegardes", "Sécurité"),
    ("settings.manage", "Modifier les paramètres du garage", "Paramètres"),
    ("notifications.read", "Voir les notifications", "Général"),
    ("parts.read", "Rechercher des pièces (VIN) et consulter le catalogue", "Pièces & catalogue"),
    ("parts.write", "Gérer le catalogue de pièces et les modèles", "Pièces & catalogue"),
]
ALL = [p[0] for p in PERMISSIONS]

ROLES = {
    "super_admin": ("Super Administrateur", "Accès complet et configuration", ALL),
    "directeur": ("Directeur", "Gestion générale, rapports, validation",
                  [p for p in ALL if p not in ("users.manage", "roles.manage")]),
    "secretaire": ("Secrétaire", "Clients, véhicules, documents", [
        "dashboard.view", "clients.read", "clients.write", "vehicles.read", "vehicles.write",
        "workorders.read", "workorders.write", "diagnostics.read", "causes.read",
        "maintenance.read", "maintenance.write", "labels.read", "labels.write",
        "invoices.read", "invoices.write", "proformas.read", "proformas.write",
        "payments.read", "trainees.read", "staff.read", "notifications.read", "parts.read"]),
    "comptable": ("Comptable", "Factures, caisse, paiements, dépenses", [
        "dashboard.view", "finance.view", "clients.read", "vehicles.read", "workorders.read",
        "diagnostics.read", "invoices.read", "invoices.write", "invoices.cancel", "invoices.credit",
        "proformas.read", "payments.read", "payments.write", "payments.void", "expenses.read",
        "expenses.write", "expenses.void", "cash.read", "cash.close", "reports.read",
        "reports.generate", "stock.read", "purchases.read", "purchases.write", "notifications.read", "parts.read"]),
    "chef_mecanicien": ("Chef mécanicien", "Interventions, diagnostics, validation", [
        "dashboard.view", "clients.read", "vehicles.read", "vehicles.write", "workorders.read",
        "workorders.write", "workorders.progress", "diagnostics.read", "diagnostics.write",
        "causes.read", "causes.write", "causes.validate", "maintenance.read", "maintenance.write",
        "labels.read", "labels.write", "stock.read", "proformas.read", "trainees.read",
        "staff.read", "notifications.read", "parts.read", "parts.write"]),
    "mecanicien": ("Mécanicien", "Travaux et fiches techniques", [
        "workorders.read_own", "workorders.progress", "maintenance.read", "maintenance.write",
        "diagnostics.read", "diagnostics.write", "causes.read", "causes.write", "labels.read",
        "vehicles.read", "notifications.read", "parts.read"]),
    "encadreur": ("Encadreur", "Suivi et cotation des stagiaires", [
        "trainees.read", "evaluations.read", "evaluations.write", "notifications.read"]),
    "stagiaire": ("Stagiaire", "Accès limité à ses informations", ["trainee.self"]),
}

DEFAULT_SETTINGS = {
    "garage_name": "EAGLE SERVICES",
    "garage_tagline": "Garage Auto & Électro",
    "address": "Av. de la Brigade N°13, C/Diulu",
    "city": "MBUJI-MAYI, KASAI ORIENTAL",
    "phones": "+243815075849 / +243994248885",
    "email": "",
    "legal_line": "CD/KNG/RCCM/26-A-0482. N°ID 01-G4701-N00001Y. IMPOT : C2257311X",
    "whatsapp": "+243815075849",
    "currency": "USD",
    "currency_symbol": "$",
    "tva_rate": "16",
    "payment_terms": "Paiement à la livraison du véhicule. Toute pièce commandée est non remboursable.",
    "invoice_footer": "Merci de votre confiance — EAGLE SERVICES, votre garage auto & électro.",
    "discount_threshold": "10",
    "proforma_validity_days": "15",
    "responsible_name": "Le Directeur",
    "responsible_title": "Direction EAGLE SERVICES",
    "public_url": "",
    "bank_info": "",
    "maintenance_rules": json.dumps({
        "Vidange": {"months": 6, "km": 5000},
        "Révision générale": {"months": 12, "km": 10000},
        "Freinage": {"months": 12, "km": 20000},
        "Pneumatiques": {"months": 12, "km": 30000},
        "Climatisation": {"months": 12, "km": 15000},
        "Électricité / Électronique": {"months": 12, "km": 15000},
        "Distribution": {"months": 36, "km": 60000},
        "Autre": {"months": 6, "km": 5000},
    }, ensure_ascii=False),
    "label_sizes": json.dumps([
        {"name": "80 × 50 mm", "w": 80, "h": 50},
        {"name": "90 × 60 mm", "w": 90, "h": 60},
        {"name": "100 × 70 mm", "w": 100, "h": 70},
    ]),
    "logo": "", "stamp": "", "signature": "",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS roles(
  id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, name TEXT NOT NULL, description TEXT);
CREATE TABLE IF NOT EXISTS permissions(
  id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, label TEXT NOT NULL, module TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS role_permissions(
  role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
  permission_id INTEGER NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
  PRIMARY KEY(role_id, permission_id));

CREATE TABLE IF NOT EXISTS employees(
  id INTEGER PRIMARY KEY, matricule TEXT, full_name TEXT NOT NULL, phone TEXT, email TEXT,
  position TEXT, kind TEXT NOT NULL DEFAULT 'mecanicien', specialty TEXT, hire_date TEXT,
  salary REAL DEFAULT 0, status TEXT NOT NULL DEFAULT 'actif', photo TEXT, notes TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS trainees(
  id INTEGER PRIMARY KEY, matricule TEXT, full_name TEXT NOT NULL, phone TEXT, email TEXT,
  school TEXT, field TEXT, start_date TEXT, end_date TEXT,
  supervisor_id INTEGER REFERENCES employees(id), photo TEXT, status TEXT NOT NULL DEFAULT 'actif',
  notes TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, email TEXT UNIQUE, full_name TEXT NOT NULL,
  password_hash TEXT NOT NULL, role_id INTEGER NOT NULL REFERENCES roles(id),
  employee_id INTEGER REFERENCES employees(id), trainee_id INTEGER REFERENCES trainees(id),
  is_active INTEGER NOT NULL DEFAULT 1, must_change_password INTEGER NOT NULL DEFAULT 0,
  totp_secret TEXT, totp_enabled INTEGER NOT NULL DEFAULT 0,
  failed_attempts INTEGER NOT NULL DEFAULT 0, locked_until TEXT, last_login TEXT,
  password_changed_at TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS sessions(
  id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  refresh_hash TEXT NOT NULL, user_agent TEXT, ip TEXT,
  created_at TEXT NOT NULL, last_used TEXT NOT NULL, expires_at TEXT NOT NULL, revoked_at TEXT);
CREATE TABLE IF NOT EXISTS login_history(
  id INTEGER PRIMARY KEY, user_id INTEGER, identifier TEXT, success INTEGER NOT NULL,
  reason TEXT, ip TEXT, user_agent TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS password_resets(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash TEXT NOT NULL, expires_at TEXT NOT NULL, used_at TEXT, created_by INTEGER,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS clients(
  id INTEGER PRIMARY KEY, code TEXT, kind TEXT NOT NULL DEFAULT 'particulier', name TEXT NOT NULL,
  phone TEXT, whatsapp TEXT, email TEXT, address TEXT, id_number TEXT, notes TEXT,
  created_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP, deleted_at TEXT);

CREATE TABLE IF NOT EXISTS vehicles(
  id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL REFERENCES clients(id),
  brand TEXT NOT NULL, model TEXT, plate TEXT NOT NULL, vin TEXT, vtype TEXT, year INTEGER,
  mileage INTEGER DEFAULT 0, fuel TEXT, color TEXT, photo TEXT, model_code TEXT, engine_code TEXT,
  last_service_km INTEGER, last_service_date TEXT, next_service_km INTEGER, next_service_date TEXT,
  notes TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, deleted_at TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS ux_vehicle_plate ON vehicles(plate) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS vehicle_photos(
  id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
  file TEXT NOT NULL, caption TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS vehicle_visits(
  id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
  visit_date TEXT NOT NULL, mileage INTEGER, reason TEXT, notes TEXT, work_order_id INTEGER,
  created_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS work_orders(
  id INTEGER PRIMARY KEY, number TEXT UNIQUE NOT NULL,
  client_id INTEGER NOT NULL REFERENCES clients(id), vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  mechanic_id INTEGER REFERENCES employees(id), status TEXT NOT NULL DEFAULT 'receptionne',
  priority TEXT NOT NULL DEFAULT 'normale', reported_problem TEXT, planned_work TEXT,
  labor_cost REAL NOT NULL DEFAULT 0, due_date TEXT, received_at TEXT, mileage_in INTEGER,
  finished_at TEXT, delivered_at TEXT, notes TEXT, created_by INTEGER,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP, deleted_at TEXT);
CREATE TABLE IF NOT EXISTS work_order_parts(
  id INTEGER PRIMARY KEY, work_order_id INTEGER NOT NULL REFERENCES work_orders(id) ON DELETE CASCADE,
  stock_item_id INTEGER REFERENCES stock_items(id), description TEXT NOT NULL,
  qty REAL NOT NULL DEFAULT 1, unit_price REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS work_order_photos(
  id INTEGER PRIMARY KEY, work_order_id INTEGER NOT NULL REFERENCES work_orders(id) ON DELETE CASCADE,
  kind TEXT NOT NULL DEFAULT 'avant', file TEXT NOT NULL, caption TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS interventions(
  id INTEGER PRIMARY KEY, work_order_id INTEGER NOT NULL REFERENCES work_orders(id) ON DELETE CASCADE,
  entry_date TEXT DEFAULT CURRENT_TIMESTAMP, status TEXT, description TEXT NOT NULL, user_id INTEGER);

CREATE TABLE IF NOT EXISTS diagnostics(
  id INTEGER PRIMARY KEY, number TEXT UNIQUE NOT NULL, client_id INTEGER NOT NULL REFERENCES clients(id),
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id), work_order_id INTEGER REFERENCES work_orders(id),
  diag_date TEXT NOT NULL, mileage INTEGER, reported_problems TEXT, anomalies TEXT, obd_results TEXT,
  recommended_solutions TEXT, fee REAL NOT NULL DEFAULT 0, technician_id INTEGER REFERENCES employees(id),
  advanced TEXT, health_score INTEGER, urgency TEXT, created_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP, deleted_at TEXT);
CREATE TABLE IF NOT EXISTS diagnostic_codes(
  id INTEGER PRIMARY KEY, diagnostic_id INTEGER NOT NULL REFERENCES diagnostics(id) ON DELETE CASCADE,
  code TEXT NOT NULL, description TEXT, severity TEXT DEFAULT 'moyenne');
CREATE TABLE IF NOT EXISTS receipts(
  id INTEGER PRIMARY KEY, number TEXT UNIQUE NOT NULL,
  diagnostic_id INTEGER UNIQUE NOT NULL REFERENCES diagnostics(id), issue_date TEXT NOT NULL,
  fee REAL NOT NULL DEFAULT 0, payment_method TEXT DEFAULT 'Espèces', paid INTEGER NOT NULL DEFAULT 0,
  invoice_id INTEGER, created_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS repair_causes(
  id INTEGER PRIMARY KEY, number TEXT UNIQUE NOT NULL, vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  work_order_id INTEGER REFERENCES work_orders(id), diagnostic_id INTEGER REFERENCES diagnostics(id),
  failure_description TEXT NOT NULL, probable_cause TEXT, confirmed_cause TEXT, technical_diagnosis TEXT,
  corrective_work TEXT, parts_needed TEXT, mechanic_id INTEGER REFERENCES employees(id),
  opened_at TEXT, closed_at TEXT, status TEXT NOT NULL DEFAULT 'ouvert',
  validated_by INTEGER, validated_at TEXT, created_by INTEGER,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP, deleted_at TEXT);

CREATE TABLE IF NOT EXISTS maintenance_records(
  id INTEGER PRIMARY KEY, number TEXT UNIQUE NOT NULL, client_id INTEGER NOT NULL REFERENCES clients(id),
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id), work_order_id INTEGER REFERENCES work_orders(id),
  service_date TEXT NOT NULL, mileage INTEGER, service_type TEXT NOT NULL, work_done TEXT,
  parts_replaced TEXT, oil_used TEXT, oil_quantity REAL, observations TEXT,
  next_service_date TEXT, next_service_km INTEGER, mechanic_id INTEGER REFERENCES employees(id),
  created_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP, deleted_at TEXT);
CREATE TABLE IF NOT EXISTS maintenance_reminders(
  id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
  record_id INTEGER REFERENCES maintenance_records(id) ON DELETE CASCADE, due_date TEXT, due_km INTEGER,
  status TEXT NOT NULL DEFAULT 'en_attente', sent_at TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS maintenance_labels(
  id INTEGER PRIMARY KEY, number TEXT UNIQUE NOT NULL, vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  record_id INTEGER REFERENCES maintenance_records(id), width_mm REAL NOT NULL DEFAULT 80,
  height_mm REAL NOT NULL DEFAULT 50, last_service_date TEXT, mileage INTEGER, oil_type TEXT,
  next_service_date TEXT, next_service_km INTEGER, printed_count INTEGER NOT NULL DEFAULT 0,
  created_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP, deleted_at TEXT);

CREATE TABLE IF NOT EXISTS proformas(
  id INTEGER PRIMARY KEY, number TEXT UNIQUE NOT NULL, client_id INTEGER NOT NULL REFERENCES clients(id),
  vehicle_id INTEGER REFERENCES vehicles(id), work_order_id INTEGER REFERENCES work_orders(id),
  diagnostic_id INTEGER REFERENCES diagnostics(id), issue_date TEXT NOT NULL, valid_until TEXT,
  subtotal REAL NOT NULL DEFAULT 0, discount_type TEXT DEFAULT 'percent', discount_value REAL DEFAULT 0,
  discount_amount REAL NOT NULL DEFAULT 0, tva_rate REAL NOT NULL DEFAULT 0, tva_amount REAL NOT NULL DEFAULT 0,
  total REAL NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'brouillon', payment_terms TEXT, notes TEXT,
  invoice_id INTEGER, created_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT DEFAULT CURRENT_TIMESTAMP, deleted_at TEXT);
CREATE TABLE IF NOT EXISTS proforma_items(
  id INTEGER PRIMARY KEY, proforma_id INTEGER NOT NULL REFERENCES proformas(id) ON DELETE CASCADE,
  position INTEGER NOT NULL DEFAULT 0, kind TEXT NOT NULL DEFAULT 'service', description TEXT NOT NULL,
  stock_item_id INTEGER REFERENCES stock_items(id), qty REAL NOT NULL DEFAULT 1,
  unit_price REAL NOT NULL DEFAULT 0, total REAL NOT NULL DEFAULT 0);

CREATE TABLE IF NOT EXISTS invoices(
  id INTEGER PRIMARY KEY, number TEXT UNIQUE NOT NULL, kind TEXT NOT NULL DEFAULT 'facture',
  client_id INTEGER NOT NULL REFERENCES clients(id), vehicle_id INTEGER REFERENCES vehicles(id),
  work_order_id INTEGER REFERENCES work_orders(id), proforma_id INTEGER REFERENCES proformas(id),
  origin_invoice_id INTEGER REFERENCES invoices(id), issue_date TEXT NOT NULL, due_date TEXT,
  subtotal REAL NOT NULL DEFAULT 0, discount_type TEXT DEFAULT 'percent', discount_value REAL DEFAULT 0,
  discount_amount REAL NOT NULL DEFAULT 0, discount_status TEXT NOT NULL DEFAULT 'none',
  discount_approved_by INTEGER, tva_rate REAL NOT NULL DEFAULT 0, tva_amount REAL NOT NULL DEFAULT 0,
  total REAL NOT NULL DEFAULT 0, paid_amount REAL NOT NULL DEFAULT 0, balance REAL NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'emise', payment_terms TEXT, notes TEXT,
  cancel_reason TEXT, cancelled_by INTEGER, cancelled_at TEXT,
  deleted_at TEXT, deleted_reason TEXT, deleted_by INTEGER,
  created_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS invoice_items(
  id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
  position INTEGER NOT NULL DEFAULT 0, kind TEXT NOT NULL DEFAULT 'service', description TEXT NOT NULL,
  stock_item_id INTEGER REFERENCES stock_items(id), qty REAL NOT NULL DEFAULT 1,
  unit_price REAL NOT NULL DEFAULT 0, total REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS payments(
  id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL REFERENCES invoices(id),
  amount REAL NOT NULL, method TEXT NOT NULL DEFAULT 'Espèces', reference TEXT, paid_at TEXT NOT NULL,
  received_by INTEGER, proof_file TEXT, voided_at TEXT, void_reason TEXT, voided_by INTEGER,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS expenses(
  id INTEGER PRIMARY KEY, category TEXT NOT NULL, description TEXT NOT NULL, amount REAL NOT NULL,
  method TEXT NOT NULL DEFAULT 'Espèces', expense_date TEXT NOT NULL, supplier_id INTEGER,
  reference TEXT, proof_file TEXT, created_by INTEGER, validated_by INTEGER,
  voided_at TEXT, void_reason TEXT, voided_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS cash_registers(
  id INTEGER PRIMARY KEY, reg_date TEXT UNIQUE NOT NULL, opening_balance REAL NOT NULL DEFAULT 0,
  cash_in REAL NOT NULL DEFAULT 0, cash_out REAL NOT NULL DEFAULT 0, expected_balance REAL NOT NULL DEFAULT 0,
  counted_balance REAL, difference REAL, status TEXT NOT NULL DEFAULT 'cloturee',
  closed_by INTEGER, closed_at TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS garage_reports(
  id INTEGER PRIMARY KEY, number TEXT UNIQUE NOT NULL, period_type TEXT NOT NULL, date_from TEXT NOT NULL,
  date_to TEXT NOT NULL, title TEXT, data_json TEXT, generated_by INTEGER,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS trainee_evaluations(
  id INTEGER PRIMARY KEY, number TEXT UNIQUE NOT NULL, trainee_id INTEGER NOT NULL REFERENCES trainees(id),
  evaluator_id INTEGER, eval_date TEXT NOT NULL, period_label TEXT,
  theory REAL NOT NULL DEFAULT 0, practical REAL NOT NULL DEFAULT 0, discipline REAL NOT NULL DEFAULT 0,
  punctuality REAL NOT NULL DEFAULT 0, safety REAL NOT NULL DEFAULT 0, teamwork REAL NOT NULL DEFAULT 0,
  tools_mastery TEXT, total REAL NOT NULL DEFAULT 0, note20 REAL NOT NULL DEFAULT 0,
  appreciation TEXT, comments TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, deleted_at TEXT);

CREATE TABLE IF NOT EXISTS suppliers(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, contact TEXT, phone TEXT, email TEXT, address TEXT, notes TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP, deleted_at TEXT);
CREATE TABLE IF NOT EXISTS stock_items(
  id INTEGER PRIMARY KEY, sku TEXT, name TEXT NOT NULL, category TEXT, unit TEXT DEFAULT 'pièce',
  qty REAL NOT NULL DEFAULT 0, min_qty REAL NOT NULL DEFAULT 0, cost_price REAL NOT NULL DEFAULT 0,
  sale_price REAL NOT NULL DEFAULT 0, supplier_id INTEGER REFERENCES suppliers(id), location TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP, deleted_at TEXT);
CREATE TABLE IF NOT EXISTS stock_movements(
  id INTEGER PRIMARY KEY, stock_item_id INTEGER NOT NULL REFERENCES stock_items(id),
  kind TEXT NOT NULL, qty REAL NOT NULL, unit_cost REAL, reason TEXT, ref_type TEXT, ref_id INTEGER,
  user_id INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS purchases(
  id INTEGER PRIMARY KEY, number TEXT UNIQUE NOT NULL, supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
  order_date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'commande', total REAL NOT NULL DEFAULT 0, notes TEXT,
  received_at TEXT, created_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS purchase_items(
  id INTEGER PRIMARY KEY, purchase_id INTEGER NOT NULL REFERENCES purchases(id) ON DELETE CASCADE,
  stock_item_id INTEGER REFERENCES stock_items(id), description TEXT NOT NULL,
  qty REAL NOT NULL DEFAULT 1, unit_cost REAL NOT NULL DEFAULT 0);

CREATE TABLE IF NOT EXISTS signatures(
  id INTEGER PRIMARY KEY, doc_type TEXT NOT NULL, doc_id INTEGER NOT NULL, role TEXT NOT NULL,
  file TEXT NOT NULL, signer_name TEXT, created_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS notifications(
  id INTEGER PRIMARY KEY, key TEXT UNIQUE, kind TEXT NOT NULL, level TEXT NOT NULL DEFAULT 'info',
  title TEXT NOT NULL, body TEXT, link TEXT, perm TEXT, active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS notification_reads(
  notification_id INTEGER NOT NULL REFERENCES notifications(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL, PRIMARY KEY(notification_id, user_id));
CREATE TABLE IF NOT EXISTS audit_logs(
  id INTEGER PRIMARY KEY, user_id INTEGER, username TEXT, action TEXT NOT NULL, entity TEXT, entity_id TEXT,
  details TEXT, ip TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS document_sequences(
  doc_type TEXT NOT NULL, year INTEGER NOT NULL, last_number INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(doc_type, year));
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);

-- Pièces : catalogue, équivalences, compatibilités (modèle, moteur, années, préfixe VIN)
CREATE TABLE IF NOT EXISTS vehicle_models(
  id INTEGER PRIMARY KEY, code_prefix TEXT, vin_prefix TEXT, brand TEXT NOT NULL, model TEXT NOT NULL, generation TEXT,
  year_from INTEGER, year_to INTEGER, engine_code TEXT, fuel TEXT, notes TEXT, source TEXT NOT NULL DEFAULT 'atelier',
  created_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP, deleted_at TEXT);
CREATE INDEX IF NOT EXISTS ix_vm_code ON vehicle_models(code_prefix);
CREATE INDEX IF NOT EXISTS ix_vm_vin ON vehicle_models(vin_prefix);
CREATE TABLE IF NOT EXISTS parts(
  id INTEGER PRIMARY KEY, oem_ref TEXT NOT NULL, name TEXT NOT NULL, category TEXT, part_brand TEXT,
  stock_item_id INTEGER REFERENCES stock_items(id), notes TEXT, photo TEXT, created_by INTEGER,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP, deleted_at TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS ux_parts_ref ON parts(oem_ref) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS part_crossrefs(
  id INTEGER PRIMARY KEY, part_id INTEGER NOT NULL REFERENCES parts(id) ON DELETE CASCADE,
  maker TEXT NOT NULL, ref TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_xref_ref ON part_crossrefs(ref);
CREATE TABLE IF NOT EXISTS part_fitments(
  id INTEGER PRIMARY KEY, part_id INTEGER NOT NULL REFERENCES parts(id) ON DELETE CASCADE,
  brand TEXT, model TEXT, model_code TEXT, engine_code TEXT, year_from INTEGER, year_to INTEGER, vin_prefix TEXT,
  position TEXT, qty REAL, notes TEXT, source TEXT NOT NULL DEFAULT 'catalogue', confirmed_count INTEGER NOT NULL DEFAULT 0,
  last_vehicle_id INTEGER REFERENCES vehicles(id), created_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS ix_fit_part ON part_fitments(part_id);
CREATE INDEX IF NOT EXISTS ix_fit_code ON part_fitments(model_code);
CREATE TABLE IF NOT EXISTS vin_cache(vin TEXT PRIMARY KEY, data TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);

CREATE INDEX IF NOT EXISTS ix_vehicles_client ON vehicles(client_id);
CREATE INDEX IF NOT EXISTS ix_wo_status ON work_orders(status);
CREATE INDEX IF NOT EXISTS ix_wo_vehicle ON work_orders(vehicle_id);
CREATE INDEX IF NOT EXISTS ix_inv_client ON invoices(client_id);
CREATE INDEX IF NOT EXISTS ix_inv_date ON invoices(issue_date);
CREATE INDEX IF NOT EXISTS ix_pay_invoice ON payments(invoice_id);
CREATE INDEX IF NOT EXISTS ix_pay_date ON payments(paid_at);
CREATE INDEX IF NOT EXISTS ix_exp_date ON expenses(expense_date);
CREATE INDEX IF NOT EXISTS ix_audit_date ON audit_logs(created_at);
CREATE INDEX IF NOT EXISTS ix_maint_vehicle ON maintenance_records(vehicle_id);

-- Intégrité : pas de suppression physique des documents financiers ni du journal d'audit.
CREATE TRIGGER IF NOT EXISTS trg_no_del_invoices BEFORE DELETE ON invoices
  BEGIN SELECT RAISE(ABORT, 'Suppression physique des factures interdite'); END;
CREATE TRIGGER IF NOT EXISTS trg_no_del_payments BEFORE DELETE ON payments
  BEGIN SELECT RAISE(ABORT, 'Suppression physique des paiements interdite'); END;
CREATE TRIGGER IF NOT EXISTS trg_no_del_audit BEFORE DELETE ON audit_logs
  BEGIN SELECT RAISE(ABORT, 'Le journal d''audit est immuable'); END;
CREATE TRIGGER IF NOT EXISTS trg_no_upd_audit BEFORE UPDATE ON audit_logs
  BEGIN SELECT RAISE(ABORT, 'Le journal d''audit est immuable'); END;
CREATE TRIGGER IF NOT EXISTS trg_pay_amount_immutable BEFORE UPDATE OF amount, invoice_id ON payments
  BEGIN SELECT RAISE(ABORT, 'Un paiement ne se modifie pas : annulez-le puis ressaisissez-le'); END;
CREATE TRIGGER IF NOT EXISTS trg_paid_invoice_frozen BEFORE UPDATE OF total, subtotal, client_id, tva_rate ON invoices
  WHEN OLD.paid_amount > 0 AND OLD.status != 'annulee' AND (NEW.total != OLD.total OR NEW.client_id != OLD.client_id)
  BEGIN SELECT RAISE(ABORT, 'Facture payée : émettez un avoir pour la corriger'); END;
"""

# --------------------------------------------------------------------------- #
#  Accès base de données
# --------------------------------------------------------------------------- #
_local = threading.local()

MIGRATIONS = [("vehicles", "model_code", "TEXT"), ("vehicles", "engine_code", "TEXT"),
              ("diagnostics", "advanced", "TEXT"), ("diagnostics", "health_score", "INTEGER"), ("diagnostics", "urgency", "TEXT"),
              ("parts", "photo", "TEXT")]


def connect():
    if IS_PG:
        from . import pgcompat
        if not pgcompat.ID_TABLES:
            pgcompat.pg_schema(SCHEMA)
        return pgcompat.connect(DATABASE_URL)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def db():
    if has_app_context():
        if "db" not in g:
            g.db = connect()
        return g.db
    if not getattr(_local, "conn", None):
        _local.conn = connect()
    return _local.conn


def close_db(exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        try:
            if exc is None:
                conn.commit()
            else:
                conn.rollback()
        finally:
            conn.close()


def q(sql, args=()):
    return [dict(r) for r in db().execute(sql, args).fetchall()]


def one(sql, args=()):
    r = db().execute(sql, args).fetchone()
    return dict(r) if r else None


def val(sql, args=(), default=None):
    r = db().execute(sql, args).fetchone()
    return r[0] if r and r[0] is not None else default


def ex(sql, args=()):
    return db().execute(sql, args).lastrowid


def commit():
    db().commit()


def next_number(prefix, year=None, width=4):
    """Numérotation transactionnelle sans doublon : FAC-2026-0001."""
    year = date.today().year if year is None else year   # year=0 → code sans année (CLI-0001)
    c = db()
    c.execute("INSERT OR IGNORE INTO document_sequences(doc_type, year, last_number) VALUES(?,?,0)", (prefix, year))
    c.execute("UPDATE document_sequences SET last_number = last_number + 1 WHERE doc_type=? AND year=?", (prefix, year))
    n = c.execute("SELECT last_number FROM document_sequences WHERE doc_type=? AND year=?", (prefix, year)).fetchone()[0]
    return f"{prefix}-{n:0{width}d}" if year == 0 else f"{prefix}-{year}-{n:0{width}d}"


def setting(key, default=""):
    r = one("SELECT value FROM settings WHERE key=?", (key,))
    return r["value"] if r and r["value"] is not None else default


def all_settings():
    s = dict(DEFAULT_SETTINGS)
    for r in q("SELECT key,value FROM settings"):
        s[r["key"]] = r["value"]
    return s


def set_setting(key, value):
    ex("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
       (key, value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)))


def _pg_prepare(conn):
    from . import pgcompat
    conn.execute("SELECT pg_advisory_xact_lock(4242)")   # un seul démarrage à froid migre à la fois
    for table, col, decl in MIGRATIONS:
        decl = {"INTEGER": "BIGINT", "REAL": "DOUBLE PRECISION"}.get(decl, decl)
        if conn.execute("SELECT to_regclass(?)", (table,)).fetchone()[0]:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {decl}")
    conn.executescript(pgcompat.pg_schema(SCHEMA))


def init_db():
    conn = connect()
    if IS_PG:
        _pg_prepare(conn)
    else:
        # colonnes ajoutées après la première version (bases existantes)
        for table, col, decl in MIGRATIONS:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
                if col not in cols:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        conn.executescript(SCHEMA)
    had_perms = conn.execute("SELECT count(*) FROM permissions").fetchone()[0] > 0
    known = {r[0] for r in conn.execute("SELECT code FROM permissions")}
    for code, label, module in PERMISSIONS:
        conn.execute("INSERT OR IGNORE INTO permissions(code,label,module) VALUES(?,?,?)", (code, label, module))
    if had_perms:   # nouvelles permissions : accordées aux rôles qui les ont par défaut
        for code in [p[0] for p in PERMISSIONS if p[0] not in known]:
            for rc, (_, _, perms) in ROLES.items():
                if code in perms:
                    conn.execute("""INSERT OR IGNORE INTO role_permissions SELECT r.id, p.id FROM roles r, permissions p
                                    WHERE r.code=? AND p.code=?""", (rc, code))
    for code, (name, desc, perms) in ROLES.items():
        cur = conn.execute("SELECT id FROM roles WHERE code=?", (code,)).fetchone()
        if cur is None:
            rid = conn.execute("INSERT INTO roles(code,name,description) VALUES(?,?,?)", (code, name, desc)).lastrowid
            for p in perms:
                conn.execute("INSERT OR IGNORE INTO role_permissions SELECT ?, id FROM permissions WHERE code=?", (rid, p))
    for k, v in DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
    # nouvelles permissions ajoutées après coup : à donner au super administrateur
    conn.execute("""INSERT OR IGNORE INTO role_permissions
                    SELECT r.id, p.id FROM roles r, permissions p WHERE r.code='super_admin'""")
    if conn.execute("SELECT count(*) FROM vehicle_models WHERE source='base'").fetchone()[0] == 0:
        from .techdata import MODEL_CODES
        conn.executemany("""INSERT INTO vehicle_models(code_prefix,brand,model,generation,year_from,year_to,engine_code,fuel,source)
                            VALUES(?,?,?,?,?,?,?,?,'base')""", MODEL_CODES)
    conn.commit()
    conn.close()
