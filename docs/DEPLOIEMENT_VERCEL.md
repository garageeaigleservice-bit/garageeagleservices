# Déploiement sur Vercel (PostgreSQL / Neon)

Le même code fonctionne en local (SQLite) et sur Vercel (PostgreSQL) :

* `DATABASE_URL` défini → PostgreSQL (`server/pgcompat.py` traduit le SQL SQLite à la volée).
* Sur Vercel, les fichiers téléversés (logo, cachet, signatures, photos) sont stockés dans la table
  `stored_files` et les sauvegardes chiffrées dans `stored_backups` (le disque de Vercel est éphémère).
* Au démarrage, la base est migrée automatiquement (nouvelles tables, colonnes et droits), sans perte.

## Variables d'environnement (Production)

| Variable | Rôle |
|---|---|
| `DATABASE_URL` | Chaîne de connexion PostgreSQL (Neon) |
| `EAGLE_SECRET` | Clé secrète (jetons, signatures de liens, chiffrement des sauvegardes) — ne jamais la changer |
| `EAGLE_ADMIN_PASSWORD` | Mot de passe du compte `admin` créé au tout premier démarrage |
| `CRON_SECRET` | Protège `/api/cron/daily` (alertes + sauvegarde quotidienne à 5 h UTC) |
| `EAGLE_HTTPS=1`, `EAGLE_TRUST_PROXY=1` | Cookies sécurisés et en-têtes du proxy Vercel |

## Mise à jour

Chaque `git push` sur la branche `main` du dépôt GitHub relié redéploie automatiquement la production.
