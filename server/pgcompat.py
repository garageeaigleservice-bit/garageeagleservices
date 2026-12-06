"""Couche de compatibilité PostgreSQL (Neon / Vercel).

L'application est écrite pour SQLite (paramètres « ? », INSERT OR IGNORE,
strftime, LIKE insensible à la casse…). Ce module fournit une connexion qui se
comporte comme sqlite3 : execute() / fetchone() / fetchall() / lastrowid,
lignes accessibles par index ou par nom, et traduit le SQL à la volée.
Les erreurs PostgreSQL sont converties en sqlite3.IntegrityError / DatabaseError
pour que les gestionnaires d'erreurs existants s'appliquent tels quels.
"""
import re
import sqlite3
from decimal import Decimal
from functools import lru_cache

import psycopg
from psycopg import ClientCursor

# tables dont la clé primaire est un entier « id » (pour lastrowid → RETURNING id)
ID_TABLES = set()

NOW_TXT = "to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')"


class Row:
    __slots__ = ("_k", "_v")

    def __init__(self, keys, values):
        self._k, self._v = keys, values

    def __getitem__(self, i):
        if isinstance(i, (int, slice)):
            return self._v[i]
        return self._v[self._k.index(i)]

    def keys(self):
        return list(self._k)

    def __iter__(self):
        return iter(self._v)

    def __len__(self):
        return len(self._v)


def _num(v):
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, memoryview):
        return bytes(v)
    return v


def _row_factory(cursor):
    keys = [c.name for c in (cursor.description or [])]

    def make(values):
        return Row(keys, [_num(v) for v in values])
    return make


# --------------------------------------------------------------------------- #
#  Traduction SQL
# --------------------------------------------------------------------------- #
_STR = re.compile(r"('(?:[^']|'')*')")


def _outside_strings(sql, fn):
    parts = _STR.split(sql)
    return "".join(p if i % 2 else fn(p) for i, p in enumerate(parts))


def _strftime(m):
    fmt, expr = m.group(1), m.group(2).strip()
    n = {"%Y": 4, "%Y-%m": 7, "%Y-%m-%d": 10}.get(fmt)
    if n:
        return f"substr(CAST({expr} AS TEXT),1,{n})"
    return f"CAST({expr} AS TEXT)"


def _date_now(m):
    mod = m.group(1)
    if not mod:
        return "to_char(CURRENT_DATE,'YYYY-MM-DD')"
    n = re.match(r"\s*,\s*'([+-]?\d+) days?'", mod)
    return f"to_char(CURRENT_DATE + ({int(n.group(1))}),'YYYY-MM-DD')"


def _group_concat(m):
    inner = m.group(1)
    distinct = ""
    if inner.upper().startswith("DISTINCT "):
        distinct, inner = "DISTINCT ", inner[9:]
    args = [a.strip() for a in re.split(r",(?![^(]*\))", inner)]
    sep = args[1] if len(args) > 1 else "','"
    return f"string_agg({distinct}CAST({args[0]} AS TEXT), {sep})"


@lru_cache(maxsize=4096)
def translate(sql, with_params):
    s = sql.strip().rstrip(";")
    is_insert = bool(re.match(r"(?is)^\s*INSERT\b", s))
    ignore = False
    m = re.match(r"(?is)^(\s*)INSERT\s+OR\s+IGNORE\s+INTO\b", s)
    if m:
        ignore = True
        s = re.sub(r"(?is)^(\s*)INSERT\s+OR\s+IGNORE\s+INTO\b", r"\1INSERT INTO", s, count=1)
    s = re.sub(r"(?is)^(\s*)INSERT\s+OR\s+REPLACE\s+INTO\b", r"\1INSERT INTO", s, count=1)

    # fonctions dont les arguments contiennent des chaînes : traitées sur la requête entière
    s = re.sub(r"(?i)strftime\(\s*'([^']*)'\s*,\s*([^()]*(?:\([^()]*\))?[^()]*)\)", _strftime, s)
    s = re.sub(r"(?i)\bdate\(\s*'now'((?:\s*,\s*'[^']*')?)\s*\)", _date_now, s)
    s = re.sub(r"(?i)\bdatetime\(\s*'now'\s*\)", NOW_TXT, s)
    s = re.sub(r"(?i)\bgroup_concat\(((?:[^()]|\([^()]*\))*)\)", _group_concat, s)

    def fix(p):
        p = re.sub(r"(?i)\bifnull\(", "COALESCE(", p)
        p = re.sub(r"(?i)\bMAX\(COALESCE\(", "GREATEST(COALESCE(", p)
        p = re.sub(r"(?i)(\S+)\s+COLLATE\s+NOCASE", r"lower(\1)", p)
        p = re.sub(r"(?i)\bNOT\s+LIKE\b", "NOT ILIKE", p)
        p = re.sub(r"(?i)(?<!NOT )\bLIKE\b", "ILIKE", p)
        p = re.sub(r"(?i)\bCURRENT_TIMESTAMP\b", NOW_TXT, p)
        if with_params:
            p = p.replace("%", "%%").replace("?", "%s")
        return p
    s = _outside_strings(s, fix)
    if with_params:   # « % » dans les chaînes littérales aussi
        parts = _STR.split(s)
        s = "".join(p.replace("%", "%%") if i % 2 else p for i, p in enumerate(parts))
    if ignore and not re.search(r"(?i)\bON\s+CONFLICT\b", s):
        s += " ON CONFLICT DO NOTHING"
    returning = False
    if is_insert and not re.search(r"(?i)\bRETURNING\b", s):
        t = re.match(r"(?is)^\s*INSERT\s+INTO\s+(\w+)", s)
        if t and t.group(1).lower() in ID_TABLES:
            s += " RETURNING id"
            returning = True
    return s, returning


# --------------------------------------------------------------------------- #
#  Connexion façon sqlite3
# --------------------------------------------------------------------------- #
_INTEGRITY = ("Suppression physique", "Le journal", "Un paiement", "Facture payée")


def _convert(e):
    msg = (getattr(e, "diag", None) and e.diag.message_primary) or str(e)
    if isinstance(e, psycopg.errors.IntegrityError):
        if isinstance(e, psycopg.errors.UniqueViolation):
            return sqlite3.IntegrityError("UNIQUE constraint failed: " + msg)
        return sqlite3.IntegrityError(msg)
    if msg.startswith(_INTEGRITY):
        return sqlite3.IntegrityError(msg)
    return sqlite3.DatabaseError(msg)


class Cursor:
    def __init__(self, cur, returning):
        self._c = cur
        self.lastrowid = None
        self._buffer = None
        if returning:
            r = cur.fetchone() if cur.description else None
            self.lastrowid = r[0] if r else None
            self._buffer = []
        self.rowcount = cur.rowcount
        self.description = cur.description

    def fetchone(self):
        if self._buffer is not None:
            return None
        return self._c.fetchone() if self._c.description else None

    def fetchall(self):
        if self._buffer is not None:
            return []
        return self._c.fetchall() if self._c.description else []

    def __iter__(self):
        return iter(self.fetchall())


class Connection:
    def __init__(self, url):
        self.raw = psycopg.connect(url, cursor_factory=ClientCursor, row_factory=_row_factory,
                                   autocommit=False, prepare_threshold=None, connect_timeout=15)

    def execute(self, sql, args=()):
        args = tuple(args) if args else ()
        q, returning = translate(sql, bool(args))
        cur = self.raw.cursor()
        try:
            cur.execute(q, args or None)
        except psycopg.Error as e:
            self._recover()
            raise _convert(e) from e
        return Cursor(cur, returning)

    def _recover(self):
        try:
            self.raw.rollback()
        except psycopg.Error:
            pass

    def executemany(self, sql, seq):
        for args in seq:
            self.execute(sql, args)

    def executescript(self, script):
        cur = self.raw.cursor()
        try:
            cur.execute(script)
        except psycopg.Error as e:
            self._recover()
            raise _convert(e) from e

    def commit(self):
        try:
            self.raw.commit()
        except psycopg.Error as e:
            self._recover()
            raise _convert(e) from e

    def rollback(self):
        self._recover()

    def close(self):
        try:
            self.raw.close()
        except psycopg.Error:
            pass


def connect(url):
    try:
        return Connection(url)
    except psycopg.Error as e:
        raise sqlite3.OperationalError(f"Connexion PostgreSQL impossible : {e}") from e


# --------------------------------------------------------------------------- #
#  Schéma : conversion du schéma SQLite de l'application
# --------------------------------------------------------------------------- #
def pg_schema(schema):
    tables = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)\((.*?)\);", schema, flags=re.S)
    body = dict(tables)
    deps = {n: set(re.findall(r"REFERENCES (\w+)\(", b)) - {n} for n, b in body.items()}
    order, done, deferred = [], set(), []

    def visit(n, stack=()):
        if n in done:
            return
        for d in sorted(deps[n]):
            if d in stack:
                deferred.append((n, d))
                continue
            visit(d, stack + (n,))
        done.add(n)
        order.append(n)
    for n in body:
        visit(n)
    out = []
    for name in order:
        b = body[name]
        if re.search(r"\bid INTEGER PRIMARY KEY\b", b):
            ID_TABLES.add(name.lower())
        for (t, d) in deferred:   # références circulaires : la contrainte est omise
            if t == name:
                b = re.sub(rf"(\w+ INTEGER(?: NOT NULL)?(?: DEFAULT \w+)?) REFERENCES {d}\(id\)", r"\1", b)
        b = re.sub(r"\bid INTEGER PRIMARY KEY\b", "id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY", b)
        b = re.sub(r"\bINTEGER\b", "BIGINT", b)
        b = re.sub(r"\bREAL\b", "DOUBLE PRECISION", b)
        b = b.replace("DEFAULT CURRENT_TIMESTAMP", f"DEFAULT {NOW_TXT}")
        out.append(f"CREATE TABLE IF NOT EXISTS {name}({b});")
    out += re.findall(r"CREATE (?:UNIQUE )?INDEX IF NOT EXISTS[^;]*;", schema)
    out.append("CREATE TABLE IF NOT EXISTS stored_files(name TEXT PRIMARY KEY, mime TEXT, data BYTEA NOT NULL, "
               f"created_at TEXT DEFAULT {NOW_TXT});")
    out.append("CREATE TABLE IF NOT EXISTS stored_backups(name TEXT PRIMARY KEY, data BYTEA NOT NULL, "
               f"created_at TEXT DEFAULT {NOW_TXT});")
    out.append(TRIGGERS)
    return "\n".join(out)


TRIGGERS = """
CREATE OR REPLACE FUNCTION round(double precision, integer) RETURNS double precision AS $$
  SELECT round($1::numeric, $2)::double precision $$ LANGUAGE sql IMMUTABLE;
CREATE OR REPLACE FUNCTION eagle_block() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION '%', TG_ARGV[0]; END $$ LANGUAGE plpgsql;
CREATE OR REPLACE FUNCTION eagle_paid_invoice_frozen() RETURNS trigger AS $$
BEGIN
  IF OLD.paid_amount > 0 AND OLD.status <> 'annulee' AND (NEW.total <> OLD.total OR NEW.client_id <> OLD.client_id) THEN
    RAISE EXCEPTION 'Facture payée : émettez un avoir pour la corriger';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE OR REPLACE TRIGGER trg_no_del_invoices BEFORE DELETE ON invoices FOR EACH ROW EXECUTE FUNCTION eagle_block('Suppression physique des factures interdite');
CREATE OR REPLACE TRIGGER trg_no_del_payments BEFORE DELETE ON payments FOR EACH ROW EXECUTE FUNCTION eagle_block('Suppression physique des paiements interdite');
CREATE OR REPLACE TRIGGER trg_no_del_audit BEFORE DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION eagle_block('Le journal d''audit est immuable');
CREATE OR REPLACE TRIGGER trg_no_upd_audit BEFORE UPDATE ON audit_logs FOR EACH ROW EXECUTE FUNCTION eagle_block('Le journal d''audit est immuable');
CREATE OR REPLACE TRIGGER trg_pay_amount_immutable BEFORE UPDATE OF amount, invoice_id ON payments FOR EACH ROW EXECUTE FUNCTION eagle_block('Un paiement ne se modifie pas : annulez-le puis ressaisissez-le');
CREATE OR REPLACE TRIGGER trg_paid_invoice_frozen BEFORE UPDATE OF total, subtotal, client_id, tva_rate ON invoices FOR EACH ROW EXECUTE FUNCTION eagle_paid_invoice_frozen();
"""
