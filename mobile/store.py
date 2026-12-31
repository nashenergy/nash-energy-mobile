"""Keeps what Pack 2 / Pack 3 Noida uploaded (one row per upload or Ah-limit change), the sign-in passwords, and the
Aftersales tickets with their progress and attached files. Nothing about a ticket is ever deleted.
Postgres when DATABASE_URL is set. Without it a local SQLite file is used, except on Render, whose free disk is wiped on
every restart: there sign-in and uploads are refused until DATABASE_URL is set.
"""
import os, json, sqlite3, threading
from contextlib import contextmanager

URL = os.environ.get("DATABASE_URL", "").strip()
LOCAL = os.environ.get("UPLOAD_DB") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads.db")
READY = bool(URL) or not os.environ.get("RENDER")
MARK = "%s" if URL else "?"
_lock = threading.RLock()
_cache = {}                 # line -> list of uploads, oldest first (dropped on every write)
_made = False


@contextmanager
def _db():
    global _made
    if URL:
        import psycopg2
        con = psycopg2.connect(URL, connect_timeout=15)
    else:
        con = sqlite3.connect(LOCAL)
    try:
        cur = con.cursor()
        if not _made:
            ident = "SERIAL PRIMARY KEY" if URL else "INTEGER PRIMARY KEY AUTOINCREMENT"
            cur.execute(f"CREATE TABLE IF NOT EXISTS uploads (id {ident}, line TEXT NOT NULL, kind TEXT NOT NULL, "
                        "name TEXT NOT NULL, at TEXT NOT NULL, body TEXT NOT NULL)")
            cur.execute("CREATE TABLE IF NOT EXISTS users (name TEXT PRIMARY KEY, pw TEXT NOT NULL, ver INTEGER NOT NULL)")
            cur.execute("CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
            cur.execute(f"CREATE TABLE IF NOT EXISTS tickets (id {ident}, no TEXT NOT NULL UNIQUE, body TEXT NOT NULL, "
                        "status TEXT NOT NULL, created TEXT NOT NULL, mail TEXT NOT NULL)")
            cur.execute(f"CREATE TABLE IF NOT EXISTS ticket_log (id {ident}, ticket INTEGER NOT NULL, at TEXT NOT NULL, "
                        "who TEXT NOT NULL, text TEXT NOT NULL)")
            cur.execute(f"CREATE TABLE IF NOT EXISTS ticket_files (id {ident}, ticket INTEGER NOT NULL, name TEXT NOT NULL, "
                        f"size INTEGER NOT NULL, at TEXT NOT NULL, who TEXT NOT NULL, data {'BYTEA' if URL else 'BLOB'} NOT NULL)")
            _made = True
        yield cur
        con.commit()
    finally:
        con.close()


def uploads(line):
    """Every saved upload of the plant, oldest first: {"id", "kind", "name", "at", "body"}."""
    with _lock:
        if line not in _cache:
            if not READY:
                return []
            with _db() as c:
                c.execute(f"SELECT id, kind, name, at, body FROM uploads WHERE line = {MARK} ORDER BY id", (line,))
                _cache[line] = [{"id": i, "kind": k, "name": n, "at": a, "body": json.loads(b)} for i, k, n, a, b in c.fetchall()]
        return _cache[line]


def add(line, kind, name, at, body):
    with _lock:
        with _db() as c:
            c.execute(f"INSERT INTO uploads (line, kind, name, at, body) VALUES ({', '.join([MARK] * 5)})",
                      (line, kind, name, at, json.dumps(body, separators=(",", ":"))))
        _cache.pop(line, None)


def delete(line, ident):
    with _lock:
        with _db() as c:
            c.execute(f"DELETE FROM uploads WHERE line = {MARK} AND id = {MARK}", (line, ident))
            n = c.rowcount
        _cache.pop(line, None)
    return n > 0


_small = {}                 # ("users" | "meta", name) -> value, so that every page view does not ask the database


def _get(table, name, cols):
    with _lock:
        if (table, name) not in _small:
            with _db() as c:
                c.execute(f"SELECT {cols} FROM {table} WHERE name = {MARK}", (name,))
                row = c.fetchone()
            if row is None:
                return None
            _small[table, name] = row
        return _small[table, name]


def user(name):
    row = _get("users", name, "pw, ver")
    return {"pw": row[0], "ver": row[1]} if row else None


def save_user(name, pw, ver):
    with _lock:
        with _db() as c:
            c.execute(f"INSERT INTO users (name, pw, ver) VALUES ({MARK}, {MARK}, {MARK}) "
                      "ON CONFLICT (name) DO UPDATE SET pw = excluded.pw, ver = excluded.ver", (name, pw, ver))
        _small.pop(("users", name), None)


def meta(name):
    row = _get("meta", name, "value")
    return row[0] if row else None


def set_meta(name, value):
    with _lock:
        with _db() as c:
            c.execute(f"INSERT INTO meta (name, value) VALUES ({MARK}, {MARK}) "
                      "ON CONFLICT (name) DO UPDATE SET value = excluded.value", (name, value))
        _small.pop(("meta", name), None)


# ---------------------------------------------------------------- Aftersales tickets
def _insert(c, table, **row):
    c.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join([MARK] * len(row))}) RETURNING id", tuple(row.values()))
    return c.fetchone()[0]


def ticket_add(prefix, body, created, mail):
    """Saves a new ticket under the next serial number after the prefix (P-2026-12-). Returns (id, number)."""
    with _lock:
        with _db() as c:
            c.execute(f"SELECT no FROM tickets WHERE no LIKE {MARK}", (prefix + "%",))
            no = f"{prefix}{max([int(n[len(prefix):]) for n, in c.fetchall()], default=0) + 1:02d}"
            ident = _insert(c, "tickets", no=no, body=json.dumps(body), status="Open", created=created, mail=json.dumps(mail))
    return ident, no


def tickets(ident=None):
    """All tickets, newest first (or only one), each with its progress and the list of its files."""
    with _lock:
        with _db() as c:
            def rows(sql, col):
                c.execute(sql + (f" WHERE {col} = {MARK}" if ident else "") + " ORDER BY id", (ident,) if ident else ())
                return c.fetchall()
            out = {i: {"id": i, "no": no, **json.loads(b), "status": s, "created": at, "mail_state": json.loads(m), "log": [], "files": []}
                   for i, no, b, s, at, m in rows("SELECT id, no, body, status, created, mail FROM tickets", "id")}
            for t, at, who, text in rows("SELECT ticket, at, who, text FROM ticket_log", "ticket"):
                out[t]["log"].append({"at": at, "who": who, "text": text})
            for t, i, name, size, at in rows("SELECT ticket, id, name, size, at FROM ticket_files", "ticket"):
                out[t]["files"].append({"id": i, "name": name, "size": size, "at": at})
    return list(out.values())[::-1]


def ticket_change(ident, log=None, status=None, body=None, mail=None):
    """Changes a ticket and writes the progress line in one step. log = (at, who, text)."""
    with _lock:
        with _db() as c:
            for col, value in (("status", status), ("body", body and json.dumps(body)), ("mail", mail and json.dumps(mail))):
                if value is not None:
                    c.execute(f"UPDATE tickets SET {col} = {MARK} WHERE id = {MARK}", (value, ident))
            if log:
                _insert(c, "ticket_log", ticket=ident, at=log[0], who=log[1], text=log[2])


def file_add(ticket, name, at, who, data):
    with _lock:
        with _db() as c:
            _insert(c, "ticket_files", ticket=ticket, name=name, size=len(data), at=at, who=who, data=data)


def file_get(ident):
    with _db() as c:
        c.execute(f"SELECT name, data FROM ticket_files WHERE id = {MARK}", (ident,))
        row = c.fetchone()
    return (row[0], bytes(row[1])) if row else None
