# EAGLE SERVICES — Plateforme de gestion de garage automobile

Application web complète (Flask + SQLite, interface SPA sans dépendance externe) : tableau de bord, clients, véhicules, ordres de réparation (Kanban), 8 documents imprimables (facture, pro forma, rapport garage, fiche d'entretien, cotation stagiaire, reçu de diagnostic, bon de cause, étiquette d'entretien), stock, achats, caisse avec clôture, dépenses, personnel, stagiaires, notifications, archives, paramètres, PWA hors-ligne.

## Démarrage rapide
```bash
./run.sh --demo        # crée l'environnement, installe, charge des données de démonstration, lance sur http://127.0.0.1:5000
./run.sh               # sans démo : au 1er lancement, le mot de passe admin est affiché dans la console
```
**Comptes de démo** (mot de passe `Demo@Eagle2026`, *démo uniquement — ne jamais utiliser en production*) : `admin`, `directeur`, `secretaire`, `comptable`, `chef`, `mecanicien`, `encadreur`, `stagiaire`.

## Atelier technique (diagnostic avancé, pièces par VIN)
- **Diagnostic avancé** (*Atelier technique → Diagnostic avancé*) : assistant en 6 étapes (véhicule, symptômes, codes défaut OBD, mesures, points de contrôle, finalisation). L'analyse croise toutes les données en direct : causes probables classées avec un taux de confiance et les éléments concordants, santé par système, niveau d'urgence (jusqu'à « immobiliser »), codes récurrents par rapport aux diagnostics précédents, contrôles conseillés et pièces compatibles du catalogue. L'enregistrement crée le reçu de diagnostic habituel, un **rapport PDF complet** vérifiable par QR, et les pièces retenues passent dans le pro forma.
- **Codes défaut OBD** : bibliothèque embarquée (hors ligne) de 128 codes génériques SAE en français avec causes et contrôles ; tout autre code (P1xxx constructeur, B/C/U) est interprété selon la structure de la norme.
- **Pièces & VIN** : décodage des VIN 17 caractères (constructeur, pays, année, chiffre de contrôle) et des numéros de châssis japonais (ex. `KUN25-0123456` → Toyota Hilux, moteur 2KD-FTV). La recherche classe les pièces du catalogue en **Exacte** (préfixe VIN ou code modèle + moteur), **Compatible**, **Probable** ou **Universelle**, en excluant les mauvais moteurs et les années hors plage, avec stock et prix, et liste les pièces déjà montées sur des véhicules identiques (factures et interventions).
- **Le système apprend** : un véhicule enregistré avec VIN + code modèle + code moteur enseigne son préfixe VIN au décodeur ; le bouton « Montée sur … » confirme une compatibilité réelle.
- **Catalogue** : saisie manuelle ou **import CSV** (modèle téléchargeable dans l'écran d'import). Les références `DEMO-…` des données de démonstration sont fictives : remplacez-les par vos références fournisseurs. Les codes modèle « base » sont des repères usuels à confirmer sur la plaque constructeur.
- Droits : `parts.read` (recherche) pour secrétaire, comptable, mécaniciens ; `parts.write` (catalogue) pour chef mécanicien, direction, administrateur. Les bases existantes sont migrées automatiquement au démarrage (nouvelles colonnes, tables et droits).

## Configuration (variables d'environnement)
`EAGLE_HOST`, `EAGLE_PORT`, `EAGLE_DATA` (dossier des données), `EAGLE_SECRET` (clé de signature JWT ; générée dans `data/secret.key` sinon), `EAGLE_ADMIN_PASSWORD`, `EAGLE_HTTPS=1` (cookies Secure, obligatoire en production), `EAGLE_TRUST_PROXY=1` (derrière Nginx), `EAGLE_NO_WORKER`, `EAGLE_ACCESS_TTL`, `EAGLE_REFRESH_TTL`, `EAGLE_BACKUP_KEEP`, `EAGLE_SMTP_HOST/PORT/USER/PASS/FROM` (envoi d'e-mails et réinitialisation de mot de passe).

## Mise en production
- Servir derrière **HTTPS** (Nginx/Caddy) avec `EAGLE_HTTPS=1 EAGLE_TRUST_PROXY=1`.
- Renseigner l'**URL publique** dans *Paramètres* : elle sert aux liens de partage WhatsApp/e-mail et aux QR codes de vérification.
- Avec gunicorn : **un seul worker** (`-w 1 --threads 8`), car SQLite et la tâche de fond (alertes, sauvegardes) sont par processus.
- Changer tous les mots de passe de démo ; activer la 2FA pour les comptes sensibles.

## Sauvegardes
`python -m server.backup create|list|verify <fichier>|restore <fichier>` — archives chiffrées AES-256-GCM, rotation automatique. Également pilotable depuis *Administration → Sauvegardes*.

## Sécurité (résumé)
Argon2id ; JWT d'accès 15 min lié à une session en base ; refresh token opaque rotatif en cookie HttpOnly/SameSite=Strict + en-tête anti-CSRF ; verrouillage après 5 échecs ; 2FA TOTP ; RBAC à 8 rôles vérifié côté serveur (avec périmètres : un mécanicien ne voit que ses ordres, un encadreur ses stagiaires) ; requêtes SQL paramétrées ; échappement systématique côté interface + CSP stricte ; téléversements contrôlés ; journal d'audit immuable ; triggers de base interdisant la suppression des factures/paiements/audits et le gel des factures payées ; avoirs, remises soumises à autorisation, clôture de caisse.

## Base de données
SQLite (WAL, clés étrangères) pour un déploiement simple d'un garage, ou PostgreSQL dès que `DATABASE_URL` est défini (déploiement Vercel + Neon : voir `docs/DEPLOIEMENT_VERCEL.md`). Les 28 tests passent sur les deux moteurs.

## Tests
`python3 -m pytest tests` (28 tests) — décodage VIN, analyse de diagnostic, recherche de pièces, import CSV, authentification (verrouillage, refresh/CSRF), RBAC, règles financières (paiement, suppression interdite, triggers, remise, avoir, clôture de caisse), XSS/SQLi, en-têtes de sécurité.

## Notes
- Le nom de l'entreprise (« AIGLE SERVICES » sur le logo / « EAGLE SERVICES » dans le cahier des charges) est modifiable dans *Paramètres → Entreprise*, ainsi que logo, cachet et signature.
- Aucune ressource externe (CDN) : l’interface fonctionne sans Internet.
